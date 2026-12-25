"""최신 팀 추적 계약 및 기존 Langfuse 전송의 오프라인 테스트."""
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

from src.trace import TraceRecorder, disable_automatic_tracing
from src.trace import langfuse_trace as trace_module
from src.trace import check_trace


def spans(payload):
    return payload["resourceSpans"][0]["scopeSpans"][0]["spans"]


def metadata(span):
    result = {}
    for item in span["attributes"]:
        key = item["key"]
        if key.startswith("langfuse.observation.metadata."):
            result[key.rsplit(".", 1)[-1]] = item["value"]
    return result


def svalue(span, key):
    return metadata(span)[key]["stringValue"]


class TraceTests(unittest.TestCase):
    def test_trace_id_generated_and_supplied(self):
        valid = "ABCDEF1234567890ABCDEF1234567890"
        trace = TraceRecorder(trace_id=valid)
        self.assertEqual(trace.trace_id, valid.lower())
        for invalid in (None, "", "PRIVATE_QUESTION", "0" * 32, 123):
            trace = TraceRecorder(trace_id=invalid)
            self.assertRegex(trace.trace_id, r"^[0-9a-f]{32}$")
            self.assertNotEqual(trace.trace_id, "0" * 32)
            self.assertNotEqual(trace.trace_id, invalid)

    def test_stage_recording_and_timing(self):
        trace = TraceRecorder()
        with trace.step("retrieve.vector", mode="vector") as result:
            result.update(count=2, evidence_ids=["S01", "S02"], round=1)
        span, = trace.spans
        self.assertEqual(span["name"], "retrieve.vector")
        self.assertEqual(span["parentSpanId"], trace.root_id)
        self.assertEqual(span["traceId"], trace.trace_id)
        self.assertGreaterEqual(int(span["endTimeUnixNano"]), int(span["startTimeUnixNano"]))
        self.assertIn("elapsed_ms", metadata(span))

    def test_callback_accepts_decision_and_stage_event(self):
        trace = TraceRecorder(question_id="EV01")
        svc = SimpleNamespace(record_event=trace.record_event)
        self.assertTrue(svc.record_event({"rule": "S03", "target": "search", "reason": "initial", "round": 0}))
        self.assertTrue(svc.record_event({"stage": "retrieve.graph", "mode": "graph", "code": "partial", "round": 1}))
        self.assertEqual([s["name"] for s in trace.spans], ["supervisor", "retrieve.graph"])
        self.assertEqual(svalue(trace.spans[0], "rule"), "S03")
        self.assertEqual(svalue(trace.spans[0], "target"), "search")
        self.assertEqual(svalue(trace.spans[0], "reason"), "initial")
        self.assertEqual(metadata(trace.spans[1])["round"], {"intValue": "1"})
        self.assertEqual(metadata(trace.spans[1])["event_index"], {"intValue": "2"})
        root = spans(trace._payload("partial", "insufficient_evidence", 1))[0]
        self.assertEqual(svalue(root, "question_id"), "EV01")
        self.assertEqual(svalue(root, "reason"), "insufficient_evidence")

    def test_trace_id_mismatch_rejected(self):
        trace = TraceRecorder(trace_id="a" * 32)
        self.assertFalse(trace.record_event({"stage": "input_guard", "trace_id": "b" * 32}))
        self.assertFalse(trace.record_event({"stage": "input_guard", "trace_id": "PRIVATE_QUESTION"}))
        self.assertTrue(trace.record_event({"stage": "input_guard", "trace_id": trace.trace_id}))
        self.assertEqual(len(trace.spans), 1)

    def test_approved_evidence_ids_current_manifest(self):
        allowed = trace_module.load_evidence_ids()
        expected = ["N01", "N03", "N04", "N05", "N16", "F17A", "N21", "L21A"]
        self.assertTrue(set(expected).issubset(allowed))
        self.assertIn("GUIDE_004_C050", allowed)
        self.assertNotIn("GUIDE_004_C999999", allowed)
        self.assertNotIn("DEC_999_C001", allowed)
        trace = TraceRecorder()
        trace.record_event({"stage": "verify", "evidence_ids": expected + ["F17A", "N9999", "GUIDE_004_C999999"],
                            "accepted_evidence_ids": ["N01"], "rejected_evidence_ids": ["L21A"]})
        vals = metadata(trace.spans[0])
        self.assertEqual([x["stringValue"] for x in vals["evidence_ids"]["arrayValue"]["values"]], expected)
        self.assertIn("accepted_evidence_ids", vals)
        self.assertIn("rejected_evidence_ids", vals)

    def test_missing_manifest_fails_closed_for_ids(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(trace_module.load_evidence_ids(d), frozenset())
            self.assertEqual(trace_module.load_question_ids(d), frozenset())
        with patch.object(trace_module, "load_evidence_ids", return_value=frozenset()):
            trace = TraceRecorder()
            self.assertTrue(trace.record_event({"stage": "verify", "evidence_ids": ["S01"]}))
            self.assertEqual(metadata(trace.spans[0])["evidence_ids"]["arrayValue"]["values"], [])

    def test_private_values_removed_from_remote_and_local(self):
        with tempfile.TemporaryDirectory() as d:
            trace = TraceRecorder(trace_dir=d, question_id="PRIVATE_QUESTION")
            trace.record_event({"stage": "supervisor", "rule": "S03", "target": "search",
                                "reason": "PRIVATE_REASON", "round": 1, "code": "PRIVATE_CODE",
                                "question": "PRIVATE_QUESTION", "quote": "PRIVATE_QUOTE",
                                "draft": "PRIVATE_DRAFT", "api_key": "PRIVATE_KEY", "error": "PRIVATE_EXCEPTION",
                                "evidence_ids": ["N01", "S9999", "PRIVATE_IDENTIFIER"]})
            with patch.object(trace, "_send", side_effect=TimeoutError) as send:
                self.assertEqual(trace.close("hold", reason="out_of_scope", rounds=1), "local")
            payload = json.dumps(send.call_args.args[0])
            self.assertNotIn("PRIVATE_", payload)
            self.assertNotIn("S9999", payload)
            self.assertIn("N01", payload)
            self.assertNotIn("PRIVATE_", trace.fallback_path.read_text(encoding="utf-8"))

    def test_known_codes_not_replaced_with_unknown(self):
        trace = TraceRecorder()
        codes = ["multiple_intents", "bad_params", "input_blocked", "out_of_scope", "ambiguous_target",
                 "citation_failed", "output_blocked", "sufficient", "insufficient", "conflict"]
        for code in codes:
            self.assertTrue(trace.record_event({"stage": "supervisor", "code": code}))
        self.assertEqual([svalue(s, "code") for s in trace.spans], codes)

    def test_round_attempts_and_fallback_validated(self):
        trace = TraceRecorder()
        trace.record_event({"stage": "retrieve.vector", "round": 2, "attempts": 1, "fallback": "graph→vector",
                            "mode": "vector", "count": 0, "elapsed_ms": 42})
        trace.record_event({"stage": "generate", "round": True, "attempts": 3, "fallback": "PRIVATE",
                            "mode": "PRIVATE", "count": -1, "elapsed_ms": "PRIVATE"})
        a, b = map(metadata, trace.spans)
        self.assertEqual(a["round"], {"intValue": "2"})
        self.assertEqual(a["attempts"], {"intValue": "1"})
        self.assertEqual(a["fallback"], {"stringValue": "graph→vector"})
        self.assertTrue({"round", "attempts", "fallback", "mode", "count", "elapsed_ms"}.isdisjoint(b))

    def test_real_generation_retry_attempts_are_recordable_in_same_trace(self):
        from src.generation import answer
        question = "PRIVATE_QUESTION"
        claim = {"claim_id": "CL1", "text": "PRIVATE_CLAIM", "verdict": "supported",
                 "qualification": None, "evidence_ids": ["S1"]}
        evidence = [{"evidence_id": "S1", "quote": "PRIVATE_QUOTE"}]
        draft = {"sentences": [{"text": claim["text"], "claim_ids": ["CL1"]}]}
        raw = json.dumps(draft)
        expected_draft = {"sentences": [{"text": claim["text"], "claim_ids": ["CL1"], "kind": "main"}]}
        # 실제 생성 함수 + 실제 recorder, 외부 모델 응답과 전송만 모의.
        # 실패까지 포함하여 같은 실행 컨텍스트에서 시도 횟수를 읽는다.
        cases = [
            (question, [raw], 1, "ok"),
            (question, [RuntimeError("PRIVATE_PROVIDER"), raw], 2, "ok"),
            (question, [RuntimeError("PRIVATE_PROVIDER")] * 2, 2, "error"),
            ("", [], 0, "error"),
        ]
        for q, responses, expected, code in cases:
            with self.subTest(expected=expected, code=code), tempfile.TemporaryDirectory() as d:
                trace = TraceRecorder(trace_dir=d)
                with patch.object(answer, "_request", side_effect=responses) as request:
                    try:
                        with trace.step("generate") as event:
                            try:
                                result = answer.generate_answer(q, [claim], evidence)
                            finally:
                                event["attempts"] = answer.get_generation_attempts()
                    except answer.GenerationError:
                        self.assertEqual(code, "error")
                    else:
                        self.assertEqual(code, "ok")
                        self.assertEqual(result, expected_draft)
                    self.assertEqual(request.call_count, expected)
                with patch.object(trace, "_send", side_effect=TimeoutError) as send:
                    self.assertEqual(trace.close("answered" if code == "ok" else "hold"), "local")
                self.assertEqual(len(trace.spans), 1)
                span = trace.spans[0]
                self.assertEqual(span["name"], "generate")
                self.assertEqual(span["traceId"], trace.trace_id)
                self.assertEqual(span["parentSpanId"], trace.root_id)
                self.assertEqual(metadata(span)["attempts"], {"intValue": str(expected)})
                self.assertEqual(svalue(span, "code"), code)
                persisted = trace.fallback_path.read_text(encoding="utf-8")
                self.assertNotIn("PRIVATE_", persisted)
                self.assertNotIn("PRIVATE_", json.dumps(send.call_args.args[0]))
                saved_span = spans(json.loads(persisted))[1]
                self.assertEqual(metadata(saved_span)["attempts"], {"intValue": str(expected)})

    def test_generation_retry_not_affected_by_trace_recording_failure(self):
        from src.generation import answer
        question = "question"
        claims = [{"claim_id": "CL1", "text": "supported", "verdict": "supported",
                   "qualification": None, "evidence_ids": ["S1"]}]
        evidence = [{"evidence_id": "S1", "quote": "quote"}]
        draft = {"sentences": [{"text": "supported", "claim_ids": ["CL1"]}]}
        expected_draft = {"sentences": [{"text": "supported", "claim_ids": ["CL1"], "kind": "main"}]}
        trace = TraceRecorder()
        with patch.object(trace, "_span", side_effect=RuntimeError("trace failure")), \
             patch.object(answer, "_request", side_effect=[RuntimeError("first failure"), json.dumps(draft)]) as request:
            with trace.step("generate") as event:
                try:
                    self.assertEqual(answer.generate_answer(question, claims, evidence), expected_draft)
                finally:
                    event["attempts"] = answer.get_generation_attempts()
            self.assertEqual(request.call_count, 2)
        self.assertEqual(trace.spans, [])

    def test_invalid_events_do_not_interrupt_request(self):
        trace = TraceRecorder()
        for event in (None, [], {"stage": "PRIVATE"}, {"rule": "S99", "target": "search"},
                      {"rule": "S03", "target": "PRIVATE"}, {"stage": ["input_guard"]}):
            self.assertFalse(trace.record_event(event))
        self.assertEqual(trace.spans, [])
        with trace.step("unknown_stage") as result:
            result["code"] = "ok"
        self.assertEqual(trace.spans, [])

    def test_business_exception_propagates_without_text(self):
        trace = TraceRecorder()
        with self.assertRaises(RuntimeError):
            with trace.step("generate"):
                raise RuntimeError("PRIVATE_EXCEPTION")
        self.assertEqual(trace.spans[0]["status"]["code"], 2)
        self.assertNotIn("PRIVATE_EXCEPTION", json.dumps(trace._payload("error")))

    def test_trace_recording_failure_does_not_mask_business(self):
        trace = TraceRecorder()
        with patch.object(trace, "_span", side_effect=RuntimeError("broken")):
            self.assertFalse(trace.record_event({"stage": "generate"}))
            with trace.step("verify"):
                value = "normal_business_result"
            self.assertEqual(value, "normal_business_result")
            self.assertEqual(trace.close("answered"), "lost")

    def test_success_idempotent_close_and_no_new_span(self):
        trace = TraceRecorder()
        with patch.object(trace, "_send") as send:
            self.assertEqual(trace.close("answered"), "langfuse")
            self.assertEqual(trace.close("hold"), "langfuse")
            send.assert_called_once()
            self.assertFalse(trace.record_event({"stage": "generate"}))

    def test_fallback_and_custom_directory(self):
        with tempfile.TemporaryDirectory() as d:
            trace = TraceRecorder(trace_dir=d)
            with patch.object(trace, "_send", side_effect=TimeoutError):
                self.assertEqual(trace.close("hold"), "local")
            self.assertEqual(trace.fallback_path, Path(d) / trace_module.FALLBACK_NAME)
            self.assertIn(trace.trace_id, trace.fallback_path.read_text(encoding="utf-8"))

    def test_network_and_local_failure_is_lost_not_error(self):
        with tempfile.TemporaryDirectory() as d:
            file = Path(d) / "not_a_directory"
            file.write_text("x", encoding="utf-8")
            trace = TraceRecorder(trace_dir=file)
            with patch.object(trace, "_send", side_effect=TimeoutError):
                self.assertEqual(trace.close("hold"), "lost")

    def test_local_demo_full_rule_sequence_and_no_network(self):
        with tempfile.TemporaryDirectory() as d, patch.object(TraceRecorder, "_send") as send:
            result = trace_module.demo(local=True, trace_dir=d)
            send.assert_not_called()
            self.assertEqual(result["delivery"], "local")
            self.assertEqual(result["stage_count"], 17)
            payload = json.loads((Path(d) / trace_module.FALLBACK_NAME).read_text(encoding="utf-8"))
            rows = spans(payload)
            self.assertEqual(len(rows), 18)
            self.assertEqual([svalue(s, "rule") for s in rows if "rule" in metadata(s)],
                             ["S03", "S04", "S12", "S04", "S10", "S13"])
            self.assertTrue(all(s["traceId"] == result["trace_id"] for s in rows))
            with redirect_stdout(io.StringIO()) as out:
                self.assertEqual(check_trace.check_local(result["trace_id"], d), 0)
            self.assertIn("round=2", out.getvalue())
            self.assertIn("rule=S12", out.getvalue())
            with redirect_stdout(io.StringIO()):
                self.assertEqual(check_trace.check_local("f" * 32, d), 1)

    def test_send_retains_previously_working_https_transport(self):
        trace = TraceRecorder()
        response = MagicMock()
        response.read.return_value = b"{}"
        opener = MagicMock()
        opener.open.return_value.__enter__.return_value = response
        config = {"LANGFUSE_PUBLIC_KEY": "fake-pub", "LANGFUSE_SECRET_KEY": "fake-secret",
                  "LANGFUSE_BASE_URL": "https://example.invalid"}
        with patch.object(trace_module, "dotenv_values", return_value=config), \
             patch.dict(os.environ, config, clear=False), \
             patch.dict(trace_module.sys.modules, {"truststore": SimpleNamespace(SSLContext=MagicMock())}), \
             patch.object(trace_module.ssl, "create_default_context", return_value=MagicMock()), \
             patch.object(trace_module, "build_opener", return_value=opener):
            trace._send(trace._payload("ok"))
            request = opener.open.call_args.args[0]
            self.assertEqual(request.full_url, "https://example.invalid/api/public/otel/v1/traces")
            self.assertEqual(opener.open.call_args.kwargs["timeout"], 5)
            self.assertIn("Basic", request.get_header("Authorization"))
            self.assertNotIn(b"fake-secret", request.data)
            response.read.return_value = b'{"partialSuccess":{"rejectedSpans":1}}'
            with self.assertRaises(RuntimeError):
                trace._send(trace._payload("ok"))

    def test_remote_query_pagination_and_safe_summary(self):
        client = MagicMock()
        client.auth_check.return_value = True
        client.api.observations.get_many.side_effect = [
            SimpleNamespace(data=[SimpleNamespace(name="generate", type="SPAN")], meta=SimpleNamespace(cursor="next")),
            SimpleNamespace(data=[SimpleNamespace(name="PRIVATE_NAME", type="PRIVATE_TYPE")], meta=SimpleNamespace(cursor=None)),
        ]
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(check_trace.check_remote("a" * 32, client), 0)
        self.assertIn("Observation 수: 2", out.getvalue())
        self.assertNotIn("PRIVATE_", out.getvalue())
        self.assertEqual(client.api.observations.get_many.call_args.kwargs["cursor"], "next")
        self.assertEqual(client.api.observations.get_many.call_args.kwargs["trace_id"], "a" * 32)

    def test_remote_query_missing_and_error_safe(self):
        client = MagicMock()
        client.auth_check.return_value = True
        client.api.observations.get_many.return_value = SimpleNamespace(data=[], meta=SimpleNamespace(cursor=None))
        with redirect_stdout(io.StringIO()):
            self.assertEqual(check_trace.check_remote("a" * 32, client), 1)
        client.api.observations.get_many.side_effect = RuntimeError("PRIVATE_EXCEPTION")
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(check_trace.check_remote("a" * 32, client), 1)
        self.assertNotIn("PRIVATE_EXCEPTION", out.getvalue())

    def test_legacy_import_and_disable_auto_tracing(self):
        from src.observability.langfuse_trace import TraceRecorder as LegacyTrace
        self.assertIs(LegacyTrace, TraceRecorder)
        with patch.dict(os.environ, {"LANGSMITH_TRACING": "true", "LANGCHAIN_TRACING_V2": "true"}):
            disable_automatic_tracing()
            self.assertEqual(os.environ["LANGSMITH_TRACING"], "false")
            self.assertEqual(os.environ["LANGCHAIN_TRACING_V2"], "false")

if __name__ == "__main__":
    unittest.main()
