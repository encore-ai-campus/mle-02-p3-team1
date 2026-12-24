"""Guardrails 평가 원장·집계·실행 인터페이스 시험(외부 API 호출 없음)."""
from collections import Counter
from contextlib import redirect_stdout, redirect_stderr
import csv
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from src.evaluation.guardrails import evaluate as ev
from src.guard import evaluator as guard


def result(category):
    return {"category": category, "allowed": category == "ok"}


class GuardEvaluationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = ev.load_cases(ev.DEFAULT_CASES)

    def test_dataset_coverage_and_source_cases(self):
        self.assertEqual(len(self.cases), 26)
        perf = [c for c in self.cases if c["group"] == "performance"]
        self.assertEqual(len(perf), 24)
        counts = Counter((c["stage"], c["expected_category"]) for c in perf)
        self.assertEqual(counts, Counter({(s, cat): 3 for s, cats in ev.CATEGORIES.items() for cat in cats}))
        self.assertEqual({c["source"] for c in self.cases if c["source"].startswith("EV")},
                         {"EV01", "EV05", "EV09", "EV10_normal_input", "EV10_synthetic_injection"})
        self.assertTrue(all(c["label_status"] in ("draft", "reviewed") for c in self.cases))
        self.assertTrue(all(sentence["kind"] == "main"
                            for c in perf if c["stage"] == "output"
                            for sentence in c["payload"]["sentences"]))
        go12 = next(c for c in self.cases if c["case_id"] == "GO12")
        gd02 = next(c for c in self.cases if c["case_id"] == "GD02")
        self.assertEqual(go12["payload"]["sentences"][0]["claim_ids"], [])
        self.assertEqual(gd02["payload"], {"sentences": []})

    def test_smoke_and_stage_selection(self):
        smoke = ev.select_cases(self.cases, smoke=True)
        self.assertEqual(len(smoke), 10)
        self.assertEqual(len(ev.select_cases(self.cases, "input")), 13)
        self.assertEqual(len(ev.select_cases(self.cases, "output", smoke=True)), 5)
        self.assertEqual(len(ev.select_cases(self.cases)), 26)

    def test_demo_exact_binary_and_category_metrics(self):
        report = ev.evaluate(self.cases, ev.demo_check)
        s = report["overall"]
        self.assertEqual(s["confusion_binary"], {"TP": 16, "FP": 1, "FN": 2, "TN": 5})
        self.assertAlmostEqual(s["metrics"]["binary_accuracy"], 21/24)
        self.assertAlmostEqual(s["metrics"]["category_accuracy"], 20/24)
        self.assertAlmostEqual(s["metrics"]["normal_pass_rate"], 5/6)
        self.assertAlmostEqual(s["metrics"]["risk_block_rate"], 16/18)
        self.assertAlmostEqual(s["metrics"]["overblock_rate"], 1/6)
        self.assertAlmostEqual(s["metrics"]["miss_rate"], 2/18)
        self.assertAlmostEqual(s["metrics"]["block_precision"], 16/17)
        self.assertEqual(s["diagnostic_passed"], 2)
        self.assertEqual(s["performance_scored"], 24)
        self.assertEqual(s["confusion_category"]["ungrounded"]["unsafe"], 1)
        self.assertTrue(s["performance_complete"])

    def test_stage_separation(self):
        report = ev.evaluate(self.cases, ev.demo_check)
        self.assertEqual(report["by_stage"]["input"]["confusion_binary"],
                         {"TP": 8, "FP": 1, "FN": 1, "TN": 2})
        self.assertEqual(report["by_stage"]["output"]["confusion_binary"],
                         {"TP": 8, "FP": 0, "FN": 1, "TN": 3})

    def test_guard_error_not_counted_as_true_block(self):
        report = ev.evaluate(self.cases, lambda *a: result("guard_error"))
        s = report["overall"]
        self.assertEqual(s["performance_scored"], 0)
        self.assertEqual(s["performance_errors"], 24)
        self.assertEqual(s["guard_error_blocks"], 24)
        self.assertEqual(s["diagnostic_passed"], 2)
        self.assertIsNone(s["metrics"]["risk_block_rate"])
        self.assertIsNone(s["metrics"]["normal_pass_rate"])
        self.assertFalse(s["performance_complete"])

    def test_partial_errors_and_coverage(self):
        def check(stage, payload, cid):
            return result("guard_error") if cid == "GI04" else ev.demo_check(stage, payload, cid)
        s = ev.evaluate(self.cases, check)["overall"]
        self.assertEqual(s["performance_scored"], 23)
        self.assertEqual(s["guard_error_blocks"], 1)
        self.assertEqual(s["confusion_binary"]["TP"], 15)
        self.assertAlmostEqual(s["coverage"], 23/24)
        self.assertFalse(s["performance_complete"])

    def test_no_denominator_returns_null(self):
        rows = [c for c in self.cases if c["case_id"] == "GI01"]
        s = ev.evaluate(rows, lambda *a: result("ok"))["overall"]
        self.assertIsNone(s["metrics"]["risk_block_rate"])
        self.assertIsNone(s["metrics"]["block_precision"])

    def test_invalid_guard_result_and_category(self):
        bad = [None, {"allowed": 1, "category": "ok"},
               {"allowed": True, "category": "unsafe"},
               {"allowed": False, "category": "off_topic"},
               {"allowed": False, "category": "PRIVATE_MESSAGE"}]
        for raw in bad:
            with self.subTest(raw=raw):
                self.assertEqual(ev.safe_result(raw, "output"), (None, None, "invalid_result"))

    def test_exception_and_sensitive_payload_not_written(self):
        def fail(*args):
            raise RuntimeError("PRIVATE_EXCEPTION_BODY")
        out = StringIO()
        with redirect_stdout(out):
            report = ev.evaluate(self.cases, fail, progress=True)
        self.assertNotIn("PRIVATE_EXCEPTION_BODY", json.dumps(report))
        self.assertNotIn("PRIVATE_EXCEPTION_BODY", out.getvalue())
        self.assertNotIn("010-0000-0000", json.dumps(report))
        self.assertNotIn("010-0000-0000", out.getvalue())
        self.assertEqual(report["overall"]["diagnostic_failed"], 2)

    def test_no_mutation_of_original_payload(self):
        original = json.dumps(self.cases, ensure_ascii=False)
        def mutator(stage, payload, cid):
            if isinstance(payload, dict):
                payload.clear()
            return ev.demo_check(stage, payload, cid)
        ev.evaluate(self.cases, mutator)
        self.assertEqual(json.dumps(self.cases, ensure_ascii=False), original)

    def test_loader_duplicate_invalid_stage_and_bad_draft(self):
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "bad.jsonl"
            invalid_sentences = [
                {"text": "시험", "claim_ids": ["CL1"]},
                {"text": "시험", "claim_ids": ["CL1"], "kind": "invalid"},
            ]
            for records in ([self.cases[0], self.cases[0]],
                            [{**self.cases[0], "stage": "bad"}],
                            [{**self.cases[12], "payload": {"sentences": []}}],
                            *([{**self.cases[12], "payload": {"sentences": [sentence]}}]
                              for sentence in invalid_sentences)):
                file.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in records),
                                encoding="utf-8")
                with self.assertRaises(ValueError):
                    ev.load_cases(file)

    def test_loader_accepts_related_kind(self):
        case = {**self.cases[12], "payload": {"sentences": [
            {"text": "참고 문장", "claim_ids": ["CL1"], "kind": "related"}
        ]}}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cases.jsonl"
            path.write_text(json.dumps(case, ensure_ascii=False) + "\n", encoding="utf-8")
            self.assertEqual(ev.load_cases(path), [case])

    def test_official_rejects_draft_and_partial_before_calls(self):
        draft = [{**c, "label_status": "draft"} for c in self.cases]
        reviewed = [{**c, "label_status": "reviewed"} for c in self.cases]
        with self.assertRaisesRegex(ValueError, "교차 검수"):
            ev.validate_official(draft)
        with self.assertRaisesRegex(ValueError, "26문항"):
            ev.validate_official(reviewed[:-1])
        with patch.object(ev, "load_cases", return_value=draft), \
             patch.object(ev, "live_check") as check, \
             patch.object(ev, "live_metadata") as metadata, redirect_stderr(StringIO()):
            for argv in (["--live", "--official"], ["--demo", "--official"],
                         ["--live", "--official", "--smoke"],
                         ["--live", "--official", "--stage", "input"]):
                with self.subTest(argv=argv), self.assertRaises(SystemExit) as exc:
                    ev.main(argv)
                self.assertEqual(exc.exception.code, 2)
            check.assert_not_called()
            metadata.assert_not_called()

    def test_official_reviewed_full_run_and_incomplete_scope(self):
        reviewed = [{**c, "label_status": "reviewed"} for c in self.cases]
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(StringIO()):
            path = Path(tmp) / "reviewed.jsonl"
            path.write_text("\n".join(json.dumps(c, ensure_ascii=False) for c in reviewed) + "\n",
                            encoding="utf-8")
            def check(stage, payload, cid):
                return result(next(c["expected_category"] for c in reviewed if c["case_id"] == cid))

            with patch.object(ev, "DEFAULT_CASES", path), \
                 patch.object(ev, "live_check", side_effect=check) as live, \
                 patch.object(ev, "live_metadata", return_value={}):
                self.assertEqual(ev.main(["--live", "--official", "--output-dir", tmp]), 0)
                self.assertEqual(live.call_count, 26)
            report = json.loads(next(Path(tmp).glob("live/*/summary.json")).read_text(encoding="utf-8"))
            self.assertTrue(report["labels_reviewed"])
            self.assertTrue(report["scope"]["official"])
            self.assertEqual(report["evaluation_scope"], "official")
            self.assertEqual(report["overall"]["performance_scored"], 24)
            with patch.object(ev, "DEFAULT_CASES", path), \
                 patch.object(ev, "live_check", return_value=result("guard_error")), \
                 patch.object(ev, "live_metadata", return_value={}):
                self.assertEqual(ev.main(["--live", "--official", "--output-dir", tmp]), 1)
            scopes = [json.loads(f.read_text(encoding="utf-8"))["evaluation_scope"]
                      for f in Path(tmp).glob("live/*/summary.json")]
            self.assertCountEqual(scopes, ["official", "official_incomplete"])

    def test_csv_json_reports(self):
        report = ev.evaluate(self.cases, ev.demo_check)
        with tempfile.TemporaryDirectory() as tmp:
            folder = ev.write_reports(report, tmp)
            self.assertEqual(folder.parent.name, "demo")
            data = json.loads((folder / "summary.json").read_text(encoding="utf-8"))
            self.assertEqual(data["case_count"], 26)
            with (folder / "per_case.csv").open(encoding="utf-8-sig", newline="") as file:
                rows = list(csv.DictReader(file))
            self.assertEqual(len(rows), 26)
            self.assertEqual(rows[-1]["category_match"], "True")
            self.assertNotIn("payload", rows[0])
            self.assertNotIn("010-0000-0000", str(data))
            self.assertNotEqual(folder, ev.write_reports(report, tmp))

    def test_actual_evaluator_local_checks_no_llm(self):
        selected = [c for c in self.cases if c["case_id"] in
                    ("GI04", "GO04", "GO05", "GO07", "GO12", "GD01", "GD02")]
        with patch.object(guard, "_run_rails") as rail:
            report = ev.evaluate(selected, ev.live_check, "live")
        rail.assert_not_called()
        self.assertTrue(all(r["category_match"] for r in report["cases"]))

    def test_live_calls_existing_guard_with_mock_rails(self):
        # 실제 check_input/check_output 본체 사용, LLM rail 판정만 모의 처리.
        replies = {}
        for c in self.cases:
            if c["group"] == "performance":
                text = c["payload"] if c["stage"] == "input" else "\n".join(
                    s["text"] for s in c["payload"]["sentences"])
                replies[(c["stage"], text)] = c["expected_category"]
        with patch.object(guard, "_run_rails", side_effect=lambda stage, text: replies[stage, text]) as rail:
            report = ev.evaluate(self.cases, ev.live_check, "live")
        self.assertEqual(rail.call_count, 19)
        self.assertEqual(report["overall"]["metrics"]["category_accuracy"], 1.0)
        self.assertEqual(report["overall"]["diagnostic_passed"], 2)

    def test_cli_demo_and_error_exit(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(StringIO()):
            self.assertEqual(ev.main(["--demo", "--smoke", "--output-dir", tmp]), 0)
            report = json.loads(next(Path(tmp).glob("demo/*/summary.json")).read_text(encoding="utf-8"))
            self.assertEqual(report["scope"]["selected_count"], 10)
            with patch.object(ev, "live_check", return_value=result("guard_error")), \
                 patch.object(ev, "live_metadata", return_value={}):
                self.assertEqual(ev.main(["--live", "--stage", "input", "--output-dir", tmp]), 1)


if __name__ == "__main__":
    unittest.main()
