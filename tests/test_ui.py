"""FinalOutput 구조 및 실제 Streamlit AppTest 시나리오."""
import os
from pathlib import Path
import unittest
from unittest.mock import Mock
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from src.ui.adapter import (
    blank_output, blank_public, normalize_output, call_runner, path_text,
    make_request, normalize_public_result, normalize_trajectory,
)
from src.ui.demo import demo_output, demo_public_result

APP = Path(__file__).resolve().parents[1] / "app.py"
TEST_TRACE_ID = "ab" * 16


REQUESTS = []


def fake_runner(request):
    REQUESTS.append(dict(request))
    result = demo_public_result("graph")
    result["output"]["trace_id"] = request["trace_id"]
    result["output"]["mode"] = "hybrid"
    return result


def followup_runner(request):
    if not REQUESTS:
        REQUESTS.append(dict(request))
        result = demo_public_result("multiple_intents")
        result["output"]["trace_id"] = request["trace_id"]
        return result
    return fake_runner(request)


def failing_runner(question):
    raise RuntimeError("PRIVATE_EXCEPTION")


def fake_current_services(*, blocked=False, no_evidence=False, output_blocked=False):
    """실제 main Supervisor 그래프를 실행하고 외부 서비스만 모의 처리."""
    from src.agent.graph import SupervisorServices

    quote = "개인정보를 국외에서 조회하는 경우도 국외 이전에 포함된다."
    evidence = {
        "evidence_id": "GUIDE_004_C050", "span_id": None, "doc_id": "GUIDE_004",
        "title": "테스트 안내서", "url": "https://example.org/guide", "page": None,
        "chunk_ids": ["GUIDE_004_C050"], "start": 0, "end": len(quote),
        "quote": quote, "source_hash": "test", "role": None, "retriever": "vector",
        "score": 0.9, "path_ids": [],
    }

    def search(state):
        result = {"status": "empty" if no_evidence else "ok", "mode": "vector",
                  "template": None, "rows": [], "evidence": [] if no_evidence else [evidence],
                  "paths": [], "missing": [], "fallback": None, "error_code": None,
                  "truncated": False, "elapsed_ms": 1}
        return {"results": [result], "result": result, "plan": state["plan"]}

    return SupervisorServices(
        check_input=Mock(return_value={"allowed": not blocked,
                                      "category": "personal_info" if blocked else "ok"}),
        search=Mock(side_effect=search),
        generate_answer=Mock(side_effect=lambda q, claims, e: {
            "sentences": [{"text": claims[0]["text"], "claim_ids": [claims[0]["claim_id"]],
                           "kind": "main"}]}),
        check_output=Mock(return_value={"allowed": not output_blocked,
                                       "category": "ungrounded" if output_blocked else "ok"}),
    )


class AdapterTests(unittest.TestCase):
    def test_contract_examples(self):
        for scenario, status in (("graph", "answered"), ("vector", "answered"),
                                 ("partial", "partial"), ("hold", "hold"),
                                 ("refused", "refused"), ("clarify", "clarify"),
                                 ("multiple_intents", "clarify"), ("error", "hold")):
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

    def test_path_ignores_unrecognized_metadata(self):
        raw = demo_output("graph")
        raw["paths"][0]["draft"] = "PRIVATE_DRAFT"
        raw["paths"][0]["property_checks"].append("PRIVATE_CHECK")
        raw["paths"][0]["validation_edges"].append("PRIVATE_EDGE")
        path = normalize_output(raw)["paths"][0]
        self.assertEqual(path["property_checks"], ["other_finding = linked_finding"])
        self.assertEqual(path["validation_edges"], ["FOR_REQUIREMENT"])
        self.assertNotIn("PRIVATE_", str(path))

    def test_unsafe_url_not_clickable(self):
        raw = demo_output("vector")
        raw["citations"][0]["url"] = "javascript:alert(1)"
        self.assertIsNone(normalize_output(raw)["citations"][0]["url"])

    def test_bad_payload_and_runner_exception(self):
        self.assertEqual(normalize_output({"status": []}), blank_output())
        self.assertEqual(call_runner("not_a_real_module:run", make_request("question")), blank_public())
        self.assertEqual(call_runner(f"{__name__}:failing_runner", make_request("question")), blank_public())

    def test_meta_and_trace_validation(self):
        raw = demo_output("partial")
        raw["trace_id"] = TEST_TRACE_ID
        result = normalize_output(raw)
        self.assertEqual(result["rounds"], 2)
        self.assertEqual(result["fallback"], "graph→vector")
        self.assertEqual(result["trace_id"], TEST_TRACE_ID)
        raw["trace_id"] = "PRIVATE_INPUT"
        self.assertIsNone(normalize_output(raw)["trace_id"])


    def test_request_and_fresh_trace(self):
        first = make_request(" 원래 질문 ")
        follow = make_request(" 추가 답변 ", first["question"])
        self.assertEqual(set(first), {"question", "question_id", "trace_id"})
        self.assertIsNone(first["question_id"])
        self.assertEqual(follow["question"], "원래 질문\n\n추가 확인: 추가 답변")
        self.assertRegex(follow["trace_id"], r"^[0-9a-f]{32}$")
        self.assertNotEqual(first["trace_id"], follow["trace_id"])
        for question in (" ", "a" * 2001):
            with self.assertRaises(ValueError):
                make_request(question)
        with self.assertRaises(ValueError):
            make_request("a" * 2000, "이전 질문")

    def test_public_envelope_and_trace_consistency(self):
        for raw in (None, demo_output("graph"), {"output": demo_output("graph")}):
            self.assertEqual(normalize_public_result(raw), blank_public())
        raw = demo_public_result("graph")
        raw["output"]["trace_id"] = TEST_TRACE_ID
        mismatch = normalize_public_result(raw, request_trace_id="cd" * 16)
        self.assertEqual(mismatch["output"]["status"], "answered")
        self.assertIsNone(mismatch["output"]["trace_id"])
        self.assertEqual(normalize_public_result(raw, request_trace_id=TEST_TRACE_ID)["output"]["trace_id"], TEST_TRACE_ID)
        # 공식 run()의 자체 실행 ID는 요청 ID 비교 없이 유효한 경우 표시.
        self.assertEqual(normalize_public_result(raw)["output"]["trace_id"], TEST_TRACE_ID)
        for invalid in ("PRIVATE_INPUT", "0" * 32):
            raw["output"]["trace_id"] = invalid
            self.assertIsNone(normalize_public_result(raw)["output"]["trace_id"])
        raw["output"]["trace_id"] = None
        self.assertEqual(normalize_public_result(raw, request_trace_id=TEST_TRACE_ID)["output"]["status"], "answered")

    def test_trajectory_only_safe_fields(self):
        row = {"rule": "S04", "target": "assessment", "reason": "ok", "round": 1}
        evil = {**row, "reason": "PRIVATE_QUESTION", "query": "PRIVATE_DRAFT"}
        result = normalize_trajectory([{**row, "draft": "PRIVATE_DRAFT"}, evil,
                                       {**row, "rule": "PRIVATE_RULE"}, {**row, "round": 3},
                                       {**row, "target": "PRIVATE_TARGET"}, None])
        self.assertEqual(result, [row, {**row, "reason": "unknown"}])
        intents = ("guide", "case_compare", "case_check", "case_outcome", "general", "ambiguous", "out_of_scope")
        for intent in intents:
            with self.subTest(intent=intent):
                decision = {"rule": "S01", "target": "search", "reason": intent, "round": 0}
                self.assertEqual(normalize_trajectory([decision]), [decision])

    def test_runner_only_request_fields(self):
        REQUESTS.clear()
        req = make_request("질문")
        result = call_runner(f"{__name__}:fake_runner", {**req, "results": ["PRIVATE"]})
        self.assertEqual(REQUESTS, [req])
        self.assertEqual(result["output"]["trace_id"], req["trace_id"])
        self.assertTrue(result["trajectory"])
        self.assertEqual(call_runner(f"{__name__}:fake_runner", {"question": "q", "trace_id": "0" * 32}), blank_public())


    def test_current_main_run_returns_public_result(self):
        request = make_request("해외 조회는 국외 이전인가요?")
        svc = fake_current_services()
        trace = Mock(trace_id=TEST_TRACE_ID)
        # 공식 run()은 실제 그래프를 실행하되 외부 검색·생성·추적 전송은 모의 처리.
        with (
            patch("src.agent.graph.default_services", return_value=svc),
            patch("src.trace.langfuse_trace.TraceRecorder", return_value=trace) as recorder,
        ):
            public = call_runner("", {**request, "results": ["PRIVATE"]})
        self.assertEqual(public["output"]["status"], "answered")
        self.assertIn("[1]", public["output"]["answer"])
        self.assertEqual(public["output"]["citations"][0]["evidence_id"], "GUIDE_004_C050")
        self.assertEqual(public["output"]["trace_id"], TEST_TRACE_ID)
        self.assertNotEqual(public["output"]["trace_id"], request["trace_id"])
        self.assertEqual(public["trajectory"], [
            {"rule": "S01", "target": "search", "reason": "general", "round": 0},
            {"rule": "S07", "target": "response", "reason": "sufficient", "round": 1},
            {"rule": "S13", "target": "__end__", "reason": "answered", "round": 1},
        ])
        self.assertEqual(svc.search.call_count, 1)
        self.assertEqual(svc.generate_answer.call_count, 1)
        self.assertEqual(svc.check_output.call_count, 1)
        self.assertEqual(normalize_output(public["output"])["status"], "answered")
        recorder.assert_called_once_with(question_id=None)
        trace.record_event.assert_called()
        trace.close.assert_called_once_with("answered", reason=None, rounds=1)

    def test_current_graph_refusal_hold_and_output_block(self):
        for options, status, reason in (
                ({"blocked": True}, "refused", "input_blocked"),
                ({"no_evidence": True}, "hold", "insufficient_evidence"),
                ({"output_blocked": True}, "hold", "output_blocked")):
            with self.subTest(options=options):
                svc = fake_current_services(**options)
                with (
                    patch("src.agent.graph.default_services", return_value=svc),
                    patch("src.trace.langfuse_trace.TraceRecorder", return_value=Mock(trace_id=TEST_TRACE_ID)),
                ):
                    public = call_runner("", make_request("테스트 질문"))
                self.assertEqual(public["output"]["status"], status)
                self.assertEqual(public["output"]["reason"], reason)
                self.assertIsNone(public["output"]["answer"])
                self.assertEqual(public["output"]["citations"], [])
                self.assertEqual(public["trajectory"][-1]["reason"], reason)
                if options.get("blocked"):
                    svc.search.assert_not_called()
                    svc.generate_answer.assert_not_called()

    def test_default_run_rejects_unlinked_citations(self):
        raw = demo_public_result("vector")
        raw["output"]["answer"] = "출처 번호 없는 문장"
        with patch("src.agent.graph.run", return_value=raw) as runner:
            result = call_runner("", make_request("질문"))
        runner.assert_called_once_with("질문", question_id=None)
        self.assertEqual(result["output"]["status"], "hold")
        self.assertEqual(result["output"]["reason"], "citation_failed")
        self.assertIsNone(result["output"]["answer"])
        self.assertEqual(result["output"]["citations"], [])

    def test_omitted_fields_and_path_id_preserved(self):
        raw = demo_output("graph")
        self.assertEqual(normalize_output(raw)["paths"][0]["path_id"], "P1")
        omitted = {"claim_id": "DEC_004_M1:amount#1", "text": "확인되지 않은 주장", 
                   "reason": "not_linked", "evidence_ids": ["S20", "S24"]}
        for status in ("partial", "hold"):
            raw.update(status=status, reason="insufficient_evidence", omitted_claims=[omitted])
            self.assertEqual(normalize_output(raw)["omitted_claims"], [omitted])
        # 최신 검증기가 반환하는 범위·요청 항목 누락 코드는 그대로 유지.
        for reason in ("case_scope_not_verified", "case_comparison_not_verified", "outside_requested_scope",
                       "wrong_case", "outside_requested_requirement", "checklist_scope_not_verified",
                       "outside_requested_checklist", "requested_evidence_missing"):
            with self.subTest(reason=reason):
                item = {**omitted, "claim_id": "requested:outcome", "reason": reason}
                raw.update(status="hold", reason="insufficient_evidence", omitted_claims=[item])
                self.assertEqual(normalize_output(raw)["omitted_claims"], [item])
        raw.update(status="hold", reason="output_blocked")
        self.assertEqual(normalize_output(raw)["omitted_claims"], [])


class StreamlitTests(unittest.TestCase):
    def setUp(self):
        REQUESTS.clear()
        self.env = patch.dict(os.environ, {"AI_PRIVACY_RUNNER": ""})
        self.env.start()
        self.addCleanup(self.env.stop)

    def open_app(self):
        at = AppTest.from_file(str(APP), default_timeout=15).run()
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
                                ("clarify", "추가 확인 필요"), ("multiple_intents", "추가 확인 필요"), ("error", "답변 보류")):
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
        self.assertTrue(any(c.value == REQUESTS[-1]["trace_id"] for c in at.code))
        self.assertEqual(len(at.table), 1)
        self.assertEqual(REQUESTS[-1]["question"], "시연 질문")

    def live_submit(self, at, question):
        at.text_area[0].set_value(question)
        next(b for b in at.button if b.label == "확인하기").click().run()
        self.assertFalse(at.exception)
        return at

    def test_live_clarification_new_execution(self):
        os.environ["AI_PRIVACY_RUNNER"] = f"{__name__}:followup_runner"
        at = self.open_app()
        at.radio[0].set_value("실제").run()
        self.live_submit(at, "원래 복수 질문")
        self.assertEqual(at.metric[0].value, "추가 확인 필요")
        self.assertTrue(any("추가 확인에 답하면" in i.value for i in at.info))
        self.assertEqual(len(at.get("link_button")), 0)
        self.live_submit(at, " ")
        self.assertEqual(len(REQUESTS), 1)
        self.assertTrue(any("추가 확인에 답하면" in i.value for i in at.info))
        self.live_submit(at, "첫 번째 질문만")
        self.assertEqual(len(REQUESTS), 2)
        self.assertEqual(REQUESTS[1]["question"], "원래 복수 질문\n\n추가 확인: 첫 번째 질문만")
        self.assertNotEqual(REQUESTS[0]["trace_id"], REQUESTS[1]["trace_id"])
        self.assertEqual(set(REQUESTS[1]), {"question", "question_id", "trace_id"})
        self.assertEqual(at.metric[0].value, "답변 완료")
        self.assertFalse(any("추가 확인에 답하면" in i.value for i in at.info))

    def test_clear_pending_on_reset_or_mode_change(self):
        os.environ["AI_PRIVACY_RUNNER"] = f"{__name__}:followup_runner"
        for action in ("reset", "switch"):
            with self.subTest(action=action):
                REQUESTS.clear()
                at = self.open_app()
                at.radio[0].set_value("실제").run()
                self.live_submit(at, "원래 질문")
                self.assertTrue(any("추가 확인에 답하면" in i.value for i in at.info))
                if action == "reset":
                    next(b for b in at.button if b.label == "결과 초기화").click().run()
                else:
                    at.radio[0].set_value("데모").run()
                    at.radio[0].set_value("실제").run()
                self.assertFalse(any("추가 확인에 답하면" in i.value for i in at.info))
                self.assertEqual(len(at.metric), 0)
                self.live_submit(at, "새 질문")
                self.assertEqual(REQUESTS[-1]["question"], "새 질문")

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


    def test_default_actual_mode_uses_real_graph_and_safe_question_display(self):
        svc = fake_current_services()
        with (
            patch("src.agent.graph.default_services", return_value=svc),
            patch("src.trace.langfuse_trace.TraceRecorder", return_value=Mock(trace_id=TEST_TRACE_ID)),
        ):
            at = self.open_app()
            at.radio[0].set_value("실제").run()
            self.live_submit(at, "해외 조회는 국외 이전인가요?")
        self.assertEqual(at.metric[0].value, "답변 완료")
        self.assertTrue(any(t.value == "해외 조회는 국외 이전인가요?" for t in at.text))
        self.assertTrue(any("국외 이전에 포함된다" in c.value and "[1]" in c.value for c in at.code))
        self.assertFalse(any("문장별 출처 번호" in w.value for w in at.warning))
        self.assertTrue(any(c.value == TEST_TRACE_ID for c in at.code))
        self.assertEqual(len(at.table), 1)
        self.assertEqual(len(at.get("link_button")), 1)
        # 이어서 차단된 질문을 제출하면 이전 질문과 새 질문 모두 결과 화면에서 제거.
        with (
            patch("src.agent.graph.default_services", return_value=fake_current_services(blocked=True)),
            patch("src.trace.langfuse_trace.TraceRecorder", return_value=Mock(trace_id="cd" * 16)),
        ):
            self.live_submit(at, "PRIVATE_INPUT")
        self.assertEqual(at.metric[0].value, "요청 차단")
        self.assertFalse(any(t.value == "사용자 질문" for t in at.subheader))
        self.assertNotIn("PRIVATE_INPUT", str(at.text))
        self.assertNotIn("last_question", at.session_state)


if __name__ == "__main__":
    unittest.main()
