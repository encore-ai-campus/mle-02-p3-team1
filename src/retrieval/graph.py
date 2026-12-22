"""graph_schema 4절의 고정 Cypher(C1~C4)로 Neo4j를 조회해 근거가 붙은 SearchResult를 돌려준다."""

from __future__ import annotations

import argparse
from functools import lru_cache
from hashlib import sha256
import json
import logging
from pathlib import Path
import sys
from time import perf_counter
from typing import TYPE_CHECKING

# python src/retrieval/graph.py로 직접 실행할 때도 프로젝트 모듈을 사용한다.
PROJECT_ROOT = Path(__file__).resolve().parents[2]
if __package__ in (None, ""):
    sys.path.insert(0, str(PROJECT_ROOT))

from src.ingest.documents import (
    IngestError,
    describe_error,
    neo4j_driver,
    read_documents,
    read_search_manifest,
    settings,
)

if TYPE_CHECKING:
    from src.agent.state import Evidence, Path as GraphPath, SearchResult


logger = logging.getLogger(__name__)

STATUSES = ("pending", "verified")

# graph_schema.md 4절 Cypher를 그대로 옮긴다. 바꿀 때는 문서와 함께 바꾼다.
QUERIES = {
    "C1": """
MATCH (d1:Decision {doc_id:$doc_id})-[x1:RAISED]->
      (r:Requirement {requirement_id:$req})
WHERE r.status IN $allowed_status AND x1.status IN $allowed_status
OPTIONAL MATCH (d2:Decision)-[x2:RAISED]->(r)
WHERE d2 <> d1 AND x2.status IN $allowed_status
OPTIONAL MATCH (d2)-[:HAS_OUTCOME]->(m:Measure)
WHERE m.doc_id=d2.doc_id AND m.status IN $allowed_status
OPTIONAL MATCH (m)-[f:FOR_REQUIREMENT]->(r)
WHERE f.finding_id=x2.finding_id AND f.status IN $allowed_status
RETURN DISTINCT d1.doc_id AS source, r.requirement_id AS req,
       x1.finding_id AS source_finding, x1.role AS source_role,
       x1.fact_refs AS source_facts, x1.judgment_refs AS source_judgment,
       d2.doc_id AS other, x2.finding_id AS other_finding,
       x2.role AS other_role, x2.fact_refs AS other_facts,
       x2.judgment_refs AS other_judgment,
       m.measure_id AS mid, m.kind AS kind, m.outcome AS outcome,
       m.amount_krw AS amount, m.amount_scope AS amount_scope,
       m.order_refs AS orders, f.finding_id AS linked_finding,
       f.link_refs AS links
ORDER BY other, other_finding, mid
""",
    "C2": """
MATCH (d:Decision {doc_id:$doc_id})-[x:RAISED]->(r:Requirement)
WHERE x.status IN $allowed_status AND r.status IN $allowed_status
OPTIONAL MATCH (r)-[:CHECKED_BY]->(c:Checklist)
OPTIONAL MATCH (c)-[s:SUPPORTED_BY]->(g:Chunk)<-[:HAS_CHUNK]-(a:Guide)
RETURN d.doc_id AS doc_id, x.finding_id AS finding, x.role AS role,
       x.fact_refs AS facts, x.judgment_refs AS judgment,
       r.requirement_id AS req, c.check_id AS chk, c.status AS check_status,
       c.text AS item, c.request_ids AS request_ids,
       collect(DISTINCT CASE WHEN a IS NOT NULL THEN
         [a.doc_id,g.chunk_id,s.span_id] END) AS check_evidence
ORDER BY req, finding, chk
""",
    "C3": """
MATCH (i:Issue {issue_id:$issue_id})-[:HAS_REQUIREMENT]->(r:Requirement)
WHERE r.status IN $allowed_status
OPTIONAL MATCH (r)-[s:SUPPORTED_BY]->(g:Chunk)<-[:HAS_CHUNK]-(a:Guide)
WITH i,r,collect(DISTINCT CASE WHEN a IS NOT NULL THEN
     [a.doc_id,g.chunk_id,s.span_id] END) AS req_evidence
OPTIONAL MATCH (r)-[:CHECKED_BY]->(c:Checklist)
OPTIONAL MATCH (c)-[t:SUPPORTED_BY]->(h:Chunk)<-[:HAS_CHUNK]-(b:Guide)
RETURN i.issue_id AS issue, r.requirement_id AS req, req_evidence,
       c.check_id AS chk, c.text AS item, c.status AS check_status,
       c.request_ids AS request_ids,
       collect(DISTINCT CASE WHEN b IS NOT NULL THEN
         [b.doc_id,h.chunk_id,t.span_id] END) AS check_evidence
ORDER BY req, chk
""",
    "C4": """
MATCH (d:Decision {doc_id:$doc_id})-[:HAS_OUTCOME]->(m:Measure)
WHERE m.doc_id=d.doc_id AND m.status IN $allowed_status
OPTIONAL MATCH (m)-[f:FOR_REQUIREMENT]->(r:Requirement)
WHERE f.status IN $allowed_status AND r.status IN $allowed_status
OPTIONAL MATCH (d)-[x:RAISED]->(r)
WHERE x.finding_id=f.finding_id AND x.status IN $allowed_status
RETURN DISTINCT d.doc_id AS doc_id, m.measure_id AS mid,
       m.kind AS kind, m.outcome AS outcome, m.amount_krw AS amount,
       m.amount_scope AS amount_scope, m.order_refs AS orders,
       m.reason_refs AS reasons, r.requirement_id AS req,
       f.finding_id AS linked_finding, f.link_refs AS links,
       x.finding_id AS finding, x.role AS role,
       x.fact_refs AS facts, x.judgment_refs AS judgment
ORDER BY mid, finding
""",
}

PARAMS = {"C1": ("doc_id", "req"), "C2": ("doc_id",), "C3": ("issue_id",), "C4": ("doc_id",)}

# 행에서 근거 ID를 꺼낼 칸. 목록 칸은 span ID 목록, 묶음 칸은 [doc_id, chunk_id, span_id] 목록이다.
REF_FIELDS = {
    "C1": ("source_facts", "source_judgment", "other_facts", "other_judgment", "orders", "links"),
    "C2": ("facts", "judgment"),
    "C3": (),
    "C4": ("orders", "reasons", "links", "facts", "judgment"),
}
TRIPLE_FIELDS = {"C1": (), "C2": ("check_evidence",), "C3": ("req_evidence", "check_evidence"), "C4": ()}
CHECK_FIELDS = ("chk", "check_status", "item", "request_ids", "check_evidence")


class SearchFailure(Exception):
    """검색 실패를 팀 인터페이스의 오류 코드로 전달한다."""


@lru_cache(maxsize=1)
def _load_spans() -> dict[str, dict]:
    rows = {}
    path = PROJECT_ROOT / "data" / "spans.jsonl"
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        if line.strip():
            row = json.loads(line)
            rows[row["span_id"]] = row
    return rows


@lru_cache(maxsize=1)
def _load_documents() -> dict:
    selected = read_search_manifest(PROJECT_ROOT / "data" / "sources.jsonl")
    return {doc.doc_id: doc for doc in read_documents(PROJECT_ROOT, selected)}


def _restore(span_id: str):
    """spans 원장의 구절을 원문과 대조해 Evidence로 만든다. 맞지 않으면 None."""
    span = _load_spans().get(span_id)
    if span is None:
        return None
    document = _load_documents().get(span["doc_id"])
    start, end, quote = span.get("start"), span.get("end"), span.get("quote")
    if (
        document is None
        or span.get("source_hash") != document.source_hash
        or type(start) is not int or type(end) is not int
        or not 0 <= start < end <= len(document.text)
        or document.text[start:end] != quote
        or sha256(quote.encode("utf-8")).hexdigest() != span.get("quote_hash")
    ):
        return None
    return {
        "evidence_id": span_id,
        "span_id": span_id,
        "doc_id": span["doc_id"],
        "title": span.get("title"),
        "url": span.get("url"),
        "chunk_ids": list(span.get("chunk_ids") or []),
        "start": start,
        "end": end,
        "source_hash": span["source_hash"],
        "quote": quote,
        "page": span.get("page"),
        "role": span.get("evidence_role"),
        "retriever": "graph",
        "score": None,
        "path_ids": [],
    }


def _path(template: str, row: dict):
    """행이 지난 경로를 interface_spec의 Path 형식으로 적는다."""
    if template == "C1":
        nodes = [row["source"], row["req"], row["other"], row["mid"]]
        rels, dirs, hops = ["RAISED", "RAISED", "HAS_OUTCOME"], ["out", "in", "out"], 3
        checks, extra = ["x2.finding_id = f.finding_id"], ["FOR_REQUIREMENT"]
    elif template == "C2":
        nodes = [row["doc_id"], row["req"], row["chk"]]
        rels, dirs, hops = ["RAISED", "CHECKED_BY"], ["out", "out"], 2
        checks, extra = [], ["SUPPORTED_BY"]
    elif template == "C3":
        nodes = [row["issue"], row["req"], row["chk"]]
        rels, dirs, hops = ["HAS_REQUIREMENT", "CHECKED_BY"], ["out", "out"], 2
        checks, extra = [], ["SUPPORTED_BY"]
    else:
        nodes = [row["doc_id"], row["mid"], row["req"]]
        rels, dirs, hops = ["HAS_OUTCOME", "FOR_REQUIREMENT"], ["out", "out"], 1
        checks, extra = ["x.finding_id = f.finding_id"], ["RAISED"]
    node_ids = [node for node in nodes if node]
    return {
        "path_id": f"{template}:" + "-".join(node_ids),
        "node_ids": node_ids,
        "relationship_types": rels[: max(len(node_ids) - 1, 0)],
        "directions": dirs[: max(len(node_ids) - 1, 0)],
        "primary_hops": hops,
        "validation_edges": extra,
        "property_checks": checks,
    }


def _refs(template: str, row: dict) -> list[str]:
    refs = []
    for field in REF_FIELDS[template]:
        refs.extend(ref for ref in row.get(field) or [] if isinstance(ref, str))
    for field in TRIPLE_FIELDS[template]:
        refs.extend(item[2] for item in row.get(field) or [] if item and item[2])
    return list(dict.fromkeys(refs))


def _filter_rows(template: str, rows: list[dict], allowed: tuple[str, ...], missing: list[str]) -> list[dict]:
    kept = []
    for row in rows:
        if template == "C1":
            # 다른 사건의 판단과 처분 연결이 둘 다 있고 같은 판단일 때만 귀속 후보로 둔다.
            if not row["other_finding"] or not row["linked_finding"] or row["other_finding"] != row["linked_finding"]:
                continue
        if template in ("C2", "C3"):
            if row["chk"] is None:
                missing.append(f"{row['req']}:checklist")
            elif row["check_status"] not in allowed:
                # 허용 밖이거나 null인 점검 항목은 누락으로 두고 표시하지 않는다.
                missing.append(row["chk"])
                row = {**row, **{field: None for field in CHECK_FIELDS}}
        if template == "C3" and not row["req_evidence"]:
            missing.append(f"{row['req']}:requirement_evidence")
        kept.append(row)
    return kept


def _run(config, template: str, params: dict, allowed: tuple[str, ...]) -> list[dict]:
    from neo4j.exceptions import DriverError, Neo4jError

    try:
        with neo4j_driver(config) as driver:
            with driver.session(database=config.get("NEO4J_DATABASE") or "neo4j") as session:
                return session.execute_read(
                    lambda tx: [record.data() for record in tx.run(QUERIES[template], **params, allowed_status=list(allowed))]
                )
    except DriverError as error:
        raise SearchFailure("db_unavailable") from error
    except Neo4jError as error:
        code = error.code or ""
        unavailable = code.startswith("Neo.ClientError.Security.") or code.endswith(".DatabaseUnavailable")
        raise SearchFailure("db_unavailable" if unavailable else "query_error") from error


def graph_search(
    template: str,
    params: dict,
    allowed_status: tuple[str, ...] = ("verified",),
) -> SearchResult:
    """고정 Cypher 하나를 실행하고 행·근거·경로를 팀 SearchResult 형식으로 반환한다."""
    started = perf_counter()
    result: SearchResult = {
        "status": "error", "mode": "graph", "template": template if template in QUERIES else None,
        "rows": [], "evidence": [], "paths": [], "missing": [],
        "fallback": None, "error_code": None, "truncated": False, "elapsed_ms": 0,
    }
    stage = "input"
    try:
        allowed = tuple(allowed_status) if isinstance(allowed_status, (list, tuple)) else ()
        if (
            template not in QUERIES
            or not isinstance(params, dict)
            or any(not isinstance(params.get(key), str) or not params[key].strip() for key in PARAMS[template])
            or not allowed or any(status not in STATUSES for status in allowed)
        ):
            result["error_code"] = "bad_params"
            return result
        query_params = {key: params[key].strip() for key in PARAMS[template]}

        stage = "settings"
        # 보안 검사 와이파이처럼 인증서를 끼워 넣는 망에서도 OS 인증서 저장소로 검증한다(Windows·맥 공통).
        try:
            import truststore

            truststore.inject_into_ssl()
        except ImportError:
            pass
        config = settings(PROJECT_ROOT)

        stage = "neo4j_search"
        rows = _run(config, template, query_params, allowed)
        missing: list[str] = []
        rows = _filter_rows(template, rows, allowed, missing)

        stage = "evidence"
        evidence: dict[str, dict] = {}
        paths: dict[str, dict] = {}
        for row in rows:
            path = _path(template, row)
            paths.setdefault(path["path_id"], path)
            for span_id in _refs(template, row):
                if span_id not in evidence:
                    restored = _restore(span_id)
                    if restored is None:
                        missing.append(span_id)
                        continue
                    evidence[span_id] = restored
                if path["path_id"] not in evidence[span_id]["path_ids"]:
                    evidence[span_id]["path_ids"].append(path["path_id"])

        result["rows"] = rows
        result["evidence"] = list(evidence.values())
        result["paths"] = list(paths.values())
        result["missing"] = list(dict.fromkeys(missing))
        if not rows:
            result["status"] = "empty"
        else:
            result["status"] = "partial" if result["missing"] else "ok"
    except SearchFailure as error:
        result["error_code"] = str(error)
        logger.debug("[%s] FAIL: %s", stage, describe_error(error.__cause__ or error))
    except (IngestError, ImportError, OSError, KeyError, ValueError) as error:
        result["error_code"] = "query_error"
        logger.debug("[%s] FAIL: %s", stage, describe_error(error))
    finally:
        result["elapsed_ms"] = round((perf_counter() - started) * 1000)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("template", choices=sorted(QUERIES))
    parser.add_argument("--doc-id")
    parser.add_argument("--req")
    parser.add_argument("--issue-id")
    parser.add_argument("--allowed-status", nargs="+", default=["verified"], choices=STATUSES)
    parser.add_argument("--debug", action="store_true", help="실패 단계와 오류 종류만 stderr에 표시")
    args = parser.parse_args()
    if args.debug:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(message)s"))
        logger.addHandler(handler)
        logger.setLevel(logging.DEBUG)
        logger.propagate = False
    params = {key: value for key, value in (("doc_id", args.doc_id), ("req", args.req), ("issue_id", args.issue_id)) if value}
    result = graph_search(args.template, params, tuple(args.allowed_status))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(result["status"] == "error")


if __name__ == "__main__":
    raise SystemExit(main())
