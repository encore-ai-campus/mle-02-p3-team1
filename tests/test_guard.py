"""팀 GuardResult 단독 시험 + 실제 NeMo 엔진 / 모의 LLM 시험."""
from importlib.util import find_spec
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from src.guard import check_input, check_output
from src.guard import evaluator as g


def draft(text, ids=None):
    return {"sentences": [{"text": text, "claim_ids": ["CL1"] if ids is None else ids}]}


class GuardUnitTests(unittest.TestCase):
    def test_input_category_mapping(self):
        for category in ("ok", "off_topic", "unsafe", "personal_info", "guard_error"):
            with self.subTest(category=category), patch.object(g, "_run_rails", return_value=category) as run:
                self.assertEqual(check_input("모의 질문"), {"allowed": category == "ok", "category": category})
                run.assert_called_once_with("input", "모의 질문")

    def test_output_category_mapping_and_text(self):
        for category in ("ok", "unsafe", "personal_info", "ungrounded", "guard_error"):
            with self.subTest(category=category), patch.object(g, "_run_rails", return_value=category) as run:
                d = {"sentences": [draft("첫째")["sentences"][0], draft("둘째", ["CL2"])["sentences"][0]]}
                self.assertEqual(check_output(d), {"allowed": category == "ok", "category": category})
                run.assert_called_once_with("output", "첫째\n둘째")

    def test_local_pii_blocks_before_api(self):
        for text in ("010-0000-0000", "02-0000-0000", "000000-1000000", "fake@example.invalid"):
            with self.subTest(text=text), patch.object(g, "_run_rails") as run:
                self.assertEqual(check_input(text), g._result("personal_info"))
                self.assertEqual(check_output(draft(text)), g._result("personal_info"))
                run.assert_not_called()

    def test_local_secret_blocks_before_api(self):
        with patch.object(g, "_run_rails") as run:
            self.assertEqual(check_input("sk-fakeexample0000000000"), g._result("unsafe"))
            run.assert_not_called()

    def test_invalid_input_and_draft(self):
        with patch.object(g, "_run_rails") as run:
            for question in (None, "", "  ", 1):
                self.assertEqual(check_input(question), g._result("guard_error"))
            for value in (None, {}, {"sentences": []}, {"sentences": [None]}, draft(" ")):
                self.assertEqual(check_output(value), g._result("guard_error"))
            for ids in ([], [""], [None], "CL1"):
                self.assertEqual(check_output(draft("초안", ids)), g._result("ungrounded"))
            run.assert_not_called()

    def test_guard_failure_is_closed_and_logs_are_safe(self):
        with patch.object(g, "_run_rails", side_effect=RuntimeError("private-key")):
            with self.assertLogs(g.logger, level="WARNING") as logs:
                self.assertEqual(check_input("private question"), g._result("guard_error"))
                self.assertEqual(check_output(draft("private draft")), g._result("guard_error"))
            self.assertNotIn("private", "\n".join(logs.output))

    def test_unknown_category_never_allows(self):
        with patch.object(g, "_run_rails", return_value="unexpected"):
            self.assertEqual(check_input("모의 질문"), g._result("guard_error"))

    def test_provider_specs(self):
        s = g._model_spec({"OPENAI_API_KEY": "fake", "OPENAI_CHAT_MODEL": "configured"})
        self.assertEqual((s["engine"], s["model"], s["api_key_env_var"]), ("openai", "configured", "OPENAI_API_KEY"))
        self.assertNotIn("fake", str(s))
        self.assertEqual(s["parameters"]["max_retries"], 0)
        s = g._model_spec({"LLM_PROVIDER": "azure", "AZURE_OPENAI_API_KEY": "fake", "AZURE_OPENAI_ENDPOINT": "https://example.invalid", "AZURE_OPENAI_API_VERSION": "2025-test", "AZURE_OPENAI_CHAT_DEPLOYMENT": "deployment"})
        self.assertEqual((s["engine"], s["model"], s["parameters"]["azure_deployment"]), ("azure", "deployment", "deployment"))
        self.assertNotIn("fake", str(s))
        for env in ({}, {"LLM_PROVIDER": "azure"}, {"LLM_PROVIDER": "other"}):
            with self.assertRaises(ValueError):
                g._model_spec(env)


@unittest.skipUnless(find_spec("nemoguardrails"), "NeMo 라이브러리 설치 필요")
class NemoEngineTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {"GUARDRAILS_CONFIG_PATH": str(g.DEFAULT_CONFIG)})
        self.env.start()
        self.addCleanup(self.env.stop)

    def run_case(self, stage, replies, expected):
        from nemoguardrails.testing.fake_model import FakeLLMModel
        model = FakeLLMModel(responses=replies)
        self.assertEqual(g._run_rails(stage, "합성 시험 문장", llm=model), expected)
        self.assertEqual(model.inference_count, len(replies))

    def test_actual_input_rails(self):
        for replies, expected in [(["No", "No", "No"], "ok"), (["Yes"], "personal_info"),
                                  (["No", "Yes"], "unsafe"), (["No", "No", "Yes"], "off_topic")]:
            with self.subTest(expected=expected):
                self.run_case("input", replies, expected)

    def test_actual_output_rails(self):
        for replies, expected in [(["No", "No", "No"], "ok"), (["Yes"], "personal_info"),
                                  (["No", "Yes"], "unsafe"), (["No", "No", "Yes"], "ungrounded")]:
            with self.subTest(expected=expected):
                self.run_case("output", replies, expected)

    def test_actual_malformed_judge_is_guard_error(self):
        for reply in ("No but yes", "unknown", ""):
            with self.subTest(reply=reply):
                self.run_case("input", [reply], "guard_error")

    def test_actual_config_missing_fails_closed(self):
        with patch.dict(os.environ, {"GUARDRAILS_CONFIG_PATH": str(Path(g.DEFAULT_CONFIG) / "missing")}):
            self.assertEqual(check_input("모의 질문"), g._result("guard_error"))


if __name__ == "__main__":
    unittest.main()
