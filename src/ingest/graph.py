# /// script
# requires-python = ">=3.10"
# dependencies = [
#     "neo4j>=5.22,<7",
#     "python-dotenv>=1,<2",
#     # [추가 1] Windows의 시스템 인증서 검증을 사용하기 위한 의존성입니다.
#     "truststore>=0.10,<1; sys_platform == 'win32'",
# ]
# ///
"""Load reviewed graph metadata onto the existing AI Privacy Navigator corpus."""

import argparse
from collections import defaultdict
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import sys

from documents import (
    Chunk,
    Document,
    IngestError,
    describe_error,
    neo4j_driver,
    read_documents,
    read_search_manifest,
    settings,
    split_document,
    verify_manifest,
)


STATUSES = {"pending", "verified"}
NODE_KEYS = {
    "Issue": "issue_id",
    "Requirement": "requirement_id",
    "Checklist": "check_id",
    "Measure": "measure_id",
}
ENDPOINT_KEYS = NODE_KEYS | {"Decision": "doc_id", "Chunk": "chunk_id"}
# Start label, relationship type, end label, identifying relationship property.
LINK_TYPES = {
    "RAISED": ("Decision", "RAISED", "Requirement", "finding_id"),
    "HAS_OUTCOME": ("Decision", "HAS_OUTCOME", "Measure", None),
    "FOR_REQUIREMENT": ("Measure", "FOR_REQUIREMENT", "Requirement", "finding_id"),
    "HAS_REQUIREMENT": ("Issue", "HAS_REQUIREMENT", "Requirement", None),
    "CHECKED_BY": ("Requirement", "CHECKED_BY", "Checklist", None),
    "Requirement/SUPPORTED_BY": ("Requirement", "SUPPORTED_BY", "Chunk", "span_id"),
    "Checklist/SUPPORTED_BY": ("Checklist", "SUPPORTED_BY", "Chunk", "span_id"),
}


@dataclass
class Plan:
    documents: dict[str, Document]
    chunks: dict[str, Chunk]
    span_count: int
    nodes: dict[str, list[dict]]
    links: dict[str, list[dict]]


def read_ledger(path, id_key):
    rows = {}
    for number, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except ValueError:
            raise IngestError(f"{path.name} {number}행의 JSON 형식을 확인하세요.") from None
        row_id = row.get(id_key) if isinstance(row, dict) else None
        if not isinstance(row_id, str) or not row_id.strip() or row_id in rows:
            raise IngestError(f"{path.name} {number}행에 {id_key}가 없거나 중복되었습니다.")
        if id_key != "span_id" and row.get("status") not in STATUSES:
            raise IngestError(f"{path.name}의 검수 상태를 확인하세요. {row_id}")
        rows[row_id] = row
    if not rows:
        raise IngestError(f"{path.name}에 적재할 항목이 없습니다.")
    return rows


def map_spans(spans, documents, chunks_by_doc):
    span_chunks = {}
    for span_id, span in spans.items():
        document = documents.get(span["doc_id"])
        start, end = span["start"], span["end"]
        if (
            document is None
            or span["source_hash"] != document.source_hash
            or type(start) is not int
            or type(end) is not int
            or not 0 <= start < end <= len(document.text)
        ):
            raise IngestError(f"근거의 문서 해시 또는 원문 좌표가 다릅니다. {span_id}")
        quote = document.text[start:end]
        if quote != span["quote"] or sha256(quote.encode("utf-8")).hexdigest() != span["quote_hash"]:
            raise IngestError(f"근거 구절 또는 quote_hash가 원문과 다릅니다. {span_id}")

        overlaps = [chunk for chunk in chunks_by_doc[document.doc_id] if chunk.start < end and start < chunk.end]
        cursor = start
        slices = []
        for chunk in overlaps:
            if chunk.start > cursor:
                break
            stop = min(chunk.end, end)
            if cursor < stop:
                slices.append(chunk.text[cursor - chunk.start:stop - chunk.start])
                cursor = stop
        if cursor != end or "".join(slices) != quote:
            raise IngestError(f"근거 범위를 청크에서 온전히 복원할 수 없습니다. {span_id}")
        span_chunks[span_id] = [chunk.chunk_id for chunk in overlaps]
    return span_chunks


def validate_refs(spans, refs, owner, *, doc_id=None, guide_only=False, required=True):
    if not isinstance(refs, list) or (required and not refs):
        raise IngestError(f"근거 ID 목록을 확인하세요. {owner}")
    for ref in refs:
        span = spans.get(ref) if isinstance(ref, str) else None
        if (
            span is None
            or (doc_id is not None and span["doc_id"] != doc_id)
            or (guide_only and not span["doc_id"].startswith("GUIDE_"))
        ):
            raise IngestError(f"근거 ID의 문서 범위가 올바르지 않습니다. {owner}: {ref}")


def link(left, right, identity=None, **props):
    return {"left": left, "right": right, "identity": identity, "props": props}


def build_plan(root):
    data = root / "data"
    selected = read_search_manifest(data / "sources.jsonl")
    loaded_docs = read_documents(root, selected)
    verify_manifest(selected, loaded_docs)
    documents = {doc.doc_id: doc for doc in loaded_docs}
    chunks_by_doc = {doc.doc_id: list(split_document(doc)) for doc in loaded_docs}
    chunks = {chunk.chunk_id: chunk for parts in chunks_by_doc.values() for chunk in parts}

    findings = read_ledger(data / "findings.jsonl", "finding_id")
    measures = read_ledger(data / "measures.jsonl", "measure_id")
    checklist = read_ledger(data / "checklist.jsonl", "check_id")
    spans = read_ledger(data / "spans.jsonl", "span_id")
    span_chunks = map_spans(spans, documents, chunks_by_doc)

    nodes = {label: [] for label in NODE_KEYS}
    links = {name: [] for name in LINK_TYPES}
    by_requirement = defaultdict(list)
    for check_id, row in checklist.items():
        by_requirement[row["requirement_id"]].append(row)
        validate_refs(spans, row["requirement_refs"], check_id, guide_only=True)
        validate_refs(spans, row["evidence_ids"], check_id, guide_only=True)
        nodes["Checklist"].append({key: row[key] for key in ("check_id", "text", "status", "request_ids")})
        links["CHECKED_BY"].append(link(row["requirement_id"], check_id))
        if row["status"] == "verified":
            for span_id in sorted(set(row["evidence_ids"])):
                for chunk_id in span_chunks[span_id]:
                    links["Checklist/SUPPORTED_BY"].append(link(check_id, chunk_id, span_id))

    issues = set()
    for req_id, items in sorted(by_requirement.items()):
        issue_ids = {row["issue_id"] for row in items}
        if len(issue_ids) != 1:
            raise IngestError(f"한 요건에 서로 다른 쟁점이 지정되었습니다. {req_id}")
        issue_id, = issue_ids
        issues.add(issue_id)
        verified = all(row["status"] == "verified" for row in items)
        nodes["Requirement"].append({
            "requirement_id": req_id,
            "condition": "\n".join(dict.fromkeys(
                row["condition"] for row in sorted(items, key=lambda row: row["check_id"]) if row.get("condition")
            )) or None,
            "status": "verified" if verified else "pending",
        })
        if verified:
            links["HAS_REQUIREMENT"].append(link(issue_id, req_id))
            for span_id in sorted({ref for row in items for ref in row["requirement_refs"]}):
                for chunk_id in span_chunks[span_id]:
                    links["Requirement/SUPPORTED_BY"].append(link(req_id, chunk_id, span_id))
    nodes["Issue"] = [{"issue_id": issue_id} for issue_id in sorted(issues)]

    graph_decisions = {
        doc_id for doc_id, row in selected.items() if doc_id.startswith("DEC_") and row["use"] == "graph"
    }
    for finding_id, row in findings.items():
        doc_id, req_id = row["doc_id"], row["requirement_id"]
        if doc_id not in graph_decisions or req_id not in by_requirement or row["role"] not in {"위반", "위반 소지"}:
            raise IngestError(f"지적 사항의 결정문, 요건 또는 역할을 확인하세요. {finding_id}")
        validate_refs(spans, row["fact_refs"], finding_id, doc_id=doc_id)
        validate_refs(spans, row["judgment_refs"], finding_id, doc_id=doc_id)
        props = {key: row[key] for key in ("role", "status", "fact_refs", "judgment_refs")}
        links["RAISED"].append(link(doc_id, req_id, finding_id, **props))

    for measure_id, row in measures.items():
        doc_id = row["doc_id"]
        if doc_id not in graph_decisions:
            raise IngestError(f"처분이 그래프 검색 대상 결정문에 속하지 않습니다. {measure_id}")
        validate_refs(spans, row["order_refs"], measure_id, doc_id=doc_id)
        validate_refs(spans, row.get("reason_refs", []), measure_id, doc_id=doc_id, required=False)
        outcome, amount = row["outcome"], row.get("amount_krw")
        if outcome == "imposed":
            valid_amount = type(amount) is int and amount > 0
        else:
            valid_amount = outcome in {"not_imposed", "nonmonetary"} and amount is None
        if not valid_amount:
            raise IngestError(f"처분 상태와 금액이 일치하지 않습니다. {measure_id}")
        props = {key: row[key] for key in ("measure_id", "doc_id", "kind", "outcome", "status", "order_refs")}
        props.update(amount_krw=amount, amount_scope=row.get("amount_scope"), reason_refs=row.get("reason_refs", []))
        nodes["Measure"].append(props)
        links["HAS_OUTCOME"].append(link(doc_id, measure_id))

        finding_id, req_id, refs = row.get("finding_id"), row.get("requirement_id"), row.get("link_refs", [])
        if not any((finding_id, req_id, refs)):
            continue
        finding = findings.get(finding_id)
        if finding is None or not req_id or finding["doc_id"] != doc_id or finding["requirement_id"] != req_id:
            raise IngestError(f"처분을 연결할 지적이 같은 사건·요건에 속하지 않습니다. {measure_id}")
        validate_refs(spans, refs, measure_id, doc_id=doc_id)
        links["FOR_REQUIREMENT"].append(link(measure_id, req_id, finding_id, status=row["status"], link_refs=refs))

    return Plan(documents, chunks, len(spans), nodes, links)


def check_corpus(tx, plan):
    documents = {}
    rows = tx.run("""
        MATCH (d)
        WHERE (d:Decision OR d:Guide) AND d.doc_id IN $ids
        RETURN d.doc_id AS id, labels(d) AS labels, d.source_hash AS hash
    """, ids=list(plan.documents))
    for row in rows:
        doc_id = row["id"]
        expected = plan.documents[doc_id]
        if doc_id in documents or expected.label not in row["labels"] or expected.source_hash != row["hash"]:
            raise IngestError(f"기존 Neo4j 문서의 라벨, 해시 또는 중복 여부를 확인하세요. {doc_id}")
        documents[doc_id] = row["hash"]
    missing = plan.documents.keys() - documents.keys()
    if missing:
        raise IngestError("기존 Neo4j에 문서가 없습니다. " + ", ".join(sorted(missing)))

    found = set()
    for row in tx.run("""
        MATCH (d)-[:HAS_CHUNK]->(c:Chunk)
        WHERE c.chunk_id IN $ids
        RETURN c.chunk_id AS id, d.doc_id AS owner, c.doc_id AS doc_id,
               c.start AS start, c.end AS end, c.source_hash AS source_hash,
               c.hash AS hash, c.text AS text, labels(d) AS labels
    """, ids=list(plan.chunks)):
        chunk_id = row["id"]
        expected = plan.chunks[chunk_id]
        if (
            chunk_id in found
            or row["owner"] != expected.doc_id
            or plan.documents[expected.doc_id].label not in row["labels"]
            or any(row[key] != getattr(expected, key) for key in ("doc_id", "start", "end", "source_hash", "hash", "text"))
        ):
            raise IngestError(f"기존 청크의 소유 관계, 원문 좌표, 해시 또는 본문이 다릅니다. {chunk_id}")
        found.add(chunk_id)
    missing = plan.chunks.keys() - found
    if missing:
        sample = ", ".join(sorted(missing)[:5])
        raise IngestError(f"기존 Neo4j에 청크 {len(missing)}개가 없습니다. 예시 {sample}")


def prepare_constraints(session):
    for label, key in NODE_KEYS.items():
        session.run(f"""
            CREATE CONSTRAINT {key} IF NOT EXISTS
            FOR (n:{label}) REQUIRE n.{key} IS UNIQUE
        """).consume()
    existing = {
        (tuple(row["labelsOrTypes"]), tuple(row["properties"]))
        for row in session.run("""
            SHOW CONSTRAINTS YIELD type, entityType, labelsOrTypes, properties
            WHERE entityType = 'NODE'
              AND type IN ['UNIQUENESS', 'NODE_PROPERTY_UNIQUENESS', 'NODE_KEY']
            RETURN labelsOrTypes, properties
        """)
    }
    missing = [f"{label}.{key}" for label, key in NODE_KEYS.items() if ((label,), (key,)) not in existing]
    if missing:
        raise IngestError("Neo4j에서 확인되지 않은 그래프 메타 유일 제약: " + ", ".join(missing))


def write_graph(tx, plan):
    check_corpus(tx, plan)
    created_nodes = created_links = 0
    for label, rows in plan.nodes.items():
        key = NODE_KEYS[label]
        result = tx.run(f"""
            UNWIND $rows AS row
            MERGE (node:{label} {{{key}: row.{key}}})
            SET node += row
            RETURN count(node) AS processed
        """, rows=rows)
        if result.single(strict=True)["processed"] != len(rows):
            raise IngestError(f"{label} 노드 수가 계획과 다릅니다.")
        created_nodes += result.consume().counters.nodes_created

    for name, rows in plan.links.items():
        left, rel_type, right, identity = LINK_TYPES[name]
        prop = f" {{{identity}: row.identity}}" if identity else ""
        result = tx.run(f"""
            UNWIND $rows AS row
            MATCH (a:{left} {{{ENDPOINT_KEYS[left]}: row.left}})
            MATCH (b:{right} {{{ENDPOINT_KEYS[right]}: row.right}})
            MERGE (a)-[r:{rel_type}{prop}]->(b)
            SET r += row.props
            RETURN count(r) AS processed
        """, rows=rows)
        if result.single(strict=True)["processed"] != len(rows):
            raise IngestError(f"{name} 관계 수가 계획과 다릅니다.")
        created_links += result.consume().counters.relationships_created
    return created_nodes, created_links


def print_plan(plan):
    print(f"원문 대조 완료 | 문서 {len(plan.documents)}건 · 청크 {len(plan.chunks)}개 · 근거 구절 {plan.span_count}개")
    print("메타 노드:", ", ".join(f"{label} {len(rows)}" for label, rows in plan.nodes.items()))
    print("요건 상태:", ", ".join(f"{r['requirement_id']}={r['status']}" for r in plan.nodes["Requirement"]))
    print("관계:", ", ".join(f"{name} {len(rows)}" for name, rows in plan.links.items()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("plan", "check", "load"))
    parser.add_argument("--project-root", type=Path, default=Path.cwd())
    args = parser.parse_args()
    try:
        plan = build_plan(args.project_root)
        print_plan(plan)
        if args.command == "plan":
            return 0
        config = settings(args.project_root)
        # [추가 2] Windows에서 Neo4j 드라이버를 불러오기 전에 시스템 인증서 검증을 활성화합니다.
        if sys.platform == "win32":
            import truststore

            truststore.inject_into_ssl()
        with neo4j_driver(config) as driver:
            with driver.session(database=config.get("NEO4J_DATABASE") or "neo4j") as session:
                session.execute_read(check_corpus, plan)
                print("기존 Neo4j 문서·청크와 소유 관계 대조 완료")
                if args.command == "load":
                    prepare_constraints(session)
                    nodes, links = session.execute_write(write_graph, plan)
                    print(f"그래프 적재 완료 | 신규 메타 노드 {nodes}개 · 신규 관계 {links}개")
        return 0
    except (KeyError, TypeError) as error:
        print(f"실행 중단 - 메타 원장 필드 형식을 확인하세요. {describe_error(error)}", file=sys.stderr)
    except Exception as error:
        print(f"실행 중단 - {describe_error(error)}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
