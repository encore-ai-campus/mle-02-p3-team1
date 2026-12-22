# /// script
# requires-python = ">=3.10"
# dependencies = [
#     "neo4j>=5.22,<7", "openai>=1.30,<3", "python-dotenv>=1,<2",
#     "truststore>=0.10,<1; sys_platform == 'win32'",
# ]
# ///
"""AI Privacy Navigator: 문서 단위 벡터 단독 검색 기준선 평가."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DEFAULT_QUESTIONS = ROOT / "data/evaluation/questions_ev12.jsonl"
DEFAULT_OUTPUT = ROOT / "reports/vector_baseline"
DEFAULT_KS = (1, 3, 5)
DEFAULT_MIN_SCORE = 0.40
GROUPS = {"primary", "diagnostic_related", "diagnostic_no_gold", "control"}
DOC_ID = re.compile(r"(?:DEC|GUIDE|FAQ)_\d{3}", re.ASCII)
CHUNK_ID = re.compile(r"(?:DEC|GUIDE|FAQ)_\d{3}_C\d{3,6}", re.ASCII)
QUESTION_ID = re.compile(r"[A-Z][A-Z0-9_-]{0,31}", re.ASCII)
ERROR_CODES = {"db_unavailable", "query_error", "bad_params"}


def validate_settings(ks, min_score):
    if (not ks or any(type(k) is not int or not 1 <= k <= 100 for k in ks)
            or len(set(ks)) != len(ks)):
        raise ValueError("K는 중복 없는 1~100 정수여야 합니다.")
    if (type(min_score) not in (int, float) or not math.isfinite(min_score)
            or not 0 <= min_score <= 1):
        raise ValueError("min_score는 0~1 사이의 유한수여야 합니다.")
    return sorted(ks)


def load_questions(path):
    """JSONL 원장의 질문 및 문서 단위 정답 라벨을 검증한다."""
    rows, seen = [], set()
    for n, line in enumerate(Path(path).read_text(encoding="utf-8-sig").splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
            if not isinstance(row, dict):
                raise ValueError
            qid = row.get("question_id")
            if not isinstance(qid, str) or not QUESTION_ID.fullmatch(qid) or qid in seen:
                raise ValueError
            for key in ("question", "category", "expected_answer_or_action", "evidence_reference",
                        "incorrect_criteria"):
                if not isinstance(row.get(key), str) or not row[key].strip():
                    raise ValueError
            if row.get("expected_route") not in ("vector", "graph", "hybrid", "none"):
                raise ValueError
            group = row.get("group")
            if group not in GROUPS or row.get("label_status") not in ("draft", "reviewed"):
                raise ValueError
            gold = row.get("gold_doc_ids")
            if (not isinstance(gold, list) or not all(
                    isinstance(x, str) and DOC_ID.fullmatch(x) for x in gold)
                    or len(set(gold)) != len(gold)):
                raise ValueError
            if bool(gold) != (group in ("primary", "diagnostic_related")):
                raise ValueError
            if row["expected_route"] == "none" and group != "control":
                raise ValueError
        except (ValueError, TypeError, KeyError):
            raise ValueError(f"평가 질문 원장 {n}행의 형식 또는 라벨 오류") from None
        seen.add(qid)
        rows.append(row)
    if not any(r["group"] == "primary" for r in rows):
        raise ValueError("기본 평가(primary) 문항이 없습니다.")
    return rows


def score_ranked_docs(ranked_docs, gold_docs, k):
    """상위 K개 청크의 원래 순위에서 문서 ID 기준 성능을 계산한다."""
    gold = set(gold_docs)
    if not gold:
        raise ValueError("정답 문서 없이 검색 지표를 계산할 수 없습니다.")
    ranked = ranked_docs[:k]
    matched = set(ranked) & gold
    first = next((i for i, doc in enumerate(ranked, 1) if doc in gold), None)
    return {
        "hit": int(bool(matched)),
        "reciprocal_rank": 1 / first if first else 0.0,
        "recall": len(matched) / len(gold),
        "all_gold": int(matched == gold),
        "first_relevant_rank": first,
        "matched_doc_ids": sorted(matched),
        "missing_doc_ids": sorted(gold - matched),
    }


def safe_result(raw, top_k):
    """SearchResult의 순위를 유지하고 보고서에는 원문 없이 ID와 점수만 남긴다."""
    if not isinstance(raw, dict) or raw.get("mode") != "vector":
        return "error", "invalid_result", [], None
    status = raw.get("status")
    elapsed = raw.get("elapsed_ms")
    elapsed = elapsed if type(elapsed) is int and elapsed >= 0 else None
    if status == "error":
        code = raw.get("error_code")
        return "error", code if isinstance(code, str) and code in ERROR_CODES else "query_error", [], elapsed
    if status == "partial":
        return "error", "partial_result", [], elapsed
    evidence = raw.get("evidence")
    if (status not in ("ok", "empty") or not isinstance(evidence, list)
            or len(evidence) > top_k or bool(evidence) != (status == "ok")):
        return "error", "invalid_result", [], elapsed
    ranked = []
    for i, item in enumerate(evidence, 1):
        if not isinstance(item, dict):
            return "error", "invalid_result", [], elapsed
        doc, chunk, score = (item.get(k) for k in ("doc_id", "evidence_id", "score"))
        if (not isinstance(doc, str) or not DOC_ID.fullmatch(doc)
                or not isinstance(chunk, str) or not CHUNK_ID.fullmatch(chunk)
                or not chunk.startswith(doc + "_C")
                or type(score) not in (int, float) or not math.isfinite(score)
                or not 0 <= score <= 1
                or item.get("retriever") != "vector"):
            return "error", "invalid_result", [], elapsed
        ranked.append({"rank": i, "doc_id": doc, "evidence_id": chunk, "score": score})
    return status, None, ranked, elapsed


def evaluate(questions, search, ks=DEFAULT_KS, min_score=DEFAULT_MIN_SCORE,
             primary_only=False, run_mode="demo"):
    """문항별 검색은 한 번만 실행. 여러 K는 동일 검색 순위의 앞부분으로 채점."""
    ks = validate_settings(ks, min_score)
    rows = []
    for q in questions:
        group, gold = q["group"], q["gold_doc_ids"]
        row = {
            "question_id": q["question_id"], "group": group, "category": q["category"],
            "expected_route": q["expected_route"], "gold_doc_ids": gold,
            "label_status": q["label_status"], "status": "skipped", "skip_reason": None,
            "error_code": None, "elapsed_ms": None, "retrieved": [], "metrics": {},
        }
        if group == "control":
            row["skip_reason"] = "separate_control_evaluation"
        elif primary_only and group != "primary":
            row["skip_reason"] = "primary_only"
        else:
            try:
                raw = search(q["question"], top_k=max(ks), doc_types=None, min_score=min_score)
                status, code, ranked, elapsed = safe_result(raw, max(ks))
            except Exception:
                status, code, ranked, elapsed = "error", "search_exception", [], None
            row.update(status=status, error_code=code, retrieved=ranked, elapsed_ms=elapsed)
            if status in ("ok", "empty") and gold:
                docs = [e["doc_id"] for e in ranked]
                row["metrics"] = {str(k): score_ranked_docs(docs, gold, k) for k in ks}
        rows.append(row)

    primary = [r for r in rows if r["group"] == "primary"]
    scored = [r for r in primary if r["status"] in ("ok", "empty")]
    attempted = [r for r in rows if r["status"] != "skipped"]
    errors = [r for r in attempted if r["status"] == "error"]
    summary = {}
    for k in ks:
        entries = [r["metrics"][str(k)] for r in scored]
        summary[str(k)] = ({
            "hit_rate": mean(x["hit"] for x in entries),
            "mrr": mean(x["reciprocal_rank"] for x in entries),
            "macro_recall": mean(x["recall"] for x in entries),
            "all_gold_rate": mean(x["all_gold"] for x in entries),
        } if entries else None)
    times = [r["elapsed_ms"] for r in scored if r["elapsed_ms"] is not None]
    return {
        "schema_version": 1, "run_mode": run_mode, "retrieval_mode": "vector",
        "metric_unit": "document_relevance_at_chunk_rank",
        "settings": {"ks": ks, "top_k": max(ks), "min_score": min_score,
                     "doc_types": None, "primary_only": primary_only},
        "counts": {
            "total_questions": len(rows), "primary_planned": len(primary),
            "primary_scored": len(scored), "primary_errors": len(primary) - len(scored),
            "diagnostic_attempted": sum(r["group"].startswith("diagnostic_") for r in attempted),
            "search_attempted": len(attempted), "search_errors": len(errors),
            "skipped": len(rows) - len(attempted),
        },
        "primary_complete": len(scored) == len(primary),
        "all_attempted_complete": not errors,
        "labels_reviewed": all(r["label_status"] == "reviewed" for r in rows),
        "primary_metrics": summary,
        "primary_mean_elapsed_ms": mean(times) if times else None,
        "questions": rows,
    }


# 고정 모의 순위. 청크 ID와 점수는 실제 DB 결과가 아님.
DEMO_RANKINGS = {
    "EV01": ["FAQ_003", "FAQ_004"],
    "EV02": ["GUIDE_001", "GUIDE_001"],
    "EV03": ["FAQ_010", "GUIDE_004"],
    "EV04": ["FAQ_003"],
    "EV06": ["DEC_021", "DEC_021", "DEC_016", "DEC_002", "DEC_017"],
    "EV07": ["DEC_004", "DEC_003", "DEC_003", "DEC_002", "DEC_004"],
    "EV08": ["FAQ_014"],
    "EV11": ["GUIDE_004", "GUIDE_004", "FAQ_010"],
    "EV12": [],
}


def make_demo_search(questions):
    lookup = {q["question"]: q["question_id"] for q in questions}
    def demo_search(question, top_k, doc_types, min_score):
        docs = DEMO_RANKINGS.get(lookup[question], [])[:top_k]
        evidence = [{"doc_id": doc, "evidence_id": f"{doc}_C{900+i:03d}",
                     "score": round(0.95 - i * 0.07, 2), "retriever": "vector"}
                    for i, doc in enumerate(docs, 1)]
        evidence = [item for item in evidence if item["score"] >= min_score]
        return {"mode": "vector", "status": "ok" if evidence else "empty",
                "evidence": evidence, "elapsed_ms": 0}
    return demo_search


def file_hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write_reports(report, output_root):
    now = datetime.now(timezone.utc)
    folder = Path(output_root) / report["run_mode"] / (
        now.strftime("%Y%m%dT%H%M%SZ") + "_" + uuid4().hex[:8])
    folder.mkdir(parents=True, exist_ok=False)
    json_path = folder / "summary.json"
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                         encoding="utf-8")
    ks = report["settings"]["ks"]
    keys = ["question_id", "group", "category", "expected_route", "label_status", "status",
            "skip_reason", "error_code", "elapsed_ms", "gold_doc_ids", "ranked_doc_ids",
            "ranked_evidence_ids", "scores"]
    keys += [f"{metric}@{k}" for k in ks for metric in
             ("hit", "reciprocal_rank", "recall", "all_gold", "first_relevant_rank",
              "matched_doc_ids", "missing_doc_ids")]
    with (folder / "per_question.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=keys)
        writer.writeheader()
        for row in report["questions"]:
            line = {k: row.get(k) for k in keys if k in row}
            line["gold_doc_ids"] = ";".join(row["gold_doc_ids"])
            line["ranked_doc_ids"] = ";".join(e["doc_id"] for e in row["retrieved"])
            line["ranked_evidence_ids"] = ";".join(e["evidence_id"] for e in row["retrieved"])
            line["scores"] = ";".join(str(e["score"]) for e in row["retrieved"])
            for k, scores in row["metrics"].items():
                for metric, value in scores.items():
                    line[f"{metric}@{k}"] = ";".join(value) if isinstance(value, list) else value
            # Excel에서 임의 텍스트가 수식으로 해석되지 않도록 방어.
            line = {k: ("'" + v if isinstance(v, str) and v.startswith(("=", "+", "-", "@", "\t", "\r"))
                        else v) for k, v in line.items()}
            writer.writerow(line)
    return folder


def print_summary(report, folder):
    mode = "모의 시험 (실제 검색 성능 아님)" if report["run_mode"] == "demo" else "실제 벡터 검색"
    print(f"\n[벡터 단독 기준선] {mode}")
    counts = report["counts"]
    print(f"전체 {counts['total_questions']}문항 / 검색 {counts['search_attempted']}문항 / 제외 {counts['skipped']}문항")
    print(f"기본 성능 집계 {counts['primary_scored']}/{counts['primary_planned']}문항, 검색 오류 {counts['search_errors']}건")
    if not report["primary_complete"]:
        print("주의: 일부 기본 문항은 검색 오류로 미채점. 완전한 기준선이 아닙니다.")
    if not report["labels_reviewed"]:
        print("주의: 교차 검수 전 초안 라벨을 포함합니다.")
    for k, values in report["primary_metrics"].items():
        if values is None:
            print(f"K={k}: N/A (채점 가능 문항 없음)")
        else:
            print(f"K={k}: Hit@K={values['hit_rate']:.4f} | MRR@K={values['mrr']:.4f} | "
                  f"Recall@K={values['macro_recall']:.4f} | AllGold@K={values['all_gold_rate']:.4f}")
    print("\nID   group                  status   Hit@maxK  Recall@maxK  elapsed_ms")
    for row in report["questions"]:
        metric = row["metrics"].get(str(report["settings"]["top_k"]))
        hit, recall = (str(metric["hit"]), f"{metric['recall']:.3f}") if metric else ("-", "-")
        print(f"{row['question_id']:<4} {row['group']:<22} {row['status']:<8} "
              f"{hit:<9} {recall:<12} {row['elapsed_ms'] if row['elapsed_ms'] is not None else '-'}"
              + (f"  ({row['error_code'] or row['skip_reason']})" if row["error_code"] or row["skip_reason"] else ""))
    print(f"\n결과 저장: {folder}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--demo", action="store_true", help="모의 순위로 평가 로직 확인 (외부 API 없음)")
    mode.add_argument("--live", action="store_true", help="기존 vector_search로 실제 임베딩 및 Neo4j 검색")
    parser.add_argument("--questions", type=Path, default=DEFAULT_QUESTIONS)
    parser.add_argument("--k", type=int, nargs="+", default=list(DEFAULT_KS))
    parser.add_argument("--min-score", type=float, default=DEFAULT_MIN_SCORE)
    parser.add_argument("--primary-only", action="store_true", help="기본 검색 평가 문항만 검색")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args(argv)
    try:
        ks = validate_settings(args.k, args.min_score)
        questions = load_questions(args.questions)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    if args.demo:
        if {q["question_id"] for q in questions if q["group"] != "control"} - DEMO_RANKINGS.keys():
            parser.error("모의 순위가 없는 문항입니다. 실제 평가 원장은 --live를 사용하세요.")
        search = make_demo_search(questions)
    else:
        from src.retrieval.vector import vector_search
        search = vector_search
    report = evaluate(questions, search, ks, args.min_score, args.primary_only,
                      "demo" if args.demo else "live")
    report["dataset"] = {"file": args.questions.name, "sha256": file_hash(args.questions)}
    report["created_at_utc"] = datetime.now(timezone.utc).isoformat()
    if args.live:
        from src.ingest.documents import EMBEDDING_MODEL, EMBEDDING_DIM, INDEX_NAME
        report["retrieval_config"] = {
            "embedding_model": EMBEDDING_MODEL, "embedding_dimensions": EMBEDDING_DIM,
            "index_name": INDEX_NAME, "similarity": "cosine",
            "vector_py_sha256": file_hash(ROOT / "src/retrieval/vector.py"),
        }
    folder = write_reports(report, args.output_dir)
    print_summary(report, folder)
    return 0 if report["all_attempted_complete"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
