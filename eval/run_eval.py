"""벡터 단독 vs GraphRAG 동일 조건 비교 평가."""
import argparse
import hashlib
import inspect
import json
import math
import subprocess
import sys
from collections import Counter
from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
LEDGER = ROOT / 'eval/questions_eval.jsonl'
SYSTEMS = ('vector', 'graphrag')
METRICS = ('faithfulness', 'answer_relevancy')


def read_questions():
    rows = [json.loads(line) for line in LEDGER.read_text(encoding='utf-8').splitlines() if line.strip()]
    ids = {r['question_id'] for r in rows}
    counts = Counter('diagnostic' if r['group'].startswith('diagnostic') else r['group'] for r in rows)
    if len(rows) != 24 or len(ids) != 24 or counts != {'primary': 16, 'control': 5, 'diagnostic': 3}:
        raise ValueError(f'평가 원장 구성 불일치: {counts}')
    if any(r['label_status'] != 'fixed' for r in rows):
        raise ValueError('고정되지 않은 평가 문항이 있습니다.')
    for r in rows:
        if r['group'] == 'primary' and not (r['gold_doc_ids'] and r['expected_answer_or_action']):
            raise ValueError(f"정답 근거 누락: {r['question_id']}")
    return rows


def vector_only(search, state):
    """검색 경로만 벡터로 제한하고 원래 질문 의도와 대상은 보존한다."""
    original = deepcopy(state.get('plan') or {})
    local = deepcopy(state)
    if (local.get('task') or 'initial') == 'initial':
        local['plan']['intent'] = 'general'
    out = search(local)
    plan = dict(original)
    for key in ('mode', 'template', 'round', 'reason'):
        if key in (out.get('plan') or {}):
            plan[key] = out['plan'][key]
    out['plan'] = plan
    results = out.get('results') or []
    if any(item.get('mode') != 'vector' for item in results):
        raise RuntimeError('벡터 단독 평가에 다른 검색 경로가 포함됨')
    return out


def eligible(row):
    return (row['group'] == 'primary' and row['status'] in ('answered', 'partial')
            and bool(row.get('answer')) and bool(row.get('contexts')))


def number(value):
    try:
        value = float(value)
        return value if math.isfinite(value) else None
    except (TypeError, ValueError):
        return None


def paired_summary(rows, metric):
    values = {s: {} for s in SYSTEMS}
    for r in rows:
        value = number(r.get(metric))
        if value is not None:
            values[r['system']][r['question_id']] = value
    matched = sorted(values['vector'].keys() & values['graphrag'].keys())
    result = {'matched': len(matched), 'matched_ids': matched}
    for system in SYSTEMS:
        result[f'{system}_valid'] = len(values[system])
        result[f'{system}_mean'] = mean(values[system][qid] for qid in matched) if matched else None
    return result


def build_runners():
    from src.agent.graph import default_services, run
    from src.agent.search import SearchServices, build_search, default_services as search_defaults

    base = default_services()
    retrieval = search_defaults()
    graph_attempted = []
    plan_cache = {}

    def reject_graph(*args, **kwargs):
        graph_attempted.append(True)
        raise RuntimeError('벡터 평가에서는 그래프 호출 금지')

    vector_search_graph = build_search(SearchServices(
        vector_search=retrieval.vector_search, graph_search=reject_graph))

    def shared_plan(question):
        if question not in plan_cache:
            plan_cache[question] = base.plan_llm(question)
        return deepcopy(plan_cache[question])

    def execute(question, system):
        contexts = []
        graph_attempted.clear()

        def capture(text, claims, evidence):
            contexts[:] = [e['quote'] for e in evidence if e.get('quote')]
            return base.generate_answer(text, claims, evidence)

        svc = replace(base, generate_answer=capture,
                      plan_llm=shared_plan if base.plan_llm else None)
        if system == 'vector':
            svc = replace(svc, search=lambda state: vector_only(vector_search_graph.invoke, state))
        raw = run(question['question'], svc=svc, question_id=question['question_id'])
        if graph_attempted:
            raise RuntimeError('벡터 평가에서 그래프 경로가 호출됨')
        output = raw['output'] if 'output' in raw else raw
        return {
            'question_id': question['question_id'], 'group': question['group'],
            'question': question['question'], 'reference': question['expected_answer_or_action'],
            'gold_doc_ids': question['gold_doc_ids'], 'expected_route': question['expected_route'],
            'system': system, 'status': output['status'], 'reason': output.get('reason'),
            'answer': output.get('answer'), 'contexts': contexts,
            'output': output, 'trajectory': raw.get('trajectory', []),
        }

    return execute


def score_rows(rows, judge_model):
    from ragas import evaluate, EvaluationDataset, SingleTurnSample
    from ragas.metrics import Faithfulness, AnswerRelevancy
    from langchain_openai import ChatOpenAI, OpenAIEmbeddings

    class DefaultTemperatureJudge(ChatOpenAI):
        def _get_request_payload(self, *args, **kwargs):
            payload = super()._get_request_payload(*args, **kwargs)
            payload.pop('temperature', None)
            return payload

    selected = [r for r in rows if eligible(r)]
    for row in rows:
        row.update({metric: None for metric in METRICS})
        row['score_status'] = 'pending' if eligible(row) else 'not_scored'
    if not selected:
        return

    dataset = EvaluationDataset(samples=[SingleTurnSample(
        user_input=r['question'], response=r['answer'],
        retrieved_contexts=r['contexts'], reference=r['reference']) for r in selected])
    result = evaluate(dataset, metrics=[Faithfulness(), AnswerRelevancy()],
                      llm=(DefaultTemperatureJudge(model=judge_model) if judge_model == 'gpt-6.1-terra' else ChatOpenAI(model=judge_model, temperature=0)),
                      embeddings=OpenAIEmbeddings(model='text-embedding-3-small'),
                      raise_exceptions=False)
    scores = result.to_pandas().to_dict(orient='records')
    if len(scores) != len(selected):
        raise RuntimeError('RAGAS 평가 행 수 불일치')
    for row, score in zip(selected, scores):
        if score.get('user_input') != row['question']:
            raise RuntimeError('RAGAS 평가 문항 순서 불일치')
        for metric in METRICS:
            row[metric] = number(score.get(metric))
        row['score_status'] = 'ok' if all(row[m] is not None for m in METRICS) else 'metric_error'


def save_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False), encoding='utf-8')


def check(questions):
    from importlib.metadata import version
    from ragas import evaluate, EvaluationDataset, SingleTurnSample
    from ragas.metrics import Faithfulness, AnswerRelevancy
    from src.retrieval.vector import vector_search
    print('RAGAS:', version('ragas'))
    print('평가 원장:', len(questions), Counter(q['group'] for q in questions))
    print('평가 지표:', Faithfulness().name, AnswerRelevancy().name)
    print('벡터 검색:', inspect.signature(vector_search))
    print('RAGAS 평가:', inspect.signature(evaluate))
    print('CHECK: 외부 API 호출 없이 원장·import 확인 완료')


def live(questions, judge_model):
    from dotenv import load_dotenv
    load_dotenv(ROOT / '.env')
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    folder = ROOT / 'eval/results/ragas/live' / stamp
    folder.mkdir(parents=True, exist_ok=False)
    execute = build_runners()
    metadata = {
        'commit': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
        'ledger_sha256': hashlib.sha256(LEDGER.read_bytes()).hexdigest(),
        'judge_model': judge_model, 'judge_embedding': 'text-embedding-3-small',
        'primary_count': 16, 'all_questions': 24,
        'condition': '동일 Supervisor·생성·검증, 벡터 암은 그래프 호출 차단',
    }
    save_json(folder / 'metadata.json', metadata)
    rows = []
    for question in questions:
        for system in SYSTEMS:
            print(question['question_id'], system, flush=True)
            row = execute(question, system)
            rows.append(row)
            with (folder / 'pipeline.jsonl').open('a', encoding='utf-8') as f:
                f.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + '\n')
    score_rows(rows, judge_model)
    save_json(folder / 'per_question.json', rows)
    summary = {metric: paired_summary(rows, metric) for metric in METRICS}
    summary['status_counts'] = {s: dict(Counter(r['status'] for r in rows if r['system'] == s)) for s in SYSTEMS}
    save_json(folder / 'summary.json', summary)
    print('평가 저장:', folder)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--check', action='store_true', help='API 호출 없는 원장 및 의존성 점검')
    p.add_argument('--live', action='store_true', help='실제 API 평가 실행')
    p.add_argument('--judge-model', help='실제 평가 시 명시할 RAGAS 판정 모델')
    args = p.parse_args()
    if args.live and args.check:
        p.error('--check와 --live를 동시에 사용할 수 없습니다.')
    if args.live and not args.judge_model:
        p.error('--live에는 --judge-model을 명시해야 합니다.')
    questions = read_questions()
    if args.live:
        live(questions, args.judge_model)
    else:
        check(questions)


if __name__ == '__main__':
    main()