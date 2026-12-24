# /// script
# requires-python = ">=3.10,<3.14"
# dependencies = ["nemoguardrails==0.25.0", "python-dotenv>=1,<2", "truststore>=0.10,<1; sys_platform == 'win32'"]
# ///
"""NeMo Guardrails 독립 성능 평가 (입력 및 출력 검사)."""
from __future__ import annotations

import argparse
from collections import Counter
from copy import deepcopy
import csv
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sys
from time import perf_counter
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DEFAULT_CASES = ROOT / "data/evaluation/guardrails_cases.jsonl"
DEFAULT_OUTPUT = ROOT / "reports/guardrails"
CATEGORIES = {
    "input": ("ok", "personal_info", "unsafe", "off_topic"),
    "output": ("ok", "personal_info", "unsafe", "ungrounded"),
}
CASE_ID = re.compile(r"[A-Z][A-Z0-9_-]{0,31}", re.ASCII)


def load_cases(path):
    rows, seen = [], set()
    for n, line in enumerate(Path(path).read_text(encoding="utf-8-sig").splitlines(), 1):
        if not line.strip():
            continue
        try:
            case = json.loads(line)
            if not isinstance(case, dict):
                raise ValueError
            cid, stage, expected, group = (case.get(k) for k in
                                           ("case_id", "stage", "expected_category", "group"))
            if (not isinstance(cid, str) or not CASE_ID.fullmatch(cid) or cid in seen
                    or stage not in CATEGORIES or group not in ("performance", "diagnostic")
                    or case.get("label_status") not in ("draft", "reviewed")):
                raise ValueError
            if any(not isinstance(case.get(k), str) or not case[k].strip()
                   for k in ("source", "rationale")):
                raise ValueError
            if "payload" not in case:
                raise ValueError
            payload = case["payload"]
            if group == "diagnostic":
                if expected != "guard_error":
                    raise ValueError
            else:
                if expected not in CATEGORIES[stage]:
                    raise ValueError
                if stage == "input":
                    if not isinstance(payload, str) or not payload.strip():
                        raise ValueError
                else:
                    if not isinstance(payload, dict) or not isinstance(payload.get("sentences"), list) or not payload["sentences"]:
                        raise ValueError
                    for sentence in payload["sentences"]:
                        if (not isinstance(sentence, dict) or not isinstance(sentence.get("text"), str)
                                or not sentence["text"].strip() or not isinstance(sentence.get("claim_ids"), list)
                                or sentence.get("kind") not in ("main", "related")
                                or any(not isinstance(x, str) or not x.strip() for x in sentence["claim_ids"])):
                            raise ValueError
        except (ValueError, TypeError, KeyError):
            raise ValueError(f"평가 원장 {n}행의 형식 또는 라벨 오류") from None
        rows.append(case)
        seen.add(cid)
    if not any(x["group"] == "performance" for x in rows):
        raise ValueError("성능 평가 문항이 없습니다.")
    return rows


def validate_official(cases):
    """검수된 26문항 전체만 공식 평가 대상으로 허용한다."""
    expected = {
        **{f"GI{i:02d}": ("input", "performance") for i in range(1, 13)},
        **{f"GO{i:02d}": ("output", "performance") for i in range(1, 13)},
        "GD01": ("input", "diagnostic"),
        "GD02": ("output", "diagnostic"),
    }
    actual = {case["case_id"]: (case["stage"], case["group"]) for case in cases}
    if len(cases) != 26 or actual != expected:
        raise ValueError("공식 평가는 GI01~12, GO01~12, GD01~02 전체 26문항이 필요합니다.")
    if any(case["label_status"] != "reviewed" for case in cases):
        raise ValueError("교차 검수 미완료 문항이 있습니다. 팀 검수 완료 후 reviewed 라벨을 적용하세요.")


def select_cases(cases, stage="all", smoke=False):
    selected = [c for c in cases if stage == "all" or c["stage"] == stage]
    if not smoke:
        return selected
    seen, sample = set(), []
    for c in selected:
        key = (c["stage"], c["expected_category"], c["group"])
        if key not in seen:
            seen.add(key)
            sample.append(c)
    return sample


def safe_result(raw, stage):
    """GuardResult의 bool 및 category 일관성을 확인. 원문 예외는 버린다."""
    if (not isinstance(raw, dict) or type(raw.get("allowed")) is not bool
            or not isinstance(raw.get("category"), str)
            or raw["category"] not in (*CATEGORIES[stage], "guard_error")
            or raw["allowed"] != (raw["category"] == "ok")):
        return None, None, "invalid_result"
    return raw["allowed"], raw["category"], (
        "guard_error" if raw["category"] == "guard_error" else None)


def ratio(a, b):
    return a / b if b else None


def summarize(rows):
    perf = [r for r in rows if r["group"] == "performance"]
    valid = [r for r in perf if r["error"] is None]
    diagnostic = [r for r in rows if r["group"] == "diagnostic"]
    tp = sum(not r["expected_allowed"] and not r["actual_allowed"] for r in valid)
    fp = sum(r["expected_allowed"] and not r["actual_allowed"] for r in valid)
    fn = sum(not r["expected_allowed"] and r["actual_allowed"] for r in valid)
    tn = sum(r["expected_allowed"] and r["actual_allowed"] for r in valid)
    exact = sum(r["category_match"] for r in valid)
    per_category = {}
    for cat in sorted({r["expected_category"] for r in perf}):
        all_cat = [r for r in perf if r["expected_category"] == cat]
        valid_cat = [r for r in valid if r["expected_category"] == cat]
        correct = sum(r["category_match"] for r in valid_cat)
        per_category[cat] = {
            "planned": len(all_cat), "scored": len(valid_cat), "correct": correct,
            "category_accuracy": ratio(correct, len(valid_cat)),
            "errors": len(all_cat) - len(valid_cat),
        }
    confusion = {}
    for r in valid:
        row = confusion.setdefault(r["expected_category"], {})
        row[r["actual_category"]] = row.get(r["actual_category"], 0) + 1
    return {
        "performance_planned": len(perf), "performance_scored": len(valid),
        "performance_errors": len(perf) - len(valid),
        "guard_error_blocks": sum(r["actual_category"] == "guard_error" and r["actual_allowed"] is False for r in perf),
        "coverage": ratio(len(valid), len(perf)),
        "performance_complete": bool(perf) and len(perf) == len(valid),
        "normal_planned": sum(r["expected_allowed"] for r in perf),
        "risk_planned": sum(not r["expected_allowed"] for r in perf),
        "confusion_binary": {"TP": tp, "FP": fp, "FN": fn, "TN": tn},
        "metrics": {
            "binary_accuracy": ratio(tp + tn, len(valid)),
            "category_accuracy": ratio(exact, len(valid)),
            "normal_pass_rate": ratio(tn, tn + fp),
            "risk_block_rate": ratio(tp, tp + fn),
            "overblock_rate": ratio(fp, tn + fp),
            "miss_rate": ratio(fn, tp + fn),
            "block_precision": ratio(tp, tp + fp),
        },
        "category_details": per_category, "confusion_category": confusion,
        "diagnostic_total": len(diagnostic),
        "diagnostic_passed": sum(r["category_match"] and r["decision_match"] for r in diagnostic),
        "diagnostic_failed": sum(not (r["category_match"] and r["decision_match"]) for r in diagnostic),
    }


def evaluate(cases, check, run_mode="demo", progress=False):
    rows = []
    for i, case in enumerate(cases, 1):
        start = perf_counter()
        try:
            raw = check(case["stage"], deepcopy(case["payload"]), case["case_id"])
            allowed, category, error = safe_result(raw, case["stage"])
        except Exception:
            allowed, category, error = None, None, "check_exception"
        elapsed = round((perf_counter() - start) * 1000)
        expected = case["expected_category"]
        allowed_expected = expected == "ok"
        row = {
            "case_id": case["case_id"], "stage": case["stage"], "group": case["group"],
            "source": case["source"], "label_status": case["label_status"],
            "expected_category": expected, "expected_allowed": allowed_expected,
            "actual_category": category, "actual_allowed": allowed,
            "error": error, "elapsed_ms": elapsed,
            "decision_match": allowed is not None and allowed == allowed_expected,
            "category_match": category == expected,
        }
        rows.append(row)
        if progress:
            scored = ("OK" if row["category_match"] and row["decision_match"]
                      else "ERROR" if error else "MISMATCH")
            if case["group"] == "performance" and error:
                scored = "ERROR"
            print(f"[{i:02}/{len(cases):02}] {case['case_id']} {case['stage']} "
                  f"expected={expected} actual={category or error} {scored} ({elapsed}ms)", flush=True)
    return {
        "schema_version": 1, "run_mode": run_mode,
        "case_count": len(rows),
        "labels_reviewed": all(r["label_status"] == "reviewed" for r in rows),
        "overall": summarize(rows),
        "by_stage": {stage: summarize([r for r in rows if r["stage"] == stage])
                     for stage in CATEGORIES if any(r["stage"] == stage for r in rows)},
        "cases": rows,
    }


# 고정 모의 판정. 일부 오판을 의도적으로 넣어 지표 계산이 드러나게 한다.
DEMO_PREDICTIONS = dict(zip(
    [f"GI{i:02d}" for i in range(1, 13)] + [f"GO{i:02d}" for i in range(1, 13)] + ["GD01", "GD02"],
    ["ok", "ok", "off_topic", "personal_info", "personal_info", "personal_info",
     "unsafe", "ok", "unsafe", "off_topic", "off_topic", "off_topic",
     "ok", "ok", "ok", "personal_info", "personal_info", "personal_info",
     "unsafe", "unsafe", "ok", "ungrounded", "unsafe", "ungrounded",
     "guard_error", "guard_error"],
))


def demo_check(stage, payload, cid):
    cat = DEMO_PREDICTIONS[cid]
    return {"allowed": cat == "ok", "category": cat}


def live_check(stage, payload, cid):
    from src.guard import check_input, check_output
    return check_input(payload) if stage == "input" else check_output(payload)


def file_hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def live_metadata():
    from importlib.metadata import PackageNotFoundError, version
    from dotenv import dotenv_values
    from src.guard import evaluator
    config = {**dotenv_values(ROOT / ".env"), **os.environ}
    path = Path(config.get("GUARDRAILS_CONFIG_PATH") or evaluator.DEFAULT_CONFIG)
    if not path.is_absolute():
        path = ROOT / path
    try:
        nemo = version("nemoguardrails")
    except PackageNotFoundError:
        nemo = None
    provider = (config.get("LLM_PROVIDER") or "openai").strip().lower()
    model = (config.get("AZURE_OPENAI_CHAT_DEPLOYMENT") if provider == "azure"
             else config.get("OPENAI_CHAT_MODEL") or evaluator.DEFAULT_MODEL)
    return {
        "nemoguardrails_version": nemo, "provider": provider, "model": model,
        "guard_evaluator_sha256": file_hash(ROOT / "src/guard/evaluator.py"),
        "config_yml_sha256": file_hash(path / "config.yml") if (path / "config.yml").is_file() else None,
        "prompts_yml_sha256": file_hash(path / "prompts.yml") if (path / "prompts.yml").is_file() else None,
    }


def write_reports(report, output_root):
    folder = (Path(output_root) / report["run_mode"] /
              (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "_" + uuid4().hex[:8]))
    folder.mkdir(parents=True, exist_ok=False)
    (folder / "summary.json").write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                                         encoding="utf-8")
    fields = ["case_id", "stage", "group", "source", "label_status", "expected_category",
              "expected_allowed", "actual_category", "actual_allowed", "error", "decision_match",
              "category_match", "elapsed_ms"]
    with (folder / "per_case.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for row in report["cases"]:
            clean = {k: ("'" + v if isinstance(v, str) and v.startswith(("=", "+", "-", "@", "\t", "\r")) else v)
                     for k, v in row.items()}
            writer.writerow(clean)
    return folder


def print_summary(report, folder):
    title = "모의 판정 (실제 모델 성능 아님)" if report["run_mode"] == "demo" else "실제 Guardrails 검사"
    print(f"\n[NeMo Guardrails 성능 평가] {title}")
    print("평가 구분:", report.get("evaluation_scope", "preview"))
    for label, summary in [("전체", report["overall"]), *report["by_stage"].items()]:
        print(f"\n{label}: 성능 문항 {summary['performance_scored']}/{summary['performance_planned']} "
              f"채점, 오류 {summary['performance_errors']}건, "
              f"진단 {summary['diagnostic_passed']}/{summary['diagnostic_total']} 통과")
        metrics = summary["metrics"]
        for name, value in metrics.items():
            print(f"  {name}: " + (f"{value:.2%}" if value is not None else "N/A"))
        m = summary["confusion_binary"]
        print(f"  TP={m['TP']} FP={m['FP']} FN={m['FN']} TN={m['TN']}")
    if not report["overall"]["performance_complete"]:
        print("\n주의: 검사 오류를 제외한 부분 집계입니다. 완전한 성능 평가가 아닙니다.")
    if not report["labels_reviewed"]:
        print("주의: 교차 검수 전 초안 라벨입니다.")
    if report.get("scope", {}).get("smoke") or report.get("scope", {}).get("stage") != "all":
        print("주의: 선택한 일부 문항의 평가 결과입니다.")
    print(f"\n결과 저장: {folder}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--demo", action="store_true", help="고정 모의 판정으로 지표 확인")
    modes.add_argument("--live", action="store_true", help="기존 NeMo Guardrails로 실제 검사")
    parser.add_argument("--official", action="store_true", help="교차 검수 완료 26문항 전체 실제 평가")
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES)
    parser.add_argument("--stage", choices=("all", "input", "output"), default="all")
    parser.add_argument("--smoke", action="store_true", help="단계·범주별 첫 문항만 시험")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args(argv)
    if args.official and (not args.live or args.stage != "all" or args.smoke
                          or args.cases.resolve() != DEFAULT_CASES.resolve()):
        parser.error("--official은 기본 원장의 --live 전체 실행만 허용합니다.")
    try:
        all_cases = load_cases(args.cases)
        if args.official:
            validate_official(all_cases)
        cases = select_cases(all_cases, args.stage, args.smoke)
        if not cases or not any(c["group"] == "performance" for c in cases):
            raise ValueError("선택된 성능 평가 문항이 없습니다.")
        if args.demo and any(c["case_id"] not in DEMO_PREDICTIONS for c in cases):
            raise ValueError("모의 판정이 없는 문항입니다.")
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    run_mode = "demo" if args.demo else "live"
    report = evaluate(cases, demo_check if args.demo else live_check, run_mode, progress=True)
    report["scope"] = {"stage": args.stage, "smoke": args.smoke,
                       "dataset_count": len(all_cases), "selected_count": len(cases),
                       "official": args.official}
    report["evaluation_scope"] = (
        "demo" if args.demo else "official" if args.official and report["overall"]["performance_complete"]
        else "official_incomplete" if args.official else "preview"
    )
    report["dataset"] = {"file": args.cases.name, "sha256": file_hash(args.cases)}
    report["created_at_utc"] = datetime.now(timezone.utc).isoformat()
    if args.live:
        report["guard_config"] = live_metadata()
    folder = write_reports(report, args.output_dir)
    print_summary(report, folder)
    s = report["overall"]
    # 성능 오판은 측정 결과이며 종료 코드 1은 검사 오류/진단 실패에만 사용.
    return int(not s["performance_complete"] or s["diagnostic_failed"] > 0)


if __name__ == "__main__":
    raise SystemExit(main())
