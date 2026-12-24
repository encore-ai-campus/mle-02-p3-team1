"""벡터 기준선 평가의 계산, 데이터, 호출 분리 및 파일 출력 시험."""
from contextlib import redirect_stdout, redirect_stderr
import csv
import hashlib
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from src.evaluation import vector_baseline as baseline
from src.retrieval import vector


def evidence(doc, n=1, score=0.8):
    chunk = f"{doc}_C{n:03d}"
    return {"doc_id": doc, "evidence_id": chunk, "score": score,
            "retriever": "vector", "quote": "PRIVATE_DOCUMENT_BODY",
            "span_id": None, "chunk_ids": [chunk], "title": "test title",
            "url": "https://example.invalid/", "start": 0, "end": 21,
            "source_hash": "a" * 64, "page": None, "role": None, "path_ids": []}


def result(*items, **updates):
    return {"mode": "vector", "status": "ok" if items else "empty",
            "evidence": list(items), "elapsed_ms": 123, "error_code": None,
            "template": None, "rows": [], "paths": [], "missing": [],
            "fallback": None, "truncated": False, **updates}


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
        search = Mock(return_value=result(status="error", error_code="db_unavailable", elapsed_ms=10))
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
            with patch.object(baseline, "DEFAULT_SOURCES", Path(tmp) / "absent.jsonl"):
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
            with patch.object(vector, "vector_search", return_value=result(status="error", error_code="db_unavailable")):
                self.assertEqual(baseline.main(["--live", "--output-dir", tmp]), 1)

    def test_latest_search_result_contract(self):
        valid = result(evidence("FAQ_004"))
        self.assertEqual(baseline.safe_result(valid, 5, 0.4)[0], "ok")
        for field in ("template", "rows", "paths", "missing", "truncated", "elapsed_ms", "error_code"):
            broken = dict(valid)
            broken.pop(field)
            with self.subTest(field=field):
                self.assertEqual(baseline.safe_result(broken, 5)[1], "invalid_result")
        for broken in (result(evidence("FAQ_004"), template="C1"),
                       result(evidence("FAQ_004"), fallback="graph→vector"),
                       result(evidence("FAQ_004"), error_code="query_error"),
                       result(evidence("FAQ_004"), rows=[{}])):
            self.assertEqual(baseline.safe_result(broken, 5)[1], "invalid_result")

    def test_incomplete_result_excluded(self):
        for broken, reason in ((result(evidence("FAQ_004"), truncated=True), "truncated_result"),
                               (result(evidence("FAQ_004"), missing=["S1"]), "partial_result"),
                               (result(evidence("FAQ_004"), status="partial"), "partial_result")):
            self.assertEqual(baseline.safe_result(broken, 5)[1], reason)
            report = baseline.evaluate(self.questions, Mock(return_value=broken))
            self.assertFalse(report["all_attempted_complete"])
            self.assertEqual(report["counts"]["primary_scored"], 0)

    def test_evidence_metadata_threshold_order_and_uniqueness(self):
        item = evidence("FAQ_004")
        for broken in ({**item, "span_id": "S1"}, {**item, "chunk_ids": []},
                       {**item, "path_ids": ["P1"]}, {**item, "score": 0.39},
                       {**item, "source_hash": "bad"}, {**item, "end": 0}):
            self.assertEqual(baseline.safe_result(result(broken), 5, 0.4)[1], "invalid_result")
        self.assertEqual(baseline.safe_result(result(item, item), 5)[1], "invalid_result")
        self.assertEqual(baseline.safe_result(result(evidence("FAQ_004", score=0.5),
                                                  evidence("FAQ_003", score=0.9)), 5)[1], "invalid_result")

    def test_source_ledger_detects_wrong_version_and_keeps_excluded_out(self):
        source = [{"doc_id": "FAQ_004", "source_hash": "a"*64, "use": "search"},
                  {"doc_id": "FAQ_014", "source_hash": "b"*64, "use": "keep_only"}]
        hashes = baseline.load_source_hashes(self.jsonl_bytes(source))
        self.assertEqual(hashes, {"FAQ_004": "a"*64})
        self.assertEqual(baseline.safe_result(result(evidence("FAQ_004")), 5, source_hashes=hashes)[0], "ok")
        for doc in ("FAQ_014", "FAQ_003"):
            self.assertEqual(baseline.safe_result(result(evidence(doc)), 5, source_hashes=hashes)[1], "source_mismatch")
        self.assertEqual(baseline.safe_result(result(evidence("FAQ_004")), 5,
                                             source_hashes={"FAQ_004": "b"*64})[1], "source_mismatch")
        with self.assertRaises(ValueError):
            baseline.load_source_hashes(self.jsonl_bytes(source + source))

    def test_route_breakdown_uses_same_primary_cohort(self):
        report = baseline.evaluate(self.questions, Mock(return_value=result()))
        self.assertEqual(report["comparison"]["primary_question_ids"],
                         ["EV01", "EV02", "EV03", "EV04", "EV06", "EV07", "EV11"])
        self.assertEqual(report["comparison"]["rank_unit"], "vector_chunk")
        self.assertEqual(report["comparison"]["scored_question_ids"], report["comparison"]["primary_question_ids"])
        self.assertEqual({k: v["planned"] for k, v in report["primary_by_expected_route"].items()},
                         {"vector": 4, "graph": 2, "hybrid": 1})

    @staticmethod
    def jsonl_bytes(rows):
        return ("".join(json.dumps(q, ensure_ascii=False) + "\n" for q in rows)).encode("utf-8")

    def synthetic_final(self):
        # 24개 수용 검사 전용 데이터. 실제 평가 문항을 만들거나 검수 완료로 바꾸지 않음.
        return [{**q, "question_id": f"T{i:02d}", "question": f"합성테스트 {i}", "label_status": "fixed"}
                for i, q in enumerate(self.questions * 2, 1)]

    def test_official_24_uses_fixed_conditions_and_full_coverage(self):
        final = self.synthetic_final()
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(StringIO()):
            root = Path(tmp)
            qfile = root / "questions_eval.jsonl"
            sfile = root / "sources.jsonl"
            qbytes = self.jsonl_bytes(final)
            qfile.write_bytes(qbytes)
            docs = sorted({doc for q in final for doc in q["gold_doc_ids"]})
            sbytes = self.jsonl_bytes([{"doc_id": doc, "source_hash": "a"*64, "use": "search"}
                                       for doc in docs])
            sfile.write_bytes(sbytes)
            with patch.object(baseline, "FINAL_QUESTIONS", qfile), \
                 patch.object(baseline, "DEFAULT_SOURCES", sfile), \
                 patch.object(baseline, "FINAL_OUTPUT", root / "results"), \
                 patch.object(vector, "vector_search", return_value=result(evidence("FAQ_004"))) as search:
                self.assertEqual(baseline.main(["--live", "--official"]), 0)
                self.assertEqual(search.call_count, 18) # 6 control 문항은 호출하지 않음
                self.assertEqual(search.call_args.kwargs, {"top_k": 5, "doc_types": None, "min_score": .4})
            report = json.loads(next((root/"results").glob("live/*/summary.json")).read_text(encoding="utf-8"))
            self.assertEqual(report["counts"]["total_questions"], 24)
            self.assertEqual(report["counts"]["primary_scored"], 14)
            self.assertEqual(report["evaluation_scope"], "official")
            self.assertEqual(report["comparison"]["dataset_sha256"], hashlib.sha256(qbytes).hexdigest())
            self.assertEqual(report["comparison"]["sources_sha256"], hashlib.sha256(sbytes).hexdigest())
            self.assertEqual(report["source_ledger"]["search_doc_count"], len(docs))
            self.assertTrue(report["labels_reviewed"])

    def test_official_rejects_unready_inputs_before_search(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stderr(StringIO()), \
             patch.object(vector, "vector_search") as search:
            qfile = Path(tmp) / "questions_eval.jsonl"
            args = ["--live", "--official", "--questions", str(qfile), "--output-dir", tmp]
            with self.assertRaises(SystemExit) as e:
                baseline.main(args)
            self.assertEqual(e.exception.code, 2)
            qfile.write_bytes(self.jsonl_bytes(self.questions))
            with self.assertRaises(SystemExit):
                baseline.main(args)
            final = self.synthetic_final()
            final[0]["label_status"] = "draft"
            qfile.write_bytes(self.jsonl_bytes(final))
            with self.assertRaises(SystemExit):
                baseline.main(args)
            # 기존 reviewed 표시는 예비 평가에서 읽을 수 있지만
            # 공식 평가는 팀의 최종 고정 표시 fixed만 허용한다.
            final[0]["label_status"] = "reviewed"
            qfile.write_bytes(self.jsonl_bytes(final))
            with self.assertRaises(SystemExit):
                baseline.main(args)
            final[0]["label_status"] = "fixed"
            qfile.write_bytes(self.jsonl_bytes(final))
            for flags in (["--primary-only"], ["--k", "1", "3"], ["--min-score", "0.9"],
                          ["--sources", str(Path(tmp) / "missing.jsonl")]):
                with self.subTest(flags=flags), self.assertRaises(SystemExit):
                    baseline.main(args + flags)
            with self.assertRaises(SystemExit):
                baseline.main(["--demo", "--official"])
            search.assert_not_called()

    def test_official_rejects_gold_not_in_source_ledger(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stderr(StringIO()), \
             patch.object(vector, "vector_search") as search:
            qfile = Path(tmp) / "questions_eval.jsonl"
            sfile = Path(tmp) / "sources.jsonl"
            qfile.write_bytes(self.jsonl_bytes(self.synthetic_final()))
            sfile.write_bytes(self.jsonl_bytes([{"doc_id": "FAQ_004", "source_hash": "a"*64, "use": "search"}]))
            with self.assertRaises(SystemExit):
                baseline.main(["--live", "--official", "--questions", str(qfile), "--sources", str(sfile)])
            search.assert_not_called()

    def test_preview_live_validates_available_source_ledger(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(StringIO()):
            root = Path(tmp)
            qfile = root / "one.jsonl"
            qfile.write_bytes(self.jsonl_bytes(self.questions[:1]))
            sfile = root / "sources.jsonl"
            sfile.write_bytes(self.jsonl_bytes([{"doc_id": "FAQ_004", "source_hash": "a"*64, "use": "search"}]))
            args = ["--live", "--questions", str(qfile), "--sources", str(sfile),
                    "--output-dir", tmp]
            with patch.object(vector, "vector_search", return_value=result(evidence("FAQ_004"))):
                self.assertEqual(baseline.main(args), 0)
            with patch.object(vector, "vector_search",
                              return_value=result({**evidence("FAQ_004"), "source_hash": "b"*64})):
                self.assertEqual(baseline.main(args), 1)
            reports = [json.loads(p.read_text(encoding="utf-8")) for p in root.glob("live/*/summary.json")]
            self.assertEqual({r["evaluation_scope"] for r in reports}, {"preview"})
            self.assertEqual({r["comparison"]["complete"] for r in reports}, {True, False})
            failed = next(r for r in reports if not r["all_attempted_complete"])
            self.assertEqual(failed["questions"][0]["error_code"], "source_mismatch")
            self.assertFalse(failed["questions"][0]["retrieved"])


    def test_actual_fixed_24_ledger_official_run_with_mocked_search(self):
        # 팀이 교차 검수하여 고정한 실제 두 원장을 그대로 사용한다.
        # 외부 검색은 모의 처리하며 정답이나 점수를 실측한 시험은 아니다.
        qbytes = baseline.FINAL_QUESTIONS.read_bytes()
        sbytes = baseline.DEFAULT_SOURCES.read_bytes()
        questions = baseline.load_questions(baseline.FINAL_QUESTIONS, content=qbytes)
        sources = baseline.load_source_hashes(sbytes)
        self.assertEqual([q["question_id"] for q in questions], [f"EV{i:02d}" for i in range(1, 25)])
        self.assertEqual({q["label_status"] for q in questions}, {"fixed"})
        groups = {g: [q["question_id"] for q in questions if q["group"] == g]
                  for g in baseline.GROUPS}
        self.assertEqual({g: len(ids) for g, ids in groups.items()},
                         {"primary": 16, "control": 5, "diagnostic_related": 2, "diagnostic_no_gold": 1})
        self.assertEqual(groups["control"], ["EV05", "EV09", "EV10", "EV21", "EV24"])
        control = next(q for q in questions if q["question_id"] == "EV21")
        self.assertEqual(control["gold_doc_ids"], ["DEC_005", "DEC_004"])
        self.assertTrue(all(doc in sources for q in questions for doc in q["gold_doc_ids"]))
        mock_ev = {**evidence("FAQ_004"), "source_hash": sources["FAQ_004"]}
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(StringIO()), \
                patch.object(vector, "vector_search", return_value=result(mock_ev)) as search:
            self.assertEqual(baseline.main(["--live", "--official", "--output-dir", tmp]), 0)
            # 공식 원장 내 primary와 diagnostic에 한 번씩만 검색. EV21 포함 control은 호출 금지.
            self.assertEqual(search.call_count, 19)
            self.assertEqual([call.args[0] for call in search.call_args_list],
                             [q["question"] for q in questions if q["group"] != "control"])
            for call in search.call_args_list:
                self.assertEqual(call.kwargs, {"top_k": 5, "doc_types": None, "min_score": .4})
            folder = next(Path(tmp).glob("live/*"))
            r = json.loads((folder / "summary.json").read_text(encoding="utf-8"))
            self.assertEqual(r["counts"]["total_questions"], 24)
            self.assertEqual(r["counts"]["primary_scored"], 16)
            self.assertEqual(r["counts"]["diagnostic_attempted"], 3)
            self.assertEqual(r["counts"]["skipped"], 5)
            self.assertEqual(r["counts"]["search_errors"], 0)
            self.assertEqual(r["comparison"]["primary_question_ids"], groups["primary"])
            self.assertEqual(r["comparison"]["dataset_sha256"], hashlib.sha256(qbytes).hexdigest())
            self.assertEqual(r["comparison"]["sources_sha256"], hashlib.sha256(sbytes).hexdigest())
            self.assertTrue(r["labels_reviewed"])
            self.assertTrue(r["comparison"]["complete"])
            ev21 = next(q for q in r["questions"] if q["question_id"] == "EV21")
            self.assertEqual(ev21["gold_doc_ids"], control["gold_doc_ids"])
            self.assertEqual(ev21["status"], "skipped")
            self.assertEqual(ev21["skip_reason"], "separate_control_evaluation")
            self.assertEqual(ev21["retrieved"], [])
            self.assertEqual(ev21["metrics"], {})
            with (folder / "per_question.csv").open(encoding="utf-8-sig", newline="") as f:
                csv_rows = list(csv.DictReader(f))
            self.assertEqual(len(csv_rows), 24)
            csv21 = next(q for q in csv_rows if q["question_id"] == "EV21")
            self.assertEqual(csv21["status"], "skipped")
            self.assertEqual(csv21["hit@5"], "")
        self.assertEqual(baseline.FINAL_QUESTIONS.read_bytes(), qbytes)
        self.assertEqual(baseline.DEFAULT_SOURCES.read_bytes(), sbytes)

    def test_group_gold_rules_allow_control_with_or_without_documents(self):
        primary = {**self.questions[0], "label_status": "fixed"}
        row = {**self.questions[0], "question_id": "EXTRA", "label_status": "fixed"}
        for group, gold, valid in [
            ("control", [], True),
            ("control", ["DEC_001"], True),
            ("control", ["invalid"], False),
            ("control", ["DEC_001", "DEC_001"], False),
            ("primary", [], False),
            ("diagnostic_related", [], False),
            ("diagnostic_no_gold", ["DEC_001"], False),
            ("diagnostic_no_gold", [], True),
        ]:
            with self.subTest(group=group, gold=gold):
                content = self.jsonl_bytes([primary, {**row, "group": group, "gold_doc_ids": gold}])
                if valid:
                    self.assertEqual(baseline.load_questions("unused", content=content)[1]["gold_doc_ids"], gold)
                else:
                    with self.assertRaises(ValueError):
                        baseline.load_questions("unused", content=content)

    def test_reviewed_legacy_label_is_retained_in_preview(self):
        # 검수 표기 변환 및 원장 재작성 없이 보고서 하위 호환성을 유지.
        questions = [{**self.questions[0], "label_status": "reviewed"}]
        rows = baseline.load_questions("unused", content=self.jsonl_bytes(questions))
        report = baseline.evaluate(rows, Mock(return_value=result()))
        self.assertEqual(rows[0]["label_status"], "reviewed")
        self.assertTrue(report["labels_reviewed"])


if __name__ == "__main__":
    unittest.main()
