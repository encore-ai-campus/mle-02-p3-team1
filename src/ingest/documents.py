# /// script
# requires-python = ">=3.10"
# dependencies = ["neo4j>=5.22,<7", "openai>=1.30,<3", "python-dotenv>=1,<2"]
# ///
"""Prepare and load the approved AI Privacy Navigator search corpus."""

import argparse
from collections import Counter
from dataclasses import asdict, dataclass
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit


SEARCH_USES = {"graph", "search"}
DOC_LABELS = {"DEC": "Decision", "GUIDE": "Guide", "FAQ": "Guide"}
EXPECTED_COUNTS = {"DEC": 21, "GUIDE": 2, "FAQ": 8}
EMBEDDING_MODEL = "text-embedding-3-small"
EMBEDDING_DIM = 1536
INDEX_NAME = "chunk_embedding"
MAX_CHARS = 800
OVERLAP = 100
BATCH_SIZE = 32


class IngestError(Exception):
    """A safe, actionable error message for the operator."""


@dataclass(frozen=True)
class Document:
    doc_id: str
    title: str
    url: str
    date: str | None
    source: str
    source_hash: str
    text: str

    @property
    def label(self):
        return DOC_LABELS[self.doc_id.split("_", 1)[0]]


@dataclass(frozen=True)
class Chunk:
    chunk_id: str
    doc_id: str
    start: int
    end: int
    text: str
    source_hash: str
    hash: str


def read_documents(root, selected):
    documents = []
    for doc_id in selected:
        path = root / "data" / "raw" / f"{doc_id}.json"
        try:
            raw = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, UnicodeError, ValueError):
            raise IngestError(f"원문을 읽을 수 없습니다. {doc_id}, 위치 data/raw/") from None
        if not isinstance(raw, dict) or raw.get("doc_id") != doc_id:
            raise IngestError(f"파일명과 원문 doc_id가 다릅니다. {doc_id}")
        for field in ("title", "url", "source", "text"):
            if not isinstance(raw.get(field), str) or not raw[field].strip():
                raise IngestError(f"원문에 필수 값이 없습니다. {doc_id}.{field}")
        url = urlsplit(raw["url"])
        if url.scheme not in ("https", "http") or not url.hostname:
            raise IngestError(f"원문 URL을 확인하세요. {doc_id}")
        if raw.get("date") is not None and (
            not isinstance(raw["date"], str)
            or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw["date"])
        ):
            raise IngestError(f"원문 date 형식을 확인하세요. {doc_id}")
        documents.append(Document(
            doc_id, raw["title"], raw["url"], raw.get("date"), raw["source"],
            sha256(raw["text"].encode("utf-8")).hexdigest(), raw["text"],
        ))
    if len({document.source_hash for document in documents}) != len(documents):
        raise IngestError("같은 본문을 가진 검색 대상 문서가 있습니다.")
    return documents


def read_search_manifest(path):
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except (OSError, UnicodeError):
        raise IngestError("확정 원장 data/sources.jsonl을 읽을 수 없습니다.") from None
    selected = {}
    seen = set()
    for number, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except ValueError:
            raise IngestError(f"sources.jsonl {number}행의 JSON 형식을 확인하세요.") from None
        doc_id = row.get("doc_id") if isinstance(row, dict) else None
        if not isinstance(doc_id, str) or not doc_id:
            raise IngestError(f"sources.jsonl {number}행의 doc_id를 확인하세요.")
        if doc_id in seen:
            raise IngestError(f"확정 원장에 중복 doc_id가 있습니다. {doc_id}")
        seen.add(doc_id)
        use = row.get("use")
        if not isinstance(use, str) or not use.strip():
            raise IngestError(f"확정 원장의 use 값을 확인하세요. {doc_id}")
        if use not in SEARCH_USES:
            continue
        if not re.fullmatch(r"(DEC|GUIDE|FAQ)_\d{3}", doc_id):
            raise IngestError(f"검색 범위에 없는 문서 유형입니다. {doc_id}")
        selected[doc_id] = row
    counts = Counter(doc_id.split("_", 1)[0] for doc_id in selected)
    if counts != EXPECTED_COUNTS:
        actual = ", ".join(f"{kind} {counts[kind]}건" for kind in EXPECTED_COUNTS)
        raise IngestError(f"확정 원장의 검색 범위가 합의한 31건과 다릅니다. {actual}")
    return dict(sorted(selected.items()))


def verify_manifest(selected, documents):
    for document in documents:
        row = selected[document.doc_id]
        expected_hash = (
            row.get("source_hash") or row.get("text_hash") or row.get("text_sha256")
            or row.get("body_sha256") or row.get("hash") or row.get("sha256")
        )
        if not isinstance(expected_hash, str) or expected_hash.lower() != document.source_hash:
            raise IngestError(f"확정 원장의 본문 SHA-256과 다릅니다. {document.doc_id}")
        url = row.get("url") or row.get("source_url")
        if url is not None and url != document.url:
            raise IngestError(f"확정 원장의 출처 URL과 다릅니다. {document.doc_id}")


def split_document(document):
    start = 0
    number = 1
    while True:
        end = min(start + MAX_CHARS, len(document.text))
        text = document.text[start:end]
        if not text.strip():
            raise IngestError(f"공백만 있는 청크를 확인하세요. {document.doc_id}_C{number:03d}")
        yield Chunk(f"{document.doc_id}_C{number:03d}", document.doc_id,
                    start, end, text, document.source_hash,
                    sha256(text.encode("utf-8")).hexdigest())
        if end == len(document.text):
            return
        start = end - OVERLAP
        number += 1


def batches(items):
    for start in range(0, len(items), BATCH_SIZE):
        yield items[start:start + BATCH_SIZE]


def settings(root):
    from dotenv import dotenv_values

    return {**dotenv_values(root / ".env"), **os.environ}


def required(config, *names):
    missing = [name for name in names if not config.get(name)]
    if missing:
        raise IngestError("로컬 .env에서 설정을 확인하세요. " + ", ".join(missing))
    return [config[name] for name in names]


def neo4j_driver(config):
    from neo4j import GraphDatabase

    uri, user, password = required(config, "NEO4J_URI", "NEO4J_USERNAME", "NEO4J_PASSWORD")
    return GraphDatabase.driver(
        uri, auth=(user, password), connection_timeout=15,
        notifications_disabled_classifications=["UNRECOGNIZED"],
    )


def embedding_client(config):
    from openai import OpenAI

    if (config.get("OPENAI_EMBEDDING_MODEL") or EMBEDDING_MODEL) != EMBEDDING_MODEL:
        raise IngestError(f"OPENAI_EMBEDDING_MODEL은 {EMBEDDING_MODEL}이어야 합니다.")
    if (config.get("EMBEDDING_DIM") or str(EMBEDDING_DIM)) != str(EMBEDDING_DIM):
        raise IngestError(f"EMBEDDING_DIM은 {EMBEDDING_DIM}이어야 합니다.")
    key, = required(config, "OPENAI_API_KEY")
    return OpenAI(api_key=key, timeout=30, max_retries=2)


def embed(client, inputs):
    response = client.embeddings.create(
        model=EMBEDDING_MODEL, input=inputs, dimensions=EMBEDDING_DIM, encoding_format="float",
    )
    if response.model != EMBEDDING_MODEL or len(response.data) != len(inputs):
        raise IngestError("임베딩 응답의 모델 또는 벡터 개수가 요청과 다릅니다.")
    results = sorted(response.data, key=lambda row: row.index)
    if [row.index for row in results] != list(range(len(inputs))):
        raise IngestError("임베딩 응답의 입력 순서 또는 중복 인덱스를 확인하세요.")
    vectors = [row.embedding for row in results]
    for vector in vectors:
        if len(vector) != EMBEDDING_DIM or not all(map(math.isfinite, vector)) or not any(vector):
            raise IngestError("임베딩 응답에 유효하지 않은 벡터가 있습니다.")
    return vectors


def describe_error(error):
    if isinstance(error, IngestError):
        return str(error)
    # SDK 오류 본문에는 설정이나 원문이 포함될 수 있다.
    code = getattr(error, "status_code", None) or getattr(error, "code", None)
    code = str(code) if code else ""
    suffix = f", {code}" if re.fullmatch(r"[\w.]+", code) else ""
    return f"{type(error).__name__}{suffix}"


def check(config):
    failed = False
    try:
        with neo4j_driver(config) as driver:
            driver.verify_connectivity()
            with driver.session(database=config.get("NEO4J_DATABASE") or "neo4j") as session:
                value = session.execute_read(lambda tx: tx.run("RETURN 1 AS ok").single()["ok"])
        if value != 1:
            raise IngestError("Neo4j 테스트 쿼리의 결과가 예상과 다릅니다.")
        print("Neo4j: OK (설정한 DB에서 읽기 쿼리 성공)")
    except Exception as error:
        failed = True
        print("Neo4j: FAIL - " + describe_error(error), file=sys.stderr)

    try:
        with embedding_client(config) as client:
            vector, = embed(client, ["AI Privacy Navigator 연결 확인용 문장"])
        print(f"OpenAI: OK ({EMBEDDING_MODEL}, 벡터 1개, {len(vector)}차원)")
    except Exception as error:
        failed = True
        print("OpenAI: FAIL - " + describe_error(error), file=sys.stderr)
    return int(failed)


CONSTRAINTS = (
    ("decision_id", "Decision", "doc_id"),
    ("guide_id", "Guide", "doc_id"),
    ("chunk_id", "Chunk", "chunk_id"),
)


def prepare_schema(session):
    for name, label, key in CONSTRAINTS:
        session.run(
            f"CREATE CONSTRAINT {name} IF NOT EXISTS FOR (n:{label}) REQUIRE n.{key} IS UNIQUE"
        ).consume()
    definitions = session.run("SHOW CONSTRAINTS YIELD type, labelsOrTypes, properties")
    existing = {
        (tuple(row["labelsOrTypes"]), tuple(row["properties"]))
        for row in definitions if row["type"] in ("UNIQUENESS", "NODE_PROPERTY_UNIQUENESS")
    }
    if any(((label,), (key,)) not in existing for _, label, key in CONSTRAINTS):
        raise IngestError("기존 Neo4j 유일 제약 조건을 확인하세요.")
    session.run("""
        CREATE VECTOR INDEX chunk_embedding IF NOT EXISTS
        FOR (c:Chunk) ON (c.embedding)
        OPTIONS {indexConfig: {`vector.dimensions`: $dimension,
                               `vector.similarity_function`: 'cosine'}}
    """, dimension=EMBEDDING_DIM).consume()
    index = session.run("""
        SHOW VECTOR INDEXES YIELD name, entityType, labelsOrTypes, properties, options
        WHERE name = $name
        RETURN entityType, labelsOrTypes, properties, options
    """, name=INDEX_NAME).single()
    if index is None:
        raise IngestError(f"벡터 인덱스를 찾을 수 없습니다. {INDEX_NAME}")
    index_config = index["options"]["indexConfig"]
    similarity = str(index_config.get("vector.similarity_function", "")).lower()
    if (index["entityType"], index["labelsOrTypes"], index["properties"],
            index_config.get("vector.dimensions"), similarity) != (
        "NODE", ["Chunk"], ["embedding"], EMBEDDING_DIM, "cosine"
    ):
        raise IngestError(f"기존 벡터 인덱스의 대상·차원·유사도 설정을 확인하세요. {INDEX_NAME}")


def reusable_chunks(tx, chunks):
    expected = {chunk.chunk_id: chunk for chunk in chunks}
    rows = tx.run("""
        MATCH (c:Chunk)
        WHERE c.doc_id IN $doc_ids OR c.chunk_id IN $chunk_ids OR c.embedding IS NOT NULL
        OPTIONAL MATCH (owner)-[r:HAS_CHUNK]->(c)
        RETURN c.chunk_id AS chunk_id, c.doc_id AS doc_id, c.start AS start, c.end AS end,
               c.source_hash AS source_hash, c.hash AS hash, c.text AS text, c.embedding_model AS model,
               size(c.embedding) AS dimensions, collect(owner.doc_id) AS owner_ids,
               collect(labels(owner)) AS owner_labels, count(r) AS links
    """, doc_ids=sorted({chunk.doc_id for chunk in chunks}), chunk_ids=list(expected))
    reusable = set()
    seen = set()
    for row in rows:
        chunk_id = row["chunk_id"]
        target = expected.get(chunk_id)
        if target is None or chunk_id in seen:
            raise IngestError("공용 인덱스에 다른 자료나 중복 청크가 있습니다. DB 담당자와 확인하세요.")
        seen.add(chunk_id)
        owner_label = DOC_LABELS[target.doc_id.split("_", 1)[0]]
        if (
            any(row[field] != getattr(target, field)
                for field in ("doc_id", "start", "end", "source_hash", "text"))
            or row["hash"] not in (None, target.hash)
            or row["links"] > 1
            or (row["links"] == 1 and (row["owner_ids"] != [target.doc_id]
                                      or owner_label not in row["owner_labels"][0]))
        ):
            raise IngestError(f"기존 청크의 원문 또는 관계가 다릅니다. {chunk_id}")
        if (row["model"], row["dimensions"]) == (EMBEDDING_MODEL, EMBEDDING_DIM):
            reusable.add(chunk_id)
    return reusable


def write_corpus(tx, documents, chunks, embeddings):
    for document in documents:
        # 같은 문서 ID를 쓰는 적재 작업은 Neo4j 쓰기 잠금에서 직렬화된다.
        row = tx.run(f"""
            MERGE (d:{document.label} {{doc_id: $doc_id}})
            SET d.source_hash = coalesce(d.source_hash, $source_hash)
            SET d += $metadata
            RETURN d.source_hash AS source_hash
        """, doc_id=document.doc_id, source_hash=document.source_hash, metadata={
            "title": document.title, "url": document.url, "date": document.date,
            "source": document.source,
        }).single()
        if row["source_hash"] != document.source_hash:
            raise IngestError(f"이미 적재된 문서의 본문 해시가 다릅니다. {document.doc_id}")

    reusable = reusable_chunks(tx, chunks)
    missing_due_to_change = {chunk.chunk_id for chunk in chunks} - reusable - embeddings.keys()
    if missing_due_to_change:
        raise IngestError("적재 준비 중 기존 벡터가 바뀌었습니다. 다시 실행하세요.")
    labels = {document.doc_id: document.label for document in documents}
    for label in ("Decision", "Guide"):
        selected = [chunk for chunk in chunks if labels[chunk.doc_id] == label]
        for batch in batches(selected):
            records = [dict(asdict(chunk), embedding=embeddings.get(chunk.chunk_id)) for chunk in batch]
            count = tx.run(f"""
                UNWIND $batch AS row
                MATCH (d:{label} {{doc_id: row.doc_id}})
                MERGE (c:Chunk {{chunk_id: row.chunk_id}})
                SET c.doc_id = row.doc_id, c.start = row.start, c.end = row.end,
                    c.text = row.text, c.source_hash = row.source_hash, c.hash = row.hash,
                    c.embedding = coalesce(row.embedding, c.embedding),
                    c.embedding_model = $model
                MERGE (d)-[:HAS_CHUNK]->(c)
                RETURN count(c) AS written
            """, batch=records, model=EMBEDDING_MODEL).single()["written"]
            if count != len(records):
                raise IngestError("예상 청크 수와 적재 수가 다릅니다.")


def load(config, documents, chunks):
    if (config.get("NEO4J_VECTOR_INDEX") or INDEX_NAME) != INDEX_NAME:
        raise IngestError(f"NEO4J_VECTOR_INDEX는 {INDEX_NAME}이어야 합니다.")
    with neo4j_driver(config) as driver:
        driver.verify_connectivity()
        with driver.session(database=config.get("NEO4J_DATABASE") or "neo4j") as session:
            reusable = session.execute_read(reusable_chunks, chunks)
            missing = [chunk for chunk in chunks if chunk.chunk_id not in reusable]
            embeddings = {}
            if missing:
                with embedding_client(config) as client:
                    for batch in batches(missing):
                        vectors = embed(client, [chunk.text for chunk in batch])
                        embeddings.update({chunk.chunk_id: vector for chunk, vector in zip(batch, vectors)})
            prepare_schema(session)
            session.execute_write(write_corpus, documents, chunks, embeddings)
            print(f"적재 완료: 문서 {len(documents)}건, 청크 {len(chunks)}개 "
                  f"(새 임베딩 {len(missing)}개, 재사용 {len(reusable)}개)")
            session.run("CALL db.awaitIndex($name, 120)", name=INDEX_NAME).consume()
            print(f"벡터 인덱스 ONLINE: {INDEX_NAME}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, default=Path.cwd())
    parser.add_argument("command", choices=("check", "plan", "load"))
    args = parser.parse_args()
    try:
        if args.command == "check":
            return check(settings(args.project_root))
        selected = read_search_manifest(args.project_root / "data" / "sources.jsonl")
        documents = read_documents(args.project_root, selected)
        verify_manifest(selected, documents)
        chunks = [chunk for document in documents for chunk in split_document(document)]
        if args.command == "plan":
            print("출처 원장의 graph/search 대상과 본문 해시 대조: 완료")
            counts = Counter(chunk.doc_id for chunk in chunks)
            for document in documents:
                print(f"{document.doc_id}: {counts[document.doc_id]}개")
            print(f"합계: 문서 {len(documents)}건, 청크 {len(chunks)}개")
            return 0
        load(settings(args.project_root), documents, chunks)
        return 0
    except Exception as error:
        print("실행 중단 - " + describe_error(error), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
