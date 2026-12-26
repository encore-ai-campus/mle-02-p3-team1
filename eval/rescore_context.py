"""저장된 최종 답변을 근거에 사건명을 붙여 다시 채점한다. 공식 결과는 바꾸지 않는다."""
import argparse
import json
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean

from run_eval import ROOT, METRICS, eligible, save_json, score_rows

SOURCE = ROOT / 'eval/results/ragas/live/20261225T085303915183Z/per_question.json'
JUDGE = 'gpt-6.1-terra'  # 공식 평가와 같은 판정 모델
CASES = {'DEC_001': '딥시크', 'DEC_003': '틱톡', 'DEC_004': '테무',
         'DEC_005': '알리', 'DEC_021': '이루다'}


def load_docs():
    lines = (ROOT / 'data/sources.jsonl').read_text(encoding='utf-8').splitlines()
    sources = [json.loads(line) for line in lines if line.strip()]
    return {s['doc_id']: (s['title'], json.loads((ROOT / s['path']).read_text(encoding='utf-8'))['text'])
            for s in sources}


def add_name(quote, docs):
    """원문이 한 문서에만 있을 때만 사건명을 붙인다. 여러 문서에 있으면 그대로 둔다."""
    found = [doc_id for doc_id, (_, text) in docs.items() if quote in text]
    if len(found) != 1:
        return quote
    doc_id = found[0]
    name = CASES.get(doc_id, docs[doc_id][0])
    return f'[{name} ({doc_id})] {quote}'


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--ids', nargs='*', help='일부 문항만 채점. 예: EV07')
    p.add_argument('--check', action='store_true', help='API 호출 없이 근거 모양만 확인')
    args = p.parse_args()

    docs = load_docs()
    saved = json.loads(SOURCE.read_text(encoding='utf-8'))
    before = [r for r in saved if eligible(r) and (not args.ids or r['question_id'] in args.ids)]
    after = deepcopy(before)
    for row in after:
        row['contexts'] = [add_name(c, docs) for c in row['contexts']]
    if args.check:
        for row in after:
            named = sum(c.startswith('[') for c in row['contexts'])
            print(row['system'], row['question_id'], f"사건명 붙음 {named}/{len(row['contexts'])}")
        return

    from dotenv import load_dotenv
    load_dotenv(ROOT / '.env')
    official = {(r['system'], r['question_id']): r['faithfulness'] for r in before}
    score_rows(before, JUDGE)  # 기존 근거 그대로 다시 채점
    score_rows(after, JUDGE)   # 사건명을 붙인 근거로 채점

    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    folder = ROOT / 'eval/results/ragas/diagnostic' / stamp
    folder.mkdir(parents=True)
    save_json(folder / 'original_context.json', before)
    save_json(folder / 'named_context.json', after)
    print('문항 | 공식 | 기존 근거 재채점 | 사건명 추가 (Faithfulness)')
    for b, a in zip(before, after):
        key = (b['system'], b['question_id'])
        print(*key, official[key], b['faithfulness'], a['faithfulness'], sep=' | ')
    for metric in METRICS:
        for label, rows in (('기존 근거', before), ('사건명 추가', after)):
            values = [r[metric] for r in rows if r['system'] == 'graphrag' and r[metric] is not None]
            if values:
                print(metric, label, 'GraphRAG 평균', round(mean(values), 4), f'({len(values)}문항)')
    print('저장:', folder)


if __name__ == '__main__':
    main()