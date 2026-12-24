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
FINAL_QUESTIONS = ROOT / "eval/questions_eval.jsonl"
FINAL_OUTPUT = ROOT / "eval/results/vector_baseline"
DEFAULT_SOURCES = ROOT / "data/sources.jsonl"
FINAL_COUNT = 24
FINAL_LABEL = "fixed"  # 팀 교차 검수·고정 원장
REVIEWED_LABELS = frozenset({"reviewed", FINAL_LABEL})
SOURCE_HASH = re.compile(r"[0-9a-f]{64}", re.ASCII)
ROUTES = ("vector", "graph", "hybrid")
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


def load_questions(path, *, content=None):
    """JSONL 원장의 질문 및 문서 단위 정답 라벨을 검증한다."""
    rows, seen = [], set()
    for n, line in enumerate((Path(path).read_bytes() if content is None else content).decode("utf-8-sig").splitlines(), 1):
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
            if group not in GROUPS or row.get("label_status") not in ("draft", "reviewed", FINAL_LABEL):
                raise ValueError
            gold = row.get("gold_doc_ids")
            if (not isinstance(gold, list) or not all(
                    isinstance(x, str) and DOC_ID.fullmatch(x) for x in gold)
                    or len(set(gold)) != len(gold)):
                raise ValueError
            # control은 별도 평가 대상이다. 금액 비교 후 판단 거절 등에는
            # 실제 근거 문서 ID가 존재할 수 있으므로 원장 그대로 허용한다.
            if group in ("primary", "diagnostic_related") and not gold:
                raise ValueError
            if group == "diagnostic_no_gold" and gold:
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


def load_source_hashes(content):
    """팀 원장의 검색 대상 문서 ID와 원문 SHA-256만 가져온다."""
    sources, seen = {}, set()
    for n, line in enumerate(content.decode("utf-8-sig").splitlines(), 1):
        if not line.strip():
            continue
        try:
            item = json.loads(line)
            doc = item["doc_id"]
            digest = item["source_hash"]
            use = item["use"]
            if (not isinstance(doc, str) or not DOC_ID.fullmatch(doc) or doc in seen
                    or not isinstance(digest, str) or not SOURCE_HASH.fullmatch(digest)
                    or use not in ("graph", "search", "keep_only")):
                raise ValueError
        except (ValueError, TypeError, KeyError):
            raise ValueError(f"출처 원장 {n}행의 형식 오류") from None
        seen.add(doc)
        if use != "keep_only":
            sources[doc] = digest
    if not sources:
        raise ValueError("검색 대상 문서가 출처 원장에 없습니다.")
    return sources


def validate_official(questions, ks, min_score, primary_only):
    if len(questions) != FINAL_COUNT:
        raise ValueError(f"공식 평가 원장은 정확히 {FINAL_COUNT}문항이어야 합니다.")
    if not all(q["label_status"] == FINAL_LABEL for q in questions):
        raise ValueError("공식 평가 전 모든 문항의 교차 검수·고정(label_status=fixed)이 필요합니다.")
    if ks != list(DEFAULT_KS) or min_score != DEFAULT_MIN_SCORE or primary_only:
        raise ValueError("공식 평가는 K=1,3,5 / min_score=0.40 / 전체 문항 조건을 유지합니다.")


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


def safe_result(raw, top_k, min_score=0.0, source_hashes=None):
    """팀 SearchResult / Evidence 검증. 불완전한 순위를 성능으로 집계하지 않는다."""
    if not isinstance(raw, dict) or raw.get("mode") != "vector":
        return "error", "invalid_result", [], None
    elapsed = raw.get("elapsed_ms")
    if type(elapsed) is not int or elapsed < 0:
        return "error", "invalid_result", [], None
    if (not {"template", "fallback", "error_code", "rows", "paths", "missing",
             "truncated", "evidence"}.issubset(raw)
            or raw["template"] is not None or raw["fallback"] is not None
            or raw["rows"] != [] or raw["paths"] != []
            or not isinstance(raw["missing"], list)
            or type(raw["truncated"]) is not bool):
        return "error", "invalid_result", [], elapsed
    status = raw.get("status")
    evidence = raw["evidence"]
    if status == "error":
        code = raw["error_code"]
        if evidence != []:
            return "error", "invalid_result", [], elapsed
        return "error", code if isinstance(code, str) and code in ERROR_CODES else "invalid_result", [], elapsed
    if status == "partial" or raw["missing"]:
        return "error", "partial_result", [], elapsed
    if raw["truncated"]:
        return "error", "truncated_result", [], elapsed
    if (status not in ("ok", "empty") or raw["error_code"] is not None
            or not isinstance(evidence, list) or len(evidence) > top_k
            or bool(evidence) != (status == "ok")):
        return "error", "invalid_result", [], elapsed
    ranked, seen = [], set()
    required = {"evidence_id", "span_id", "doc_id", "title", "url", "chunk_ids",
                "start", "end", "source_hash", "quote", "page", "role",
                "retriever", "score", "path_ids"}
    for i, item in enumerate(evidence, 1):
        if not isinstance(item, dict) or not required.issubset(item):
            return "error", "invalid_result", [], elapsed
        doc, chunk, score = (item[k] for k in ("doc_id", "evidence_id", "score"))
        digest = item["source_hash"]
        if (not isinstance(doc, str) or not DOC_ID.fullmatch(doc)
                or not isinstance(chunk, str) or not CHUNK_ID.fullmatch(chunk)
                or not chunk.startswith(doc + "_C") or chunk in seen
                or type(score) not in (int, float) or not math.isfinite(score)
                or not min_score <= score <= 1
                or (ranked and score > ranked[-1]["score"])
                or item["retriever"] != "vector" or item["span_id"] is not None
                or item["chunk_ids"] != [chunk] or item["path_ids"] != []
                or item["role"] is not None
                or not isinstance(item["title"], str) or not item["title"].strip()
                or not isinstance(item["url"], str) or not item["url"].strip()
                or not isinstance(item["quote"], str) or not item["quote"]
                or type(item["start"]) is not int or type(item["end"]) is not int
                or not 0 <= item["start"] < item["end"]
                or not isinstance(digest, str) or not SOURCE_HASH.fullmatch(digest)
                or (item["page"] is not None and
                    (type(item["page"]) is not int or item["page"] < 1))):
            return "error", "invalid_result", [], elapsed
        if source_hashes is not None and source_hashes.get(doc) != digest:
            return "error", "source_mismatch", [], elapsed
        seen.add(chunk)
        ranked.append({"rank": i, "doc_id": doc, "evidence_id": chunk, "score": score})
    return status, None, ranked, elapsed


def aggregate(rows, ks):
    scored = [r for r in rows if r["status"] in ("ok", "empty")]
    summary = {}
    for k in ks:
        entries = [r["metrics"][str(k)] for r in scored]
        summary[str(k)] = ({
            "hit_rate": mean(x["hit"] for x in entries),
            "mrr": mean(x["reciprocal_rank"] for x in entries),
            "macro_recall": mean(x["recall"] for x in entries),
            "all_gold_rate": mean(x["all_gold"] for x in entries),
        } if entries else None)
    return summary


def evaluate(questions, search, ks=DEFAULT_KS, min_score=DEFAULT_MIN_SCORE,
             primary_only=False, run_mode="demo", *, source_hashes=None):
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
                status, code, ranked, elapsed = safe_result(raw, max(ks), min_score, source_hashes)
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
    summary = aggregate(primary, ks)
    route_metrics = {}
    for route in ROUTES:
        subset = [r for r in primary if r["expected_route"] == route]
        route_metrics[route] = {
            "planned": len(subset),
            "scored": sum(r["status"] in ("ok", "empty") for r in subset),
            "metrics": aggregate(subset, ks),
        }
    times = [r["elapsed_ms"] for r in scored if r["elapsed_ms"] is not None]
    return {
        "schema_version": 2, "run_mode": run_mode, "retrieval_mode": "vector",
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
        # 기존 보고서 필드 유지. 팀의 fixed도 교차 검수가 완료된 라벨이다.
        "labels_reviewed": all(r["label_status"] in REVIEWED_LABELS for r in rows),
        "primary_metrics": summary,
        "primary_by_expected_route": route_metrics,
        "comparison": {
            "primary_question_ids": [r["question_id"] for r in primary],
            "scored_question_ids": [r["question_id"] for r in scored],
            "rank_unit": "vector_chunk",
            "relevance_unit": "document_id",
            "budget": max(ks),
        },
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
                     "score": round(0.95 - i * 0.07, 2), "retriever": "vector",
                     "span_id": None, "chunk_ids": [f"{doc}_C{900+i:03d}"],
                     "title": "모의 문서", "url": "https://example.invalid/",
                     "start": 0, "end": 4, "source_hash": "0" * 64,
                     "quote": "모의근거", "page": None, "role": None, "path_ids": []}
                    for i, doc in enumerate(docs, 1)]
        evidence = [item for item in evidence if item["score"] >= min_score]
        return {"mode": "vector", "status": "ok" if evidence else "empty",
                "evidence": evidence, "elapsed_ms": 0, "template": None, "rows": [],
                "paths": [], "missing": [], "fallback": None, "error_code": None,
                "truncated": False}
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
    print("평가 구분: " + ("공식 24문항" if report.get("evaluation_scope") == "official" else "개발/예비 평가"))
    if report.get("source_ledger") and report["run_mode"] == "live":
        print("출처 원장 대조: 반환 근거의 문서 ID 및 source_hash 검사 (전체 DB 동일성 보증 아님)")
    elif report["run_mode"] == "live":
        print("주의: 출처 원장 없음. 원문 버전 대조 없이 예비 평가합니다.")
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
    parser.add_argument("--official", action="store_true", help="교차 검수 완료 24문항 공식 평가")
    parser.add_argument("--questions", type=Path, help="평가 원장 경로")
    parser.add_argument("--sources", type=Path, default=DEFAULT_SOURCES, help="자료 버전/원문 해시 검사용 출처 원장")
    parser.add_argument("--k", type=int, nargs="+", default=list(DEFAULT_KS))
    parser.add_argument("--min-score", type=float, default=DEFAULT_MIN_SCORE)
    parser.add_argument("--primary-only", action="store_true", help="기본 검색 평가 문항만 검색")
    parser.add_argument("--output-dir", type=Path)
    args = parser.parse_args(argv)
    if args.official and not args.live:
        parser.error("--official은 --live에서만 사용할 수 있습니다.")
    args.questions = args.questions or (FINAL_QUESTIONS if args.official else DEFAULT_QUESTIONS)
    args.output_dir = args.output_dir or (FINAL_OUTPUT if args.official else DEFAULT_OUTPUT)
    source_hashes = None
    source_ledger = None
    try:
        ks = validate_settings(args.k, args.min_score)
        if args.official and not args.questions.is_file():
            raise ValueError("최종 질문 원장이 없습니다. 팀 교차 검수 완료 후 eval/questions_eval.jsonl을 준비하세요.")
        question_bytes = args.questions.read_bytes()
        questions = load_questions(args.questions, content=question_bytes)
        if args.official:
            validate_official(questions, ks, args.min_score, args.primary_only)
        if args.live and (args.sources.is_file() or args.official or args.sources != DEFAULT_SOURCES):
            if not args.sources.is_file():
                raise ValueError("출처 원장 data/sources.jsonl이 없습니다.")
            source_bytes = args.sources.read_bytes()
            source_hashes = load_source_hashes(source_bytes)
            if any(doc not in source_hashes for q in questions for doc in q["gold_doc_ids"]):
                raise ValueError("정답 문서 ID가 검색 대상 출처 원장과 일치하지 않습니다.")
            source_ledger = {"file": args.sources.name,
                             "sha256": hashlib.sha256(source_bytes).hexdigest(),
                             "search_doc_count": len(source_hashes)}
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
                      "demo" if args.demo else "live", source_hashes=source_hashes)
    report["evaluation_scope"] = "official" if args.official else "preview"
    report["dataset"] = {"file": args.questions.name, "sha256": hashlib.sha256(question_bytes).hexdigest()}
    report["source_ledger"] = source_ledger
    report["comparison"].update(dataset_sha256=report["dataset"]["sha256"],
                                sources_sha256=source_ledger["sha256"] if source_ledger else None,
                                complete=report["primary_complete"] and report["all_attempted_complete"])
    report["created_at_utc"] = datetime.now(timezone.utc).isoformat()
    if args.live:
        from src.ingest.documents import EMBEDDING_MODEL, EMBEDDING_DIM, INDEX_NAME
        report["retrieval_config"] = {
            "embedding_model": EMBEDDING_MODEL, "embedding_dimensions": EMBEDDING_DIM,
            "index_name": INDEX_NAME, "similarity": "cosine",
            "vector_py_sha256": file_hash(ROOT / "src/retrieval/vector.py"),
            "baseline_py_sha256": file_hash(Path(__file__)),
        }
    folder = write_reports(report, args.output_dir)
    print_summary(report, folder)
    return 0 if report["all_attempted_complete"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
