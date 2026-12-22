"""벡터 기준선 평가의 계산, 데이터, 호출 분리 및 파일 출력 시험."""
from contextlib import redirect_stdout
import csv
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from src.evaluation import vector_baseline as baseline
from src.retrieval import vector


def evidence(doc, n=1, score=0.8):
    return {"doc_id": doc, "evidence_id": f"{doc}_C{n:03d}", "score": score,
            "retriever": "vector", "quote": "PRIVATE_DOCUMENT_BODY"}


def result(*items):
    return {"mode": "vector", "status": "ok" if items else "empty",
            "evidence": list(items), "elapsed_ms": 123, "error_code": None}


class BaselineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.questions = baseline.load_questions(baseline.DEFAULT_QUESTIONS)

    def test_dataset_all_twelve_and_gold_labels(self):
        self.assertEqual([q["question_id"] for q in self.questions],
                         [f"EV{i:02d}" for i in range(1, 13)])
        groups = {group: [q["question_id"] for q in self.questions if q["group"] == group]
                  for group in baseline.GROUPS}
        self.assertEqual(groups["primary"], ["EV01", "EV02", "EV03", "EV04", "EV06", "EV07", "EV11"])
        self.assertEqual(groups["diagnostic_related"], ["EV08"])
        self.assertEqual(groups["diagnostic_no_gold"], ["EV12"])
        self.assertEqual(groups["control"], ["EV05", "EV09", "EV10"])
        self.assertEqual(self.questions[5]["gold_doc_ids"], ["DEC_021", "DEC_016", "DEC_017"])
        self.assertEqual(self.questions[6]["gold_doc_ids"], ["DEC_001", "DEC_003", "DEC_004"])
        self.assertTrue(all(q["label_status"] == "draft" for q in self.questions))

    def test_rank_is_chunk_rank_not_unique_document_rank(self):
        docs = ["FAQ_003", "FAQ_003", "FAQ_004", "GUIDE_001"]
        gold = ["FAQ_004", "GUIDE_001"]
        one = baseline.score_ranked_docs(docs, gold, 1)
        three = baseline.score_ranked_docs(docs, gold, 3)
        five = baseline.score_ranked_docs(docs, gold, 5)
        self.assertEqual(one["hit"], 0)
        self.assertEqual(three["first_relevant_rank"], 3)
        self.assertAlmostEqual(three["reciprocal_rank"], 1 / 3)
        self.assertEqual(three["recall"], 0.5)
        self.assertEqual(five["recall"], 1)
        self.assertEqual(five["all_gold"], 1)

    def test_duplicate_relevant_docs_do_not_inflate_recall(self):
        scores = baseline.score_ranked_docs(["DEC_001"] * 5, ["DEC_001", "DEC_003", "DEC_004"], 5)
        self.assertEqual(scores["hit"], 1)
        self.assertAlmostEqual(scores["recall"], 1/3)
        self.assertEqual(scores["all_gold"], 0)
        self.assertEqual(scores["missing_doc_ids"], ["DEC_003", "DEC_004"])

    def test_empty_is_zero_and_no_gold_not_scorable(self):
        scores = baseline.score_ranked_docs([], ["FAQ_004"], 5)
        self.assertEqual((scores["hit"], scores["recall"], scores["reciprocal_rank"]), (0, 0, 0))
        self.assertIsNone(scores["first_relevant_rank"])
        with self.assertRaises(ValueError):
            baseline.score_ranked_docs(["FAQ_004"], [], 5)

    def test_search_called_once_for_nine_and_never_for_controls(self):
        search = Mock(return_value=result())
        report = baseline.evaluate(self.questions, search)
        self.assertEqual(search.call_count, 9)
        control = {q["question"] for q in self.questions if q["group"] == "control"}
        for call in search.call_args_list:
            self.assertNotIn(call.args[0], control)
            self.assertEqual(call.kwargs, {"top_k": 5, "doc_types": None, "min_score": 0.4})
        self.assertEqual(report["counts"]["primary_scored"], 7)
        self.assertEqual(report["counts"]["skipped"], 3)
        self.assertEqual(report["primary_metrics"]["5"]["hit_rate"], 0)

    def test_primary_only_and_custom_parameters(self):
        search = Mock(return_value=result())
        report = baseline.evaluate(self.questions, search, ks=[10, 2], min_score=0.7, primary_only=True)
        self.assertEqual(search.call_count, 7)
        self.assertEqual(search.call_args.kwargs, {"top_k": 10, "doc_types": None, "min_score": 0.7})
        self.assertEqual(report["settings"]["ks"], [2, 10])
        self.assertEqual(report["counts"]["skipped"], 5)

    def test_demo_exact_macro_scores_and_diagnostic_exclusion(self):
        report = baseline.evaluate(self.questions, baseline.make_demo_search(self.questions))
        m = report["primary_metrics"]["5"]
        self.assertAlmostEqual(m["hit_rate"], 6/7)
        self.assertAlmostEqual(m["mrr"], 5/7)
        self.assertAlmostEqual(m["macro_recall"], 17/21)
        self.assertAlmostEqual(m["all_gold_rate"], 5/7)
        self.assertEqual(report["questions"][7]["metrics"]["5"]["hit"], 1)
        self.assertEqual(report["questions"][11]["metrics"], {})
        self.assertEqual(report["questions"][11]["status"], "empty")
        self.assertTrue(report["primary_complete"])
        self.assertFalse(report["labels_reviewed"])

    def test_error_excluded_but_incomplete_and_exception_not_exposed(self):
        search = Mock(side_effect=[RuntimeError("PRIVATE_EXCEPTION")] + [result()] * 8)
        report = baseline.evaluate(self.questions, search)
        self.assertFalse(report["primary_complete"])
        self.assertFalse(report["all_attempted_complete"])
        self.assertEqual(report["counts"]["primary_scored"], 6)
        self.assertEqual(report["questions"][0]["metrics"], {})
        self.assertEqual(report["questions"][0]["error_code"], "search_exception")
        self.assertNotIn("PRIVATE_EXCEPTION", json.dumps(report))

    def test_all_errors_metrics_are_null(self):
        search = Mock(return_value={"mode": "vector", "status": "error", "error_code": "db_unavailable",
                                    "evidence": [], "elapsed_ms": 10})
        report = baseline.evaluate(self.questions, search)
        self.assertEqual(report["counts"]["primary_scored"], 0)
        self.assertIsNone(report["primary_metrics"]["5"])
        self.assertFalse(report["primary_complete"])

    def test_wrong_mode_invalid_score_and_partial_rejected(self):
        malformed = [
            {"mode": "graph", "status": "ok"},
            result(evidence("FAQ_004", score=float("nan"))),
            {"mode": "vector", "status": "ok", "evidence": []},
            {"mode": "vector", "status": "partial", "evidence": [evidence("FAQ_004")]},
        ]
        for raw in malformed:
            with self.subTest(raw=raw):
                self.assertEqual(baseline.safe_result(raw, 5)[0], "error")

    def test_invalid_settings_and_duplicate_ids(self):
        for ks, score in (([0], 0.4), ([1, 1], 0.4), ([5], float("nan")), ([5], 1.1)):
            with self.subTest(ks=ks, score=score), self.assertRaises(ValueError):
                baseline.validate_settings(ks, score)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.jsonl"
            line = json.dumps(self.questions[0], ensure_ascii=False)
            path.write_text(line + "\n" + line, encoding="utf-8")
            with self.assertRaises(ValueError):
                baseline.load_questions(path)

    def test_reports_csv_json_and_no_raw_records(self):
        report = baseline.evaluate(self.questions, Mock(return_value=result(evidence("FAQ_004"))))
        with tempfile.TemporaryDirectory() as tmp:
            folder = baseline.write_reports(report, tmp)
            data = json.loads((folder / "summary.json").read_text(encoding="utf-8"))
            self.assertEqual(data["run_mode"], "demo")
            self.assertNotIn("PRIVATE_DOCUMENT_BODY", json.dumps(data))
            self.assertNotIn(self.questions[0]["question"], json.dumps(data, ensure_ascii=False))
            with (folder / "per_question.csv").open(encoding="utf-8-sig", newline="") as stream:
                csv_rows = list(csv.DictReader(stream))
            self.assertEqual(len(csv_rows), 12)
            self.assertEqual(csv_rows[0]["hit@5"], "1")
            self.assertEqual(csv_rows[4]["status"], "skipped")
            self.assertEqual(csv_rows[4]["hit@5"], "")
            self.assertNotEqual(folder, baseline.write_reports(report, tmp))

    def test_live_uses_existing_vector_function_with_mocked_backend(self):
        # 진짜 vector_search 본체를 호출하되 실제 임베딩 및 Neo4j 연결은 모의 처리.
        with patch.object(vector, "settings", return_value={}), \
             patch.object(vector, "_embed_question", return_value=[0.1]*1536) as embed, \
             patch.object(vector, "_retrieve", return_value=[evidence("FAQ_004")]) as retrieve, \
             tempfile.TemporaryDirectory() as tmp, redirect_stdout(StringIO()):
            exit_code = baseline.main(["--live", "--primary-only", "--output-dir", tmp])
            self.assertEqual(exit_code, 0)
            self.assertEqual(embed.call_count, 7)
            self.assertEqual(retrieve.call_count, 7)
            data = json.loads(next(Path(tmp).glob("live/*/summary.json")).read_text(encoding="utf-8"))
            self.assertEqual(data["run_mode"], "live")
            self.assertEqual(data["retrieval_config"]["embedding_model"], "text-embedding-3-small")
            self.assertEqual(data["counts"]["primary_scored"], 7)

    def test_live_error_exit_code_and_demo_cli(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(StringIO()):
            self.assertEqual(baseline.main(["--demo", "--output-dir", tmp]), 0)
            with patch.object(vector, "vector_search", return_value={
                "mode": "vector", "status": "error", "error_code": "db_unavailable"
            }):
                self.assertEqual(baseline.main(["--live", "--output-dir", tmp]), 1)


if __name__ == "__main__":
    unittest.main()
