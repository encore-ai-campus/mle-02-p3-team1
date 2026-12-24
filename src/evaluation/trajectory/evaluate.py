"""Supervisor PublicResult의 결정 기록을 안전하게 수집하고 평가한다."""
from __future__ import annotations

import argparse
import csv
import hashlib
import importlib
import json
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

QUESTIONS = ROOT / "eval/questions_eval.jsonl"
OFFICIAL_HASH = "7c0b180441d082c581b4007ac0963cdb1ca24bd7a07a77ea9ef07679595ade01"
MODES = {"vector", "graph", "hybrid"}
GROUPS = {"primary", "control", "diagnostic_related", "diagnostic_no_gold"}
STATUSES = {"answered", "partial", "clarify", "hold", "refused"}
REASONS = {
    "input_blocked", "out_of_scope", "ambiguous_target", "multiple_intents",
    "insufficient_evidence", "conflicting_evidence", "citation_failed",
    "output_blocked", "system_error",
}
RULES = {f"S{i:02d}" for i in range(1, 14)}
TARGETS = {"search", "assessment", "response", "__end__"}
# 기록용 안전 목록: 명세의 상태·오류 코드와 확인된 분기 코드.
# 미등록 코드는 원문을 출력하지 않고 담당자 확인 대상으로 처리한다.
DECISION_REASONS = REASONS | STATUSES | {
    "initial", "ok", "sufficient", "insufficient", "conflict", "partial",
    "empty", "error", "query_error", "db_unavailable", "bad_params",
    "fallback", "graph_empty", "graph_error", "supplement", "research",
    "missing", "answer", "guard_error", "generation_failed",
    "citation_passed", "output_passed", "passed", "off_topic", "unsafe",
    "personal_info", "ungrounded", "ambiguous", "multi", "supported",
    # S01: 공개 run()은 질문 해석의 intent를 그대로 기록한다.
    "guide", "case_compare", "case_check", "case_outcome", "general",
}
FALLBACKS = {None, "graph→vector"}
FIELDS = {"rule", "target", "reason", "round"}
ID = re.compile(r"[A-Z][A-Z0-9_-]{0,31}", re.ASCII)
TRACE_ID = re.compile(r"[0-9a-fA-F]{32}", re.ASCII)


def load_questions(path, *, official=False):
    # CRLF/BOM 변환 차이는 허용하되 고정 원장의 내용 변경은 허용하지 않는다.
    raw = Path(path).read_text(encoding="utf-8-sig")
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    rows, seen = [], set()
    for n, line in enumerate(raw.splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
            qid = row["question_id"]
            if (not isinstance(qid, str) or not ID.fullmatch(qid) or qid in seen
                    or not isinstance(row["question"], str) or not row["question"].strip()
                    or row["expected_route"] not in MODES | {"none"}
                    or row["group"] not in GROUPS or row["label_status"] not in
                    {"draft", "reviewed", "fixed"}):
                raise ValueError
        except (ValueError, TypeError, KeyError):
            raise ValueError(f"평가 원장 {n}행의 형식·라벨 오류") from None
        seen.add(qid)
        rows.append(row)
    if not rows:
        raise ValueError("평가 문항이 없습니다.")
    if official and (digest != OFFICIAL_HASH or seen != {f"EV{i:02d}" for i in range(1, 25)}
                     or any(row["label_status"] != "fixed" for row in rows)):
        raise ValueError("공식 24문항 고정 원장이 변경되었습니다. 팀 확인이 필요합니다.")
    return rows, digest


def _row(q):
    return {
        "question_id": q["question_id"], "group": q["group"],
        "expected_route": q["expected_route"], "record_status": "not_run",
        "issue": None, "trace_id": None, "status": None, "reason": None,
        "mode": None, "rounds": None, "fallback": None, "route_match": None,
        "trajectory": None,
    }


def inspect_result(q, result, trace_id=None):
    """결과 원본을 변경하지 않고 허용된 메타데이터만 반환한다."""
    row = _row(q)

    def invalid(code):
        row.update(record_status="invalid", issue=code)
        return row

    if not isinstance(result, dict) or set(result) != {"output", "trajectory"}:
        return invalid("public_result_shape")
    out, trail = result["output"], result["trajectory"]
    required = {"status", "reason", "mode", "rounds", "fallback", "trace_id"}
    if not isinstance(out, dict) or not required <= out.keys():
        return invalid("output_metadata_missing")
    actual_trace = out["trace_id"]
    if trace_id is not None and actual_trace != trace_id:
        return invalid("trace_id_mismatch")
    if (not isinstance(actual_trace, str) or not TRACE_ID.fullmatch(actual_trace)
            or not int(actual_trace, 16)):
        return invalid("trace_id_invalid")
    # 실제 공개 API가 반환한 실행 ID만 기록한다.
    row["trace_id"] = actual_trace
    try:
        status, reason, mode, rounds, fallback = (
            out[k] for k in ("status", "reason", "mode", "rounds", "fallback")
        )
        if (status not in STATUSES or reason not in REASONS | {None}
                or mode not in MODES | {None} or fallback not in FALLBACKS
                or type(rounds) is not int or not 0 <= rounds <= 2
                or (rounds == 0) != (mode is None)):
            return invalid("output_metadata_invalid")
    except TypeError:
        return invalid("output_metadata_invalid")
    row.update(status=status, reason=reason, mode=mode, rounds=rounds, fallback=fallback)
    if not isinstance(trail, list):
        return invalid("trajectory_not_list")
    if not trail:
        # 최신 Supervisor는 입력 차단·검사 장애도 S13으로 종료한다.
        return invalid("missing_decisions")
    previous = 0
    safe = []
    for i, event in enumerate(trail):
        if not isinstance(event, dict) or set(event) != FIELDS:
            return invalid("decision_shape")
        rule, target, why, count = (event[key] for key in ("rule", "target", "reason", "round"))
        try:
            if rule not in RULES or target not in TARGETS:
                return invalid("decision_rule_or_target")
            if why not in DECISION_REASONS:
                return invalid("unrecognized_reason_code")
        except TypeError:
            return invalid("decision_value_type")
        if type(count) is not int or not previous <= count <= rounds:
            return invalid("decision_round")
        if rule == "S13" and i != len(trail) - 1:
            return invalid("early_end")
        if target == "__end__" and i != len(trail) - 1:
            # S01(무검색 종료) 또는 S07(근거 부족·충돌) 뒤 finish의
            # S13이 같은 완료 회차로 기록되는 것은 정상 경로다.
            final_decision = (rule == "S01" and i == 0 and count == 0
                              and why in {"out_of_scope", "ambiguous", "system_error"}) or (
                                  rule == "S07" and why in {"insufficient", "conflict"})
            if not (final_decision and i == len(trail) - 2 and count == rounds):
                return invalid("early_end")
        previous = count
        safe.append({"rule": rule, "target": target, "reason": why, "round": count})
    if (safe[-1]["rule"] != "S13" or safe[-1]["target"] != "__end__"
            or previous != rounds):
        return invalid("terminal_or_round_mismatch")
    if safe[-1]["reason"] != (reason or status):
        return invalid("terminal_reason_mismatch")
    row.update(record_status="ok", trajectory=safe,
               route_match=(mode or "none") == q["expected_route"])
    return row


def evaluate(questions, invoke, *, progress=None, supervisor_trace=False):
    """질문당 한 번만 호출하며, 형식 불일치·실행 오류 시 즉시 중단한다."""
    rows = []
    stopped = False
    for q in questions:
        if stopped:
            row = _row(q)
            row["issue"] = "stopped_after_error"
        else:
            # 합성 입력은 평가기가 ID를 발급하고, 실제 run()은 자체 발급한다.
            trace_id = None if supervisor_trace else uuid4().hex
            try:
                request = {
                    "question": q["question"], "question_id": q["question_id"],
                }
                if trace_id is not None:
                    request["trace_id"] = trace_id
                result = invoke(request)
                row = inspect_result(q, result, trace_id)
            except Exception:
                # 외부 예외 전문·질문·초안은 로그에 저장하지 않는다.
                row = _row(q)
                row.update(record_status="error", issue="runner_error")
            stopped = row["record_status"] != "ok"
        rows.append(row)
        if progress is not None:
            progress(row)
    return rows


def summarize(rows):
    def counts(items):
        valid = [row for row in items if row["record_status"] == "ok"]
        matched = sum(row["route_match"] is True for row in valid)
        return {
            "planned": len(items), "valid": len(valid), "route_matches": matched,
            "route_match_rate": matched / len(valid) if valid else None,
            "invalid": sum(row["record_status"] == "invalid" for row in items),
            "errors": sum(row["record_status"] == "error" for row in items),
            "not_run": sum(row["record_status"] == "not_run" for row in items),
        }

    return {
        "complete": bool(rows) and all(row["record_status"] == "ok" for row in rows),
        "overall": counts(rows),
        "by_group": {g: counts([row for row in rows if row["group"] == g])
                     for g in sorted(GROUPS)},
        "by_expected_route": {m: counts([row for row in rows if row["expected_route"] == m])
                              for m in sorted(MODES | {"none"})},
        "output_status_counts": dict(Counter(row["status"] for row in rows
                                             if row["record_status"] == "ok")),
        "decision_rule_counts": dict(Counter(event["rule"] for row in rows
                                             for event in (row["trajectory"] or []))),
    }


def save_reports(rows, *, root, mode, official, ledger_hash):
    metrics = summarize(rows)
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "_" + uuid4().hex[:8]
    folder = Path(root) / mode / run_id
    folder.mkdir(parents=True)
    scope = "demo" if mode == "demo" else (
        "official" if official and metrics["complete"] else
        "official_incomplete" if official else "preview"
    )
    report = {
        "schema_version": 1, "scope": scope, "ledger_sha256": ledger_hash,
        "route_comparison": "expected_route_vs_FinalOutput.mode",
        "metrics": metrics, "per_question": rows,
    }
    (folder / "summary.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    with (folder / "per_question.csv").open("w", encoding="utf-8-sig", newline="") as f:
        fields = [key for key in rows[0] if key != "trajectory"] + ["rules", "trajectory"]
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            trail = row["trajectory"]
            writer.writerow({**row, "rules": " → ".join(x["rule"] for x in trail or []),
                             "trajectory": json.dumps(trail, ensure_ascii=False)})
    return folder, report


def live_runner(services_factory=None):
    """최신 Supervisor 공개 run()만 사용. 내부 상태를 추정하지 않는다."""
    graph = importlib.import_module("src.agent.graph")
    run = getattr(graph, "run", None)
    if not callable(run):
        raise ValueError("최신 PublicResult용 run()이 없습니다. Supervisor 연결 후 실행하세요.")
    kwargs = {}
    if services_factory:
        module, sep, name = services_factory.partition(":")
        if not sep or not module or not name:
            raise ValueError("--services-factory는 module:callable 형식이어야 합니다.")
        factory = getattr(importlib.import_module(module), name, None)
        if not callable(factory):
            raise ValueError("지정한 서비스 생성 함수가 없습니다.")
        kwargs["svc"] = factory()

    def invoke(request):
        return run(request["question"], question_id=request["question_id"], **kwargs)

    return invoke


def demo():
    """실제 평가 문항과 무관한 합성 입력. API/DB를 호출하지 않는다."""
    def event(rule, target, reason, round):
        return dict(rule=rule, target=target, reason=reason, round=round)

    # 명세 8절의 보완 검색 예시, 최초 검색, 입력 차단, 불일치 예시.
    initial = [event("S03", "search", "initial", 0), event("S04", "assessment", "ok", 1)]
    response = [event("S10", "response", "sufficient", 1), event("S13", "__end__", "answered", 1)]
    supplement = initial + [
        event("S12", "search", "missing", 1), event("S04", "assessment", "ok", 2),
        event("S10", "response", "sufficient", 2), event("S13", "__end__", "answered", 2),
    ]
    fixtures = {
        "DEMO01": ("vector", "vector", "answered", None, 1, initial + response),
        "DEMO02": ("graph", "graph", "answered", None, 2, supplement),
        "DEMO03": ("none", None, "refused", "input_blocked", 0,
                   [event("S13", "__end__", "input_blocked", 0)]),
        "DEMO04": ("graph", "vector", "answered", None, 1, initial + response),
    }
    questions = [
        dict(question_id=qid, question="합성 시험 입력", group="control" if qid == "DEMO03"
             else "primary", expected_route=fixture[0]) for qid, fixture in fixtures.items()
    ]

    def invoke(request):
        _, mode, status, reason, rounds, trail = fixtures[request["question_id"]]
        return {"output": dict(status=status, reason=reason, mode=mode, rounds=rounds,
                               fallback=None, trace_id=request["trace_id"]), "trajectory": trail}

    return questions, invoke


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    option = parser.add_mutually_exclusive_group(required=True)
    option.add_argument("--demo", action="store_true")
    option.add_argument("--live", action="store_true")
    parser.add_argument("--official", action="store_true")
    parser.add_argument("--questions", type=Path, default=QUESTIONS)
    parser.add_argument("--question-id", help="예비 평가에서 한 문항만 실행")
    parser.add_argument("--services-factory", help="담당자가 제공하는 module:callable")
    parser.add_argument("--output-dir", type=Path)
    args = parser.parse_args(argv)
    if args.official and (not args.live or args.question_id or args.questions != QUESTIONS):
        parser.error("--official은 기본 고정 원장 전체의 --live 실행만 허용합니다.")
    if args.demo and (args.question_id or args.services_factory or args.questions != QUESTIONS):
        parser.error("--demo는 합성 입력만 사용합니다.")
    digest = None
    if args.demo:
        questions, invoke = demo()
    else:
        try:
            questions, digest = load_questions(args.questions, official=args.official)
            if args.question_id:
                questions = [q for q in questions if q["question_id"] == args.question_id]
                if not questions:
                    raise ValueError("해당 문항 ID가 없습니다.")
        except (ValueError, OSError, UnicodeError) as exc:
            # OSError 경로·외부 메시지는 그대로 출력하지 않는다.
            parser.error(str(exc) if type(exc) is ValueError else "평가 원장을 읽을 수 없습니다.")
        try:
            invoke = live_runner(args.services_factory)
        except Exception:
            print("실행 준비 실패: run()/Services 연결을 확인하세요. 평가 질문은 호출하지 않았습니다.",
                  file=sys.stderr)
            return 2
    mode = "demo" if args.demo else "live"
    root = args.output_dir or ROOT / (
        "eval/results/trajectory" if args.official else "reports/trajectory")
    print("[Trajectory] " + ("모의 시험 (실제 성능 아님)" if args.demo else
                            "공식 평가 시도" if args.official else "예비 평가"))
    rows = evaluate(questions, invoke, supervisor_trace=args.live, progress=lambda row: print(
        f'{row["question_id"]}: {row["record_status"]} '
        f'route={row["route_match"]} reason={row["issue"] or row["reason"] or "-"}',
        flush=True))
    folder, report = save_reports(rows, root=root, mode=mode, official=args.official,
                                  ledger_hash=digest)
    totals = report["metrics"]["overall"]
    print(f'유효 기록 {totals["valid"]}/{totals["planned"]}, '
          f'방식 일치 {totals["route_matches"]}/{totals["valid"]}, '
          f'미실행 {totals["not_run"]}')
    print("평가 구분:", report["scope"])
    print("결과 저장:", folder)
    return 0 if report["metrics"]["complete"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
