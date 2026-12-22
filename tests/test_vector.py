"""팀 벡터 검색 인터페이스 단독 시험. API/DB 호출은 모의 처리한다."""

from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import unittest
from unittest.mock import MagicMock, patch

from src.ingest.documents import Document, split_document
from src.retrieval import vector

ROOT = Path(__file__).resolve().parents[1]
QUESTION = "해외에서 개인정보를 조회해도 국외이전인가?"


class VectorSearchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # 실제 팀 원문과 같은 청킹 코드로 C050의 반환 데이터를 만든다.
        raw = json.loads((ROOT / "data/raw/GUIDE_004.json").read_text(encoding="utf-8-sig"))
        cls.raw = raw
        digest = sha256(raw["text"].encode("utf-8")).hexdigest()
        doc = Document(raw["doc_id"], raw["title"], raw["url"], raw.get("date"), raw["source"], digest, raw["text"])
        chunk = next(c for c in split_document(doc) if c.chunk_id == "GUIDE_004_C050")
        cls.row = {
            "evidence_id": chunk.chunk_id, "doc_id": doc.doc_id,
            "title": doc.title, "url": doc.url, "start": chunk.start, "end": chunk.end,
            "source_hash": digest, "quote": chunk.text, "score": 0.61,
        }

    def mock_transaction(self):
        tx = MagicMock()
        record = MagicMock()
        record.data.return_value = self.row.copy()
        record.__getitem__.side_effect = self.row.__getitem__
        tx.run.return_value = [record]
        return tx

    def test_normal_result_contains_original_source(self):
        tx = self.mock_transaction()
        with patch.object(vector, "settings", return_value={}), \
             patch.object(vector, "_embed_question", return_value=[0.1] * 1536) as embed, \
             patch.object(vector, "_retrieve", side_effect=lambda config, *args: vector._search_chunks(tx, *args)):
            result = vector.vector_search(QUESTION, top_k=1)
        embed.assert_called_once_with({}, QUESTION)
        self.assertEqual(set(result), {"status", "mode", "template", "rows", "evidence", "paths", "missing", "fallback", "error_code", "truncated", "elapsed_ms"})
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["mode"], "vector")
        self.assertEqual(result["rows"], [])
        self.assertEqual(result["paths"], [])
        evidence, = result["evidence"]
        self.assertEqual(evidence, {**self.row, "span_id": None, "chunk_ids": ["GUIDE_004_C050"], "page": None, "role": None, "retriever": "vector", "path_ids": []})
        self.assertEqual(evidence["quote"], self.raw["text"][evidence["start"]:evidence["end"]])
        self.assertIn("국외에서 조회하는 경우", evidence["quote"])
        self.assertEqual(evidence["url"], self.raw["url"])
        _, kwargs = tx.run.call_args
        self.assertEqual(kwargs["index_name"], "chunk_embedding")
        self.assertEqual(kwargs["top_k"], 1)
        self.assertEqual(kwargs["min_score"], 0.40)

    def test_type_filter_searches_all_candidates(self):
        tx = self.mock_transaction()
        rows = tx.run.return_value
        count = MagicMock()
        count.single.return_value = {"total": 743}
        tx.run.side_effect = [count, rows]
        with patch.object(vector, "settings", return_value={}), \
             patch.object(vector, "_embed_question", return_value=[0.1] * 1536), \
             patch.object(vector, "_retrieve", side_effect=lambda config, *args: vector._search_chunks(tx, *args)):
            result = vector.vector_search(QUESTION, doc_types=["가이드라인", "FAQ"])
        self.assertEqual(result["status"], "ok")
        self.assertEqual(tx.run.call_args.kwargs["candidate_count"], 743)
        self.assertEqual(tx.run.call_args.kwargs["prefixes"], ["GUIDE_", "FAQ_"])
        self.assertEqual(tx.run.call_args.kwargs["top_k"], 5)

    def test_empty_and_threshold(self):
        tx = MagicMock()
        tx.run.return_value = []
        with patch.object(vector, "settings", return_value={}), \
             patch.object(vector, "_embed_question", return_value=[0.1] * 1536), \
             patch.object(vector, "_retrieve", side_effect=lambda config, *args: vector._search_chunks(tx, *args)):
            result = vector.vector_search(QUESTION, min_score=0.95)
        self.assertEqual(result["status"], "empty")
        self.assertEqual(result["evidence"], [])
        self.assertIsNone(result["error_code"])
        self.assertEqual(tx.run.call_args.kwargs["min_score"], 0.95)

    def test_invalid_inputs_do_not_call_external_services(self):
        with patch.object(vector, "_embed_question") as embed:
            for kwargs in ({"query": " "}, {"top_k": 0}, {"top_k": True}, {"min_score": 1.1}, {"min_score": float("nan")}, {"doc_types": ["LAW"]}, {"doc_types": "FAQ"}):
                with self.subTest(kwargs=kwargs):
                    result = vector.vector_search(**({"query": QUESTION} | kwargs))
                    self.assertEqual((result["status"], result["error_code"]), ("error", "bad_params"))
            self.assertEqual(vector.vector_search(QUESTION, doc_types=[])["status"], "empty")
            embed.assert_not_called()

    def test_failure_returns_safe_error_code(self):
        with patch.object(vector, "settings", return_value={}), \
             patch.object(vector, "_embed_question", return_value=[0.1] * 1536):
            for code in ("db_unavailable", "query_error"):
                with patch.object(vector, "_retrieve", side_effect=vector.SearchFailure(code)):
                    result = vector.vector_search(QUESTION)
                self.assertEqual((result["status"], result["error_code"], result["evidence"]), ("error", code, []))

    def test_debug_reports_failed_stage_without_sdk_message(self):
        def fail(*args):
            try:
                raise OSError("private error body")
            except OSError as error:
                raise vector.SearchFailure("query_error") from error

        with patch.object(vector, "settings", return_value={}), \
             patch.object(vector, "_embed_question", side_effect=fail), \
             self.assertLogs(vector.logger, level="DEBUG") as logs:
            result = vector.vector_search(QUESTION)
        self.assertEqual(result["error_code"], "query_error")
        output = "\n".join(logs.output)
        self.assertIn("[embedding] FAIL: OSError", output)
        self.assertNotIn("private error body", output)

    def test_table_cli_prints_summary_and_sources(self):
        evidence = {**self.row, "span_id": None, "chunk_ids": [self.row["evidence_id"]],
                    "page": None, "role": None, "retriever": "vector", "path_ids": []}
        result = {"status": "ok", "mode": "vector", "template": None, "rows": [],
                  "evidence": [evidence, evidence], "paths": [], "missing": [], "fallback": None,
                  "error_code": None, "truncated": False, "elapsed_ms": 200}
        output = StringIO()
        with patch.object(vector, "vector_search", return_value=result), \
             patch("sys.argv", ["vector.py", QUESTION, "--table"]), redirect_stdout(output):
            self.assertEqual(vector.main(), 0)
        table = output.getvalue()
        for expected in ("status", "ok", "count", "rank", "GUIDE_004_C050", "0.6100", "34300", "35100"):
            self.assertIn(expected, table)
        self.assertEqual(table.count(self.row["url"]), 1)
        self.assertNotIn(self.row["quote"], table)
        self.assertNotIn(self.row["source_hash"], table)

        output = StringIO()
        with patch.object(vector, "vector_search", return_value=result), \
             patch("sys.argv", ["vector.py", QUESTION]), redirect_stdout(output):
            self.assertEqual(vector.main(), 0)
        self.assertEqual(json.loads(output.getvalue()), result)

    def test_show_quote_cli_preserves_full_text_and_rank(self):
        second = {**self.row, "evidence_id": "FAQ_TEST_C001",
                  "doc_id": "FAQ_TEST", "title": "시험 문서",
                  "quote": "첫째 줄\n둘째 줄\n\n마지막 줄", "score": 0.5}
        result = {"status": "ok", "mode": "vector", "evidence": [self.row, second],
                  "error_code": None, "elapsed_ms": 20}
        for flags in (["--table", "--show-quote"], ["--show-quote"]):
            with self.subTest(flags=flags):
                output = StringIO()
                with patch.object(vector, "vector_search", return_value=result) as search, \
                     patch("sys.argv", ["vector.py", QUESTION, *flags]), redirect_stdout(output):
                    self.assertEqual(vector.main(), 0)
                search.assert_called_once()
                table = output.getvalue()
                self.assertIn("=" * 72, table)
                self.assertIn("-" * 72, table)
                self.assertIn("[청크 본문 (quote)]", table)
                self.assertIn("[1위] GUIDE_004_C050 | score: 0.6100", table)
                self.assertIn("[2위] FAQ_TEST_C001 | score: 0.5000", table)
                self.assertIn(self.row["title"], table)
                self.assertIn(self.row["url"], table)
                self.assertIn("[본문]\n" + self.row["quote"] + "\n", table)
                self.assertIn("[본문]\n" + second["quote"] + "\n", table)
                self.assertLess(table.index(self.row["quote"]), table.index(second["quote"]))

    def test_table_cli_handles_empty_and_error(self):
        for status, code, exit_code in (("empty", None, 0), ("error", "query_error", 1)):
            with self.subTest(status=status):
                result = {"status": status, "mode": "vector", "evidence": [],
                          "error_code": code, "elapsed_ms": 10}
                for flags in (["--table"], ["--table", "--show-quote"], ["--show-quote"]):
                    with self.subTest(flags=flags):
                        output = StringIO()
                        with patch.object(vector, "vector_search", return_value=result), \
                             patch("sys.argv", ["vector.py", QUESTION, *flags]), redirect_stdout(output):
                            self.assertEqual(vector.main(), exit_code)
                        self.assertIn(status, output.getvalue())
                        self.assertIn("검색 결과 0건", output.getvalue())
                        self.assertIn(code or "null", output.getvalue())
                        self.assertNotIn("[청크 본문 (quote)]", output.getvalue())

    def test_wrong_vector_index_stops_before_embedding(self):
        with patch.object(vector, "settings", return_value={"NEO4J_VECTOR_INDEX": "other"}), \
             patch.object(vector, "_embed_question") as embed:
            result = vector.vector_search(QUESTION)
        self.assertEqual((result["status"], result["error_code"]), ("error", "query_error"))
        embed.assert_not_called()


if __name__ == "__main__":
    unittest.main()
