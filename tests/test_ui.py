"""FinalOutput 구조 및 실제 Streamlit AppTest 시나리오."""
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from src.ui.adapter import blank_output, normalize_output, call_runner, path_text
from src.ui.demo import demo_output

APP = Path(__file__).resolve().parents[1] / "src/ui/app.py"
TEST_TRACE_ID = "ab" * 16


def fake_runner(question):
    result = demo_output("graph")
    result["trace_id"] = TEST_TRACE_ID
    result["mode"] = "hybrid"
    return result


def failing_runner(question):
    raise RuntimeError("PRIVATE_EXCEPTION")


class AdapterTests(unittest.TestCase):
    def test_contract_examples(self):
        for scenario, status in (("graph", "answered"), ("vector", "answered"),
                                 ("partial", "partial"), ("hold", "hold"),
                                 ("refused", "refused"), ("clarify", "clarify"),
                                 ("error", "hold")):
            with self.subTest(scenario=scenario):
                self.assertEqual(normalize_output(demo_output(scenario))["status"], status)

    def test_deny_status_never_renders_untrusted_draft(self):
        for status, reason in (("hold", "output_blocked"), ("refused", "input_blocked"),
                               ("clarify", "ambiguous_target")):
            raw = demo_output("graph")
            raw.update(status=status, reason=reason, message="PRIVATE_INPUT",
                       answer="PRIVATE_DRAFT")
            result = normalize_output(raw)
            self.assertIsNone(result["answer"])
            self.assertEqual(result["citations"], [])
            self.assertEqual(result["paths"], [])
            self.assertNotIn("PRIVATE_", str(result))

    def test_citation_required_and_matches_answer(self):
        for citations in ([], [{}]):
            raw = demo_output("graph")
            raw["citations"] = citations
            self.assertEqual(normalize_output(raw)["reason"], "citation_failed")
        raw = demo_output("graph")
        raw["answer"] = "잘못된 번호[3]"
        self.assertEqual(normalize_output(raw)["reason"], "citation_failed")

    def test_path_directions(self):
        p = demo_output("graph")["paths"][0]
        self.assertEqual(path_text(p), "<DEC_001> —(RAISED)→ <R06> ←(RAISED)— <DEC_004> —(HAS_OUTCOME)→ <DEC_004_M1>")
        p["directions"].pop()
        self.assertIsNone(path_text(p))

    def test_unsafe_url_not_clickable(self):
        raw = demo_output("vector")
        raw["citations"][0]["url"] = "javascript:alert(1)"
        self.assertIsNone(normalize_output(raw)["citations"][0]["url"])

    def test_bad_payload_and_runner_exception(self):
        self.assertEqual(normalize_output({"status": []}), blank_output())
        self.assertEqual(call_runner("not_a_real_module:run", "question"), blank_output())
        self.assertEqual(call_runner(f"{__name__}:failing_runner", "question"), blank_output())

    def test_meta_and_trace_validation(self):
        raw = demo_output("partial")
        raw["trace_id"] = TEST_TRACE_ID
        result = normalize_output(raw)
        self.assertEqual(result["rounds"], 2)
        self.assertEqual(result["fallback"], "graph→vector")
        self.assertEqual(result["trace_id"], TEST_TRACE_ID)
        raw["trace_id"] = "PRIVATE_INPUT"
        self.assertIsNone(normalize_output(raw)["trace_id"])


class StreamlitTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {"AI_PRIVACY_RUNNER": ""})
        self.env.start()
        self.addCleanup(self.env.stop)

    def open_app(self):
        at = AppTest.from_file(str(APP)).run()
        self.assertFalse(at.exception)
        return at

    def submit(self, at, scenario="graph", question="시연 질문"):
        at.selectbox[0].set_value(scenario).run()
        at.text_area[0].set_value(question)
        next(b for b in at.button if b.label == "확인하기").click().run()
        self.assertFalse(at.exception)
        return at

    def test_initial_and_blank(self):
        at = self.open_app()
        self.assertEqual(len(at.metric), 0)
        self.submit(at, question=" ")
        self.assertTrue(any("질문을 입력" in w.value for w in at.warning))
        self.assertEqual(len(at.metric), 0)

    def test_graph_answer_and_citations(self):
        at = self.submit(self.open_app())
        self.assertEqual(at.metric[0].value, "답변 완료")
        self.assertEqual(at.metric[1].value, "그래프 검색")
        self.assertTrue(any("879,000,000" in t.value for t in at.text))
        self.assertTrue(any("←(RAISED)—" in c.value for c in at.code))
        self.assertEqual(len(at.get("link_button")), 2)

    def test_vector_answer(self):
        at = self.submit(self.open_app(), "vector")
        self.assertEqual(at.metric[1].value, "벡터 검색")
        self.assertTrue(any("그래프 경로가 없습니다" in x.value for x in at.caption))
        self.assertEqual(len(at.get("link_button")), 1)

    def test_partial(self):
        at = self.submit(self.open_app(), "partial")
        self.assertEqual(at.metric[0].value, "부분 답변")
        self.assertEqual(at.metric[2].value, "2회")
        self.assertTrue(any("graph→vector" in x.value for x in at.info))
        self.assertTrue(any("제외된 주장: 1건" in x.value for x in at.caption))

    def test_no_answer_for_hold_refused_clarify_error(self):
        at = self.submit(self.open_app())
        for scenario, label in (("hold", "답변 보류"), ("refused", "요청 차단"),
                                ("clarify", "추가 확인 필요"), ("error", "답변 보류")):
            with self.subTest(scenario=scenario):
                self.submit(at, scenario)
                self.assertEqual(at.metric[0].value, label)
                self.assertFalse(any(x.value == "답변" for x in at.subheader))
                self.assertEqual(len(at.get("link_button")), 0)
                self.assertFalse(any("879,000,000" in t.value for t in at.text))

    def test_reset_clears_previous_result(self):
        at = self.submit(self.open_app())
        next(b for b in at.button if b.label == "결과 초기화").click().run()
        self.assertFalse(at.exception)
        self.assertEqual(len(at.metric), 0)

    def test_live_adapter_with_mock_supervisor(self):
        os.environ["AI_PRIVACY_RUNNER"] = f"{__name__}:fake_runner"
        at = self.open_app()
        at.radio[0].set_value("실제").run()
        at.text_area[0].set_value("시연 질문")
        next(b for b in at.button if b.label == "확인하기").click().run()
        self.assertFalse(at.exception)
        self.assertEqual(at.metric[1].value, "하이브리드 검색")
        self.assertTrue(any(c.value == TEST_TRACE_ID for c in at.code))

    def test_live_runner_exception_holds(self):
        os.environ["AI_PRIVACY_RUNNER"] = f"{__name__}:failing_runner"
        at = self.open_app()
        at.radio[0].set_value("실제").run()
        at.text_area[0].set_value("PRIVATE_INPUT")
        next(b for b in at.button if b.label == "확인하기").click().run()
        self.assertFalse(at.exception)
        self.assertEqual(at.metric[0].value, "답변 보류")
        self.assertTrue(any("처리 중 오류" in w.value for w in at.warning))
        self.assertNotIn("PRIVATE_EXCEPTION", str(at.warning))


if __name__ == "__main__":
    unittest.main()
