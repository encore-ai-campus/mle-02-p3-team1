# /// script
# requires-python = ">=3.10"
# dependencies = [
#     "neo4j>=5.22,<7", "openai>=1.30,<3", "python-dotenv>=1,<2",
#     "truststore>=0.10,<1; sys_platform == 'win32'",
# ]
# ///
"""팀 Neo4j 벡터 인덱스에서 출처와 원문 위치가 포함된 청크를 조회한다."""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path
import sys
from time import perf_counter
from typing import TYPE_CHECKING

# uv run src/retrieval/vector.py로 직접 실행할 때도 프로젝트 모듈을 사용한다.
PROJECT_ROOT = Path(__file__).resolve().parents[2]
if __package__ in (None, ""):
    sys.path.insert(0, str(PROJECT_ROOT))

from src.ingest.documents import (
    INDEX_NAME,
    IngestError,
    describe_error,
    embed,
    embedding_client,
    neo4j_driver,
    settings,
)

if TYPE_CHECKING:
    from src.agent.state import Evidence, SearchResult


logger = logging.getLogger(__name__)

DEFAULT_TOP_K = 5
DEFAULT_MIN_SCORE = 0.40
DOC_PREFIXES = {"결정문": "DEC_", "가이드라인": "GUIDE_", "FAQ": "FAQ_"}

VECTOR_QUERY = """
CALL db.index.vector.queryNodes($index_name, $candidate_count, $vector)
YIELD node, score
WHERE score >= $min_score
MATCH (document)-[:HAS_CHUNK]->(node:Chunk)
WHERE document.doc_id = node.doc_id
  AND ((document:Decision AND document.doc_id STARTS WITH 'DEC_')
    OR (document:Guide AND (document.doc_id STARTS WITH 'GUIDE_'
                           OR document.doc_id STARTS WITH 'FAQ_')))
  AND ($prefixes IS NULL OR any(prefix IN $prefixes WHERE document.doc_id STARTS WITH prefix))
RETURN node.chunk_id AS evidence_id, document.doc_id AS doc_id,
       document.title AS title, document.url AS url,
       node.start AS start, node.end AS end, node.source_hash AS source_hash,
       node.text AS quote, score
ORDER BY score DESC, evidence_id
LIMIT $top_k
"""


class SearchFailure(Exception):
    """검색 실패를 팀 인터페이스의 오류 코드로 전달한다."""


def _search_chunks(tx, vector, top_k, prefixes, min_score) -> list[Evidence]:
    candidate_count = top_k
    if prefixes is not None:
        # 벡터 인덱스는 전체 문서에서 순위를 매긴 뒤 유형 필터를 적용한다.
        # 현재 743개 청크 규모에서는 전체 후보를 가져와 유형별 누락을 방지한다.
        candidate_count = tx.run(
            "MATCH (chunk:Chunk) WHERE chunk.embedding IS NOT NULL RETURN count(chunk) AS total"
        ).single(strict=True)["total"]
        if candidate_count == 0:
            return []

    records = tx.run(
        VECTOR_QUERY,
        index_name=INDEX_NAME,
        candidate_count=candidate_count,
        vector=vector,
        min_score=float(min_score),
        prefixes=prefixes,
        top_k=top_k,
    )
    return [
        {
            **record.data(),
            "span_id": None,
            "chunk_ids": [record["evidence_id"]],
            "page": None,
            "role": None,
            "retriever": "vector",
            "path_ids": [],
        }
        for record in records
    ]


def _embed_question(config, query):
    from openai import OpenAIError

    try:
        with embedding_client(config) as client:
            vector, = embed(client, [query])
        return vector
    except OpenAIError as error:
        raise SearchFailure("query_error") from error


def _retrieve(config, vector, top_k, prefixes, min_score):
    from neo4j.exceptions import DriverError, Neo4jError

    try:
        with neo4j_driver(config) as driver:
            with driver.session(database=config.get("NEO4J_DATABASE") or "neo4j") as session:
                return session.execute_read(_search_chunks, vector, top_k, prefixes, min_score)
    except DriverError as error:
        raise SearchFailure("db_unavailable") from error
    except Neo4jError as error:
        code = error.code or ""
        unavailable = code.startswith("Neo.ClientError.Security.") or code.endswith(".DatabaseUnavailable")
        raise SearchFailure("db_unavailable" if unavailable else "query_error") from error


def vector_search(
    query: str,
    top_k: int = DEFAULT_TOP_K,
    doc_types: list[str] | None = None,
    min_score: float = DEFAULT_MIN_SCORE,
) -> SearchResult:
    """질문을 임베딩하고 유사도순의 원문 청크를 팀 SearchResult 형식으로 반환한다."""
    started = perf_counter()
    result: SearchResult = {
        "status": "error", "mode": "vector", "template": None,
        "rows": [], "evidence": [], "paths": [], "missing": [],
        "fallback": None, "error_code": None, "truncated": False, "elapsed_ms": 0,
    }
    stage = "input"
    try:
        if (
            not isinstance(query, str) or not query.strip()
            or type(top_k) is not int or top_k < 1
            or type(min_score) not in (int, float) or not 0 <= min_score <= 1
            or (doc_types is not None and (
                not isinstance(doc_types, list)
                or any(not isinstance(kind, str) or kind not in DOC_PREFIXES for kind in doc_types)
            ))
        ):
            result["error_code"] = "bad_params"
            return result

        if doc_types == []:
            result["status"] = "empty"
            return result

        stage = "settings"
        # Neo4j 연결 전에 Windows 시스템 인증서 검증을 적용한다.
        if sys.platform == "win32":
            import truststore

            truststore.inject_into_ssl()

        config = settings(PROJECT_ROOT)
        if (config.get("NEO4J_VECTOR_INDEX") or INDEX_NAME) != INDEX_NAME:
            raise IngestError(f"NEO4J_VECTOR_INDEX는 {INDEX_NAME}이어야 합니다.")
        prefixes = [DOC_PREFIXES[kind] for kind in doc_types] if doc_types is not None else None
        stage = "embedding"
        logger.debug("[embedding] 시작")
        vector = _embed_question(config, query.strip())
        logger.debug("[embedding] OK: %d차원", len(vector))
        stage = "neo4j_search"
        logger.debug("[neo4j_search] 시작")
        result["evidence"] = _retrieve(config, vector, top_k, prefixes, min_score)
        logger.debug("[neo4j_search] OK: %d건", len(result["evidence"]))
        result["status"] = "ok" if result["evidence"] else "empty"
    except SearchFailure as error:
        result["error_code"] = str(error)
        cause = error.__cause__ or error
        # SDK 예외 본문과 요청 데이터는 출력하지 않는다.
        logger.debug("[%s] FAIL: %s", stage, describe_error(cause))
        if cause.__cause__ is not None:
            logger.debug("[%s] 하위 오류: %s", stage, type(cause.__cause__).__name__)
    except (IngestError, ImportError, OSError) as error:
        result["error_code"] = "query_error"
        logger.debug("[%s] FAIL: %s", stage, describe_error(error))
    finally:
        result["elapsed_ms"] = round((perf_counter() - started) * 1000)
    return result



def _print_table(headers: tuple[str, ...], rows: list[tuple[str, ...]]) -> None:
    widths = [max(map(len, column)) for column in zip(headers, *rows)]
    print(" | ".join(value.ljust(width) for value, width in zip(headers, widths)))
    print("-+-".join("-" * width for width in widths))
    for row in rows:
        print(" | ".join(value.ljust(width) for value, width in zip(row, widths)))


def _print_section(title: str, *, first: bool = False) -> None:
    """CLI의 각 출력 영역을 구분한다."""
    if not first:
        print()
    print("=" * 72)
    print(f"[{title}]")
    print("=" * 72)


def print_search_table(result: SearchResult, show_quote: bool = False) -> None:
    """검색 요약과 출처를 표시하고, 요청 시 청크 원문을 추가 출력한다."""
    evidence = result["evidence"]
    _print_section("검색 상태", first=True)
    _print_table(
        ("status", "mode", "count", "error_code", "elapsed_ms"),
        [(result["status"], result["mode"], str(len(evidence)),
          result["error_code"] or "null", str(result["elapsed_ms"]))],
    )
    if not evidence:
        print("\n검색 결과 0건")
        return

    _print_section("검색 결과")
    _print_table(
        ("rank", "evidence_id", "doc_id", "score", "start", "end"),
        [(str(rank), item["evidence_id"], item["doc_id"], f'{item["score"]:.4f}',
          str(item["start"]), str(item["end"]))
         for rank, item in enumerate(evidence, start=1)],
    )

    # 긴 URL 때문에 검색 결과 표가 넓어지지 않도록 문서별 출처를 아래에 표시한다.
    _print_section("출처")
    sources = list(dict.fromkeys((item["doc_id"], item["url"]) for item in evidence))
    _print_table(("doc_id", "url"), sources)

    if show_quote:
        _print_section("청크 본문 (quote)")
        for rank, item in enumerate(evidence, start=1):
            if rank > 1:
                print("\n" + "-" * 72)
            print(f"\n[{rank}위] {item['evidence_id']} | score: {item['score']:.4f}")
            print(f"문서: {item['doc_id']} | {item['title']}")
            print(f"원문 위치: {item['start']} ~ {item['end']} (끝 위치 제외)")
            print(f"출처: {item['url']}")
            print("\n[본문]")
            # DB에서 반환된 quote의 내용을 생략하거나 변경하지 않는다.
            print(item["quote"])
        print("\n" + "=" * 72)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("query")
    parser.add_argument("--top-k", type=int, default=DEFAULT_TOP_K)
    parser.add_argument("--min-score", type=float, default=DEFAULT_MIN_SCORE)
    parser.add_argument("--doc-type", action="append", choices=DOC_PREFIXES, dest="doc_types")
    parser.add_argument("--debug", action="store_true", help="실패 단계와 오류 종류만 stderr에 표시")
    parser.add_argument("--table", action="store_true", help="검색 상태·순위·출처를 표로 간략히 출력")
    parser.add_argument(
        "--show-quote", action="store_true",
        help="표 형식으로 검색 결과와 순위별 청크 원문을 전체 출력",
    )
    args = parser.parse_args()
    if args.debug:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(message)s"))
        logger.addHandler(handler)
        logger.setLevel(logging.DEBUG)
        logger.propagate = False
    result = vector_search(args.query, args.top_k, args.doc_types, args.min_score)
    if args.table or args.show_quote:
        print_search_table(result, show_quote=args.show_quote)
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(result["status"] == "error")


if __name__ == "__main__":
    raise SystemExit(main())
