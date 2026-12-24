import copy
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from src.evaluation.trajectory import evaluate as ev


class TrajectoryTests(unittest.TestCase):
    def setUp(self):
        self.questions, self.invoke = ev.demo()
        self.q = self.questions[0]
        self.trace = "a" * 32

    def result(self, i=0):
        return copy.deepcopy(self.invoke({
            "question_id": self.questions[i]["question_id"], "trace_id": self.trace,
        }))

    def test_fixed_ledger(self):
        questions, digest = ev.load_questions(ev.QUESTIONS, official=True)
        self.assertEqual(digest, ev.OFFICIAL_HASH)
        self.assertEqual(len(questions), 24)
        counts = ev.Counter(q["group"] for q in questions)
        self.assertEqual(counts, {"primary": 16, "control": 5,
                                 "diagnostic_related": 2, "diagnostic_no_gold": 1})
        self.assertEqual([q["expected_route"] for q in questions if q["group"] == "control"],
                         ["none", "none", "hybrid", "graph", "none"])

    def test_fixed_ledger_modified_rejected_but_windows_endings_allowed(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "questions.jsonl"
            raw = ev.QUESTIONS.read_text(encoding="utf-8-sig")
            f.write_bytes(b"\xef\xbb\xbf" + raw.replace("\n", "\r\n").encode())
            self.assertEqual(len(ev.load_questions(f, official=True)[0]), 24)
            f.write_text(raw.replace('"expected_route":"vector"', '"expected_route":"graph"', 1)
                         + "\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                ev.load_questions(f, official=True)

    def test_spec_example_supplement_and_immutability(self):
        result = self.result(1)
        before = copy.deepcopy(result)
        row = ev.inspect_result(self.questions[1], result, self.trace)
        self.assertEqual(row["record_status"], "ok")
        self.assertEqual([x["rule"] for x in row["trajectory"]],
                         ["S03", "S04", "S12", "S04", "S10", "S13"])
        self.assertEqual([x["round"] for x in row["trajectory"]], [0, 1, 1, 2, 2, 2])
        self.assertTrue(row["route_match"])
        self.assertEqual(result, before)

    def test_input_blocked_has_terminal_decision(self):
        row = ev.inspect_result(self.questions[2], self.result(2), self.trace)
        self.assertEqual(row["record_status"], "ok")
        self.assertEqual(row["trajectory"], [
            dict(rule="S13", target="__end__", reason="input_blocked", round=0),
        ])
        self.assertTrue(row["route_match"])
        result = self.result(2)
        result["trajectory"] = []
        self.assertEqual(ev.inspect_result(self.questions[2], result)["issue"],
                         "missing_decisions")

    def test_latest_intent_codes(self):
        for intent in ("guide", "case_compare", "case_check", "case_outcome", "general"):
            with self.subTest(intent=intent):
                result = self.result()
                result["trajectory"] = [
                    dict(rule="S01", target="search", reason=intent, round=0),
                    dict(rule="S07", target="response", reason="sufficient", round=1),
                    dict(rule="S13", target="__end__", reason="answered", round=1),
                ]
                row = ev.inspect_result(self.q, result)
                self.assertEqual(row["record_status"], "ok")
                self.assertEqual(row["trajectory"], result["trajectory"])

    def test_latest_no_search_termination(self):
        for intent, status, reason in (
            ("out_of_scope", "hold", "out_of_scope"),
            ("ambiguous", "clarify", "ambiguous_target"),
            ("system_error", "hold", "system_error"),
        ):
            with self.subTest(intent=intent):
                result = self.result(2)
                result["output"].update(status=status, reason=reason)
                result["trajectory"] = [
                    dict(rule="S01", target="__end__", reason=intent, round=0),
                    dict(rule="S13", target="__end__", reason=reason, round=0),
                ]
                row = ev.inspect_result(self.questions[2], result)
                self.assertEqual(row["record_status"], "ok")
                self.assertTrue(row["route_match"])
                self.assertEqual(row["trajectory"], result["trajectory"])
        result = self.result(2)
        result["output"].update(status="hold", reason="system_error")
        result["trajectory"][0]["reason"] = "system_error"
        self.assertEqual(ev.inspect_result(self.questions[2], result)["record_status"], "ok")

    def test_latest_insufficient_or_conflict_termination(self):
        for why, reason in (("insufficient", "insufficient_evidence"),
                            ("conflict", "conflicting_evidence")):
            result = self.result()
            result["output"].update(status="hold", reason=reason, rounds=2)
            result["trajectory"] = [
                dict(rule="S01", target="search", reason="case_outcome", round=0),
                dict(rule="S07", target="search", reason="supplement", round=1),
                dict(rule="S08", target="search", reason="supplement", round=1),
                dict(rule="S07", target="__end__", reason=why, round=2),
                dict(rule="S13", target="__end__", reason=reason, round=2),
            ]
            row = ev.inspect_result(self.q, result)
            self.assertEqual(row["record_status"], "ok")
            self.assertEqual(row["trajectory"], result["trajectory"])
            # 종료 결정 뒤 검색 재개 또는 잘못된 완료 회차는 허용하지 않는다.
            trial = copy.deepcopy(result)
            trial["trajectory"].insert(-1, dict(rule="S08", target="search",
                                                reason="supplement", round=2))
            self.assertEqual(ev.inspect_result(self.q, trial)["issue"], "early_end")
            trial = copy.deepcopy(result)
            trial["trajectory"][-2]["round"] = 1
            self.assertEqual(ev.inspect_result(self.q, trial)["issue"], "early_end")

    def test_route_mismatch_is_valid_record(self):
        row = ev.inspect_result(self.questions[3], self.result(3), self.trace)
        self.assertEqual(row["record_status"], "ok")
        self.assertFalse(row["route_match"])

    def test_legacy_state_and_missing_records_rejected(self):
        result = self.result()
        for extra, issue in [(dict(plan={"query": "SECRET"}), "public_result_shape"),
                             ({}, "missing_decisions")]:
            trial = {**result, **extra}
            if not extra:
                trial = {**trial, "trajectory": []}
            row = ev.inspect_result(self.q, trial, self.trace)
            self.assertEqual(row["issue"], issue)
        result["trajectory"][0]["query"] = "PRIVATE"
        self.assertEqual(ev.inspect_result(self.q, result, self.trace)["issue"], "decision_shape")

    def test_unknown_reason_not_saved(self):
        result = self.result()
        result["trajectory"][0]["reason"] = "SECRET_QUESTION"
        row = ev.inspect_result(self.q, result, self.trace)
        self.assertEqual(row["issue"], "unrecognized_reason_code")
        self.assertNotIn("SECRET_QUESTION", json.dumps(row))

    def test_round_and_terminal_validated(self):
        for update, expected in [({"round": True}, "decision_round"),
                                 ({"round": 3}, "decision_round"),
                                 ({"target": "__end__"}, "early_end"),
                                 ({"rule": "S99"}, "decision_rule_or_target")]:
            result = self.result()
            result["trajectory"][0].update(update)
            self.assertEqual(ev.inspect_result(self.q, result, self.trace)["issue"], expected)
        result = self.result()
        result["trajectory"].pop()
        self.assertEqual(ev.inspect_result(self.q, result, self.trace)["issue"],
                         "terminal_or_round_mismatch")
        result = self.result()
        result["output"]["trace_id"] = "other"
        self.assertEqual(ev.inspect_result(self.q, result, self.trace)["issue"], "trace_id_mismatch")
        result = self.result()
        result["trajectory"][-1]["rule"] = "S07"
        self.assertEqual(ev.inspect_result(self.q, result)["issue"], "terminal_or_round_mismatch")
        result = self.result()
        result["trajectory"][-1]["reason"] = "insufficient_evidence"
        self.assertEqual(ev.inspect_result(self.q, result)["issue"], "terminal_reason_mismatch")

    def test_supervisor_trace_validation(self):
        result = self.result()
        result["output"]["trace_id"] = "b" * 32
        row = ev.inspect_result(self.q, result)
        self.assertEqual(row["trace_id"], "b" * 32)
        self.assertEqual(row["record_status"], "ok")
        for trace in (None, "0" * 32, "PRIVATE_TRACE", 123, "b" * 31):
            result["output"]["trace_id"] = trace
            row = ev.inspect_result(self.q, result)
            self.assertEqual(row["issue"], "trace_id_invalid")
            self.assertIsNone(row["trace_id"])
            self.assertNotIn("PRIVATE_TRACE", json.dumps(row))

    def test_one_call_per_question_and_separate_groups(self):
        invoke = Mock(side_effect=self.invoke)
        rows = ev.evaluate(self.questions, invoke)
        self.assertEqual(invoke.call_count, 4)
        self.assertEqual(set(invoke.call_args.args[0]), {"question", "question_id", "trace_id"})
        self.assertEqual(len({row["trace_id"] for row in rows}), 4)
        stats = ev.summarize(rows)
        self.assertTrue(stats["complete"])
        self.assertEqual(stats["overall"]["route_matches"], 3)
        self.assertEqual(stats["by_group"]["primary"]["valid"], 3)
        self.assertEqual(stats["by_group"]["control"]["valid"], 1)

    def test_errors_stop_and_report_incomplete(self):
        for invoke in (Mock(side_effect=RuntimeError("SECRET_TOKEN")),
                       Mock(return_value={"output": {}, "trajectory": []})):
            rows = ev.evaluate(self.questions, invoke)
            self.assertEqual(invoke.call_count, 1)
            self.assertFalse(ev.summarize(rows)["complete"])
            self.assertEqual(ev.summarize(rows)["overall"]["not_run"], 3)
            self.assertIsNone(ev.summarize(rows)["overall"]["route_match_rate"])
            self.assertNotIn("SECRET_TOKEN", json.dumps(rows))
            with tempfile.TemporaryDirectory() as d:
                _, report = ev.save_reports(rows, root=d, mode="live", official=True,
                                            ledger_hash=ev.OFFICIAL_HASH)
                self.assertEqual(report["scope"], "official_incomplete")

    def test_reports_metadata_only(self):
        def invoke(request):
            result = copy.deepcopy(self.invoke(request))
            result["output"].update(answer="PRIVATE_ANSWER", citations=[{"quote": "PRIVATE_QUOTE"}])
            return result
        rows = ev.evaluate([{**q, "question": "PRIVATE_QUESTION"} for q in self.questions], invoke)
        with tempfile.TemporaryDirectory() as d:
            folder, report = ev.save_reports(rows, root=d, mode="demo", official=False, ledger_hash=None)
            self.assertEqual(report["scope"], "demo")
            self.assertEqual(json.loads((folder / "summary.json").read_text(encoding="utf-8")), report)
            for f in folder.iterdir():
                self.assertNotIn("PRIVATE_", f.read_text(encoding="utf-8-sig"))

    def test_live_run_contract_and_legacy_preflight(self):
        legacy = SimpleNamespace(build_supervisor=Mock())
        with patch.object(ev.importlib, "import_module", return_value=legacy):
            with self.assertRaises(ValueError):
                ev.live_runner()
            legacy.build_supervisor.assert_not_called()
        result = self.result()
        result["output"]["trace_id"] = "b" * 32
        graph = SimpleNamespace(run=Mock(return_value=result), default_services=Mock())
        with patch.object(ev.importlib, "import_module", return_value=graph):
            invoke = ev.live_runner()
        graph.run.assert_not_called()
        graph.default_services.assert_not_called()
        rows = ev.evaluate([self.q], invoke, supervisor_trace=True)
        graph.run.assert_called_once_with(self.q["question"], question_id=self.q["question_id"])
        self.assertEqual(rows[0]["record_status"], "ok")
        self.assertEqual(rows[0]["trace_id"], "b" * 32)

    def test_live_custom_services_factory(self):
        svc = object()
        graph = SimpleNamespace(run=Mock(return_value=self.result()))
        module = SimpleNamespace(make=Mock(return_value=svc))
        with patch.object(ev.importlib, "import_module", side_effect=[graph, module]):
            invoke = ev.live_runner("custom:make")
        module.make.assert_called_once_with()
        graph.run.assert_not_called()
        invoke({"question": self.q["question"], "question_id": self.q["question_id"]})
        graph.run.assert_called_once_with(self.q["question"], question_id=self.q["question_id"], svc=svc)

    def test_live_cli_records_returned_trace_and_no_fabricated_id_on_error(self):
        result = self.result()
        result["output"]["trace_id"] = "c" * 32
        invoke = Mock(return_value=result)
        with tempfile.TemporaryDirectory() as d:
            with patch.object(ev, "live_runner", return_value=invoke):
                self.assertEqual(ev.main(["--live", "--question-id", "EV01", "--output-dir", d]), 0)
            self.assertEqual(set(invoke.call_args.args[0]), {"question", "question_id"})
            report = json.loads(next(Path(d).rglob("summary.json")).read_text(encoding="utf-8"))
            self.assertEqual(report["scope"], "preview")
            self.assertEqual(report["per_question"][0]["trace_id"], "c" * 32)
        rows = ev.evaluate(self.questions, Mock(side_effect=RuntimeError("PRIVATE_ERROR")),
                           supervisor_trace=True)
        self.assertEqual(rows[0]["issue"], "runner_error")
        self.assertIsNone(rows[0]["trace_id"])
        self.assertEqual(rows[1]["record_status"], "not_run")
        self.assertNotIn("PRIVATE_ERROR", json.dumps(rows))

    def test_demo_cli_and_live_preflight_exit(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(ev.main(["--demo", "--output-dir", d]), 0)
            self.assertEqual(len(list(Path(d).rglob("summary.json"))), 1)
            with patch.object(ev, "live_runner", side_effect=ValueError("NOT_READY")):
                self.assertEqual(ev.main(["--live", "--official", "--output-dir", d]), 2)
            self.assertEqual(len(list(Path(d).rglob("summary.json"))), 1)


if __name__ == "__main__":
    unittest.main()
