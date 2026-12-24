"""팀 명세의 답변 생성 단독 시험. 외부 API와 DB는 호출하지 않는다."""
from contextvars import Context
from copy import deepcopy
import io
import json
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

from src.generation import GenerationError, generate_answer
from src.generation import answer


class GenerationTests(unittest.TestCase):
    def setUp(self):
        self.question = "사례를 비교해줘"
        self.claims = [
            {"claim_id": "CL1", "text": "사례 A는 위반 소지입니다.", "evidence_ids": ["S1"], "qualification": "위반 소지", "verdict": "supported"},
            {"claim_id": "CL2", "text": "사례 B는 과징금 100원을 부과받았습니다.", "evidence_ids": ["S2"], "qualification": "위반", "verdict": "supported"},
            {"claim_id": "CL3", "text": "비승인 주장", "evidence_ids": ["S3"], "qualification": None, "verdict": "conflict"},
        ]
        self.evidence = [{"evidence_id": f"S{i}", "quote": f"모의 근거 {i}"} for i in range(1, 4)]
        self.draft = {"sentences": [{"text": c["text"], "claim_ids": [c["claim_id"]]} for c in self.claims[:2]]}

    def test_supported_only_and_draft_shape(self):
        reversed_draft = {"sentences": self.draft["sentences"][::-1]}
        with patch.object(answer, "_request", return_value=json.dumps(reversed_draft)) as request:
            self.assertEqual(generate_answer(self.question, self.claims, self.evidence), reversed_draft)
        payload = json.loads(request.call_args.args[0][1]["content"])
        self.assertEqual([c["claim_id"] for c in payload["claims"]], ["CL1", "CL2"])
        self.assertNotIn("비승인 주장", str(payload))
        self.assertNotIn("모의 근거", str(payload))
        request.assert_called_once()
        self.assertEqual(answer.get_generation_attempts(), 1)

    def test_no_supported_claims_no_api_call(self):
        with patch.object(answer, "_request") as request:
            with self.assertRaisesRegex(GenerationError, "no_supported_claims"):
                generate_answer(self.question, [self.claims[2]], self.evidence)
            request.assert_not_called()
            self.assertEqual(answer.get_generation_attempts(), 0)

    def test_missing_evidence_no_api_call(self):
        with patch.object(answer, "_request") as request:
            with self.assertRaisesRegex(GenerationError, "missing_evidence"):
                generate_answer(self.question, self.claims, self.evidence[:1])
            request.assert_not_called()
            self.assertEqual(answer.get_generation_attempts(), 0)

    def test_qualification_must_be_preserved_before_api(self):
        self.claims[0]["text"] = "사례 A는 위반입니다."
        with patch.object(answer, "_request") as request:
            with self.assertRaisesRegex(GenerationError, "missing_qualification"):
                generate_answer(self.question, self.claims, self.evidence)
            request.assert_not_called()
            self.assertEqual(answer.get_generation_attempts(), 0)

    def test_rejects_bad_drafts_after_at_most_two_attempts(self):
        first, second = self.draft["sentences"]
        malformed = ["not json", "[]", json.dumps({"sentences": []}),
                     json.dumps({"sentences": [first]}),
                     json.dumps({"sentences": [first, first, second]}),
                     json.dumps({"sentences": [first, {**second, "claim_ids": ["CL3"]}]}),
                     json.dumps({"sentences": [{**first, "text": "사례 A는 위반입니다."}, second]}),
                     json.dumps({"sentences": [first, {**second, "text": second["text"].replace("100원", "900원")}]}),
                     json.dumps({"sentences": [first, second], "extra": True})]
        for raw in malformed:
            with self.subTest(raw=raw), patch.object(answer, "_request", return_value=raw) as request:
                with self.assertRaisesRegex(GenerationError, "generation_failed"):
                    generate_answer(self.question, self.claims, self.evidence)
                self.assertEqual(request.call_count, 2)
                self.assertEqual(answer.get_generation_attempts(), 2)

    def test_supervisor_single_call_retries_same_request(self):
        # Supervisor는 한 번만 호출하고 generate_answer에서 재시도한다.
        original = deepcopy((self.question, self.claims, self.evidence))
        with patch.object(answer, "_request", side_effect=[RuntimeError("private SDK body"), json.dumps(self.draft)]) as request:
            self.assertEqual(generate_answer(self.question, self.claims, self.evidence), self.draft)
        self.assertEqual(request.call_count, 2)
        self.assertEqual(answer.get_generation_attempts(), 2)
        self.assertEqual(request.call_args_list[0], request.call_args_list[1])
        self.assertEqual((self.question, self.claims, self.evidence), original)

    def test_two_failures_from_single_call_are_at_most_two_requests(self):
        with patch.object(answer, "_request", side_effect=RuntimeError("private SDK error")) as request:
            with self.assertRaisesRegex(GenerationError, "^generation_failed$"):
                generate_answer(self.question, self.claims, self.evidence)
            self.assertEqual(request.call_count, 2)
            self.assertEqual(answer.get_generation_attempts(), 2)

    def test_invalid_first_draft_then_valid_draft(self):
        with patch.object(answer, "_request", side_effect=["invalid JSON", json.dumps(self.draft)]) as request:
            self.assertEqual(generate_answer(self.question, self.claims, self.evidence), self.draft)
            self.assertEqual(request.call_args_list[0], request.call_args_list[1])
        self.assertEqual(answer.get_generation_attempts(), 2)

    def test_attempt_count_resets_and_is_context_local(self):
        context = Context()
        with patch.object(answer, "_request", side_effect=[RuntimeError(), json.dumps(self.draft), json.dumps(self.draft)]) as request:
            context.run(generate_answer, self.question, self.claims, self.evidence)
            self.assertEqual(context.run(answer.get_generation_attempts), 2)
            generate_answer(self.question, self.claims, self.evidence)
            self.assertEqual(answer.get_generation_attempts(), 1)
            self.assertEqual(context.run(answer.get_generation_attempts), 2)
            with self.assertRaisesRegex(GenerationError, "bad_question"):
                generate_answer("", self.claims, self.evidence)
            self.assertEqual(answer.get_generation_attempts(), 0)
            self.assertEqual(request.call_count, 3)

    def test_known_config_failure_is_not_retried(self):
        for code in ("missing_openai_key", "missing_azure_config", "bad_provider"):
            with self.subTest(code=code), patch.object(answer, "_request", side_effect=GenerationError(code)) as request:
                with self.assertRaisesRegex(GenerationError, "^generation_failed$"):
                    generate_answer(self.question, self.claims, self.evidence)
                request.assert_called_once()
                self.assertEqual(answer.get_generation_attempts(), 1)

    def test_final_failure_does_not_leak_private_error(self):
        with patch.object(answer, "_request", side_effect=RuntimeError("secret key")) as request:
            with self.assertLogs(answer.logger, level="DEBUG") as logs:
                with self.assertRaisesRegex(GenerationError, "^generation_failed$") as error:
                    generate_answer(self.question, self.claims, self.evidence)
        self.assertEqual(request.call_count, 2)
        self.assertEqual(answer.get_generation_attempts(), 2)
        self.assertTrue(error.exception.__suppress_context__)
        self.assertNotIn("secret key", str(error.exception))
        self.assertNotIn("secret key", "\n".join(logs.output))
        self.assertNotIn(self.question, "\n".join(logs.output))

    def test_latest_claim_optional_fields_keep_draft_compatible(self):
        # kind 및 depends_on은 최신 Claim의 선택 필드. 검증 단계가 담당하며
        # 답변 생성은 승인된 문구와 ID를 그대로 사용한다.
        claims = deepcopy(self.claims)
        claims[0].update(kind="attribution", depends_on=[])
        claims[1].update(kind="amount", depends_on=["CL1"])
        snapshot = deepcopy(claims)
        with patch.object(answer, "_request", return_value=json.dumps(self.draft)) as request:
            self.assertEqual(generate_answer(self.question, claims, self.evidence), self.draft)
        self.assertEqual(claims, snapshot)
        request.assert_called_once()
        payload = json.loads(request.call_args.args[0][1]["content"])
        self.assertEqual(set(payload["claims"][0]), {"claim_id", "text"})

    def test_sdk_requests_are_limited_to_two_on_error(self):
        client = MagicMock()
        client.chat.completions.create.side_effect = RuntimeError("private provider body")
        with patch.object(answer, "_settings", return_value={}), patch.object(answer, "_client", return_value=(client, "model")):
            with self.assertRaisesRegex(GenerationError, "^generation_failed$"):
                generate_answer(self.question, self.claims, self.evidence)
        self.assertEqual(client.chat.completions.create.call_count, 2)

    def test_demo_cli_stops_after_two_failures(self):
        with patch.object(answer, "_demo", return_value=(self.question, self.claims, self.evidence)), \
             patch.object(answer, "_request", side_effect=RuntimeError("private provider body")) as request, \
             patch.object(sys, "argv", ["answer.py", "--demo"]), \
             patch("sys.stderr", new_callable=io.StringIO) as stderr:
            self.assertEqual(answer.main(), 1)
            self.assertIn("답변 생성 시험 실패", stderr.getvalue())
            self.assertNotIn("private provider body", stderr.getvalue())
        self.assertEqual(request.call_count, 2)

    def test_provider_configuration_and_retry_limit(self):
        sdk = SimpleNamespace(OpenAI=MagicMock(), AzureOpenAI=MagicMock())
        with patch.dict(sys.modules, {"openai": sdk}), patch.object(answer.sys, "platform", "linux"):
            _, model = answer._client({"OPENAI_API_KEY": "fake", "OPENAI_CHAT_MODEL": "configured"})
            self.assertEqual(model, "configured")
            sdk.OpenAI.assert_called_once_with(api_key="fake", timeout=30.0, max_retries=0)
            _, model = answer._client({"LLM_PROVIDER": "azure", "AZURE_OPENAI_API_KEY": "fake", "AZURE_OPENAI_ENDPOINT": "https://example.invalid", "AZURE_OPENAI_API_VERSION": "version", "AZURE_OPENAI_CHAT_DEPLOYMENT": "deployment"})
            self.assertEqual(model, "deployment")
            sdk.AzureOpenAI.assert_called_once_with(api_key="fake", azure_endpoint="https://example.invalid", api_version="version", timeout=30.0, max_retries=0)
            with self.assertRaisesRegex(GenerationError, "missing_azure_config"):
                answer._client({"LLM_PROVIDER": "azure"})
            with self.assertRaisesRegex(GenerationError, "bad_provider"):
                answer._client({"LLM_PROVIDER": "other"})

    def test_request_uses_json_mode_and_rejects_incomplete(self):
        client = MagicMock()
        choice = SimpleNamespace(finish_reason="stop", message=SimpleNamespace(content="{}", refusal=None))
        client.chat.completions.create.return_value = SimpleNamespace(choices=[choice])
        messages = [{"role": "user", "content": "JSON"}]
        with patch.object(answer, "_settings", return_value={}), patch.object(answer, "_client", return_value=(client, "model")):
            self.assertEqual(answer._request(messages), "{}")
            self.assertEqual(client.chat.completions.create.call_args.kwargs["response_format"], {"type": "json_object"})
            choice.finish_reason = "length"
            with self.assertRaisesRegex(GenerationError, "incomplete_model_response"):
                answer._request(messages)
            choice.finish_reason = "stop"
            choice.message.refusal = "refusal"
            with self.assertRaisesRegex(GenerationError, "incomplete_model_response"):
                answer._request(messages)

    def test_demo_uses_actual_team_source(self):
        question, claims, evidence = answer._demo()
        self.assertIn("국외에서 조회하는 경우", evidence[0]["quote"])
        self.assertEqual(evidence[0]["end"] - evidence[0]["start"], len(evidence[0]["quote"]))
        self.assertEqual(answer._prepare(question, claims, evidence), {"CL1": claims[0]["text"]})


    def test_vector_selects_actual_guide_excerpt_and_preserves_claim(self):
        from src.agent.cite_check import check_citations
        from src.agent.reason import build_claims
        question, _, evidence = answer._demo()
        evidence.append({"evidence_id": "GUIDE_001_C010", "doc_id": "GUIDE_001",
                         "retriever": "vector", "quote": "다른 주제에 대한 설명"})
        claims = build_claims(question, {"status": "ok", "evidence": evidence})
        for c in claims:
            c["verdict"] = "supported"
        # GUIDE_004 실제 청크에서 연속된 구절을 선택한다.
        excerpt = "개인정보의 국외 이전은 개인정보를 국외에서 조회하는 경우를 포함하여 국외로 제공하거나"
        expected = {"sentences": [{"text": excerpt, "claim_ids": [claims[0]["claim_id"]]}]}
        snapshot = deepcopy((claims, evidence))
        with patch.object(answer, "_request", return_value=json.dumps(expected)) as request:
            draft = generate_answer(question, claims, evidence)
        self.assertEqual(draft, expected)
        self.assertTrue(check_citations(draft, claims, evidence)["passed"])
        self.assertEqual((claims, evidence), snapshot)
        self.assertTrue(json.loads(request.call_args.args[0][1]["content"])["claims"][0]["extractive"])
        request.assert_called_once()

    def test_vector_accepts_list_without_sentence_end_and_normalizes_whitespace(self):
        evidence = [{"evidence_id": "E1", "doc_id": "GUIDE_001", "retriever": "vector",
                     "quote": "서론\n1. 처리 목적\n  2. 보유 기간\n부록"}]
        claims = [{"claim_id": "E1:general", "text": evidence[0]["quote"],
                   "evidence_ids": ["E1"], "verdict": "supported"}]
        expected = {"sentences": [{"text": "1. 처리 목적 2. 보유 기간", "claim_ids": ["E1:general"]}]}
        with patch.object(answer, "_request", return_value=json.dumps(expected)):
            self.assertEqual(generate_answer("알려야 할 항목?", claims, evidence), expected)

    def test_vector_rejects_other_sources_or_invented_amount(self):
        evidence = [
            {"evidence_id": "E1", "doc_id": "DEC_001", "retriever": "vector", "quote": "A사의 과징금은 100원이다."},
            {"evidence_id": "E2", "doc_id": "DEC_002", "retriever": "vector", "quote": "B사의 과징금은 200원이다."},
        ]
        claims = [{"claim_id": e["evidence_id"] + ":general", "text": e["quote"],
                   "evidence_ids": [e["evidence_id"]], "verdict": "supported"} for e in evidence]
        for modified in ("B사의 과징금은 200원이다.", "A사의 과징금은 200원이다."):
            with self.subTest(modified=modified):
                raw = {"sentences": [{"text": modified, "claim_ids": ["E1:general"]}]}
                with patch.object(answer, "_request", return_value=json.dumps(raw)) as request:
                    with self.assertRaisesRegex(GenerationError, "^generation_failed$"):
                        generate_answer("사례 A 처분은?", claims, evidence)
                self.assertEqual(request.call_count, 2)

    def test_vector_no_direct_evidence_has_distinct_error_without_retry(self):
        evidence = [{"evidence_id": "E1", "retriever": "vector", "quote": "관련 없는 구절"}]
        claims = [{"claim_id": "E1:general", "text": evidence[0]["quote"],
                   "evidence_ids": ["E1"], "verdict": "supported"}]
        with patch.object(answer, "_request", return_value='{"sentences": []}') as request:
            with self.assertRaisesRegex(GenerationError, "^insufficient_evidence$"):
                generate_answer("다른 주제 질문", claims, evidence)
        request.assert_called_once()
        self.assertEqual(answer.get_generation_attempts(), 1)

    def test_structured_attribution_with_only_vector_evidence_is_rejected(self):
        claims = [{"claim_id": "M1:amount", "text": "과징금 100원",
                   "kind": "amount", "measure_id": "M1", "evidence_ids": ["E1"],
                   "verdict": "supported"}]
        evidence = [{"evidence_id": "E1", "retriever": "vector", "quote": "과징금 100원"}]
        with patch.object(answer, "_request") as request:
            with self.assertRaisesRegex(GenerationError, "^insufficient_evidence$"):
                generate_answer("처분 금액은?", claims, evidence)
        request.assert_not_called()

    def test_graph_readable_claims_preserve_amount_scope_and_qualification(self):
        from src.agent.cite_check import check_citations
        texts = [
            ("DEC_004_F01:finding", "DEC_004 DEC_004_F01: R06 위반", "DEC_004_F01", None, "위반"),
            ("DEC_004_M1:outcome", "DEC_004 DEC_004_M1: 과징금 부과 (국외이전 미공개)", "DEC_004_F01", "DEC_004_M1", "위반"),
            ("DEC_004_M1:amount", "DEC_004 DEC_004_M1: 과징금 879,000,000원", "DEC_004_F01", "DEC_004_M1", "위반"),
            ("DEC_003_M2:outcome", "DEC_003 DEC_003_M2: 과징금 미부과 (국외이전 미부과)", "DEC_003_F01", "DEC_003_M2", "위반"),
            ("DEC_017_F01:finding", "DEC_017 DEC_017_F01: R06 위반 소지", "DEC_017_F01", None, "위반 소지"),
        ]
        claims, evidence = [], []
        for i, (cid, text, fid, mid, role) in enumerate(texts):
            eid = f"S{i}"
            claims.append({"claim_id": cid, "text": text, "finding_id": fid, "measure_id": mid,
                           "qualification": role, "evidence_ids": [eid], "verdict": "supported"})
            evidence.append({"evidence_id": eid, "doc_id": text.split()[0],
                             "retriever": "graph", "quote": text})
        snapshot = deepcopy((claims, evidence))

        def copy_prompt(messages):
            rows = json.loads(messages[1]["content"])["claims"]
            return json.dumps({"sentences": [{"text": row["text"], "claim_ids": [row["claim_id"]]} for row in rows]})

        with patch.object(answer, "_request", side_effect=copy_prompt) as request:
            draft = generate_answer("국외 이전 사례의 처분 비교", claims, evidence)
        rendered = [row["text"] for row in draft["sentences"]]
        self.assertIn("R06 요건", rendered[0])
        self.assertIn("국외이전 미공개", rendered[1])
        self.assertIn("879,000,000원", rendered[2])
        self.assertIn("미부과", rendered[3])
        self.assertIn("위반 소지", rendered[4])
        self.assertTrue(check_citations(draft, claims, evidence)["passed"])
        self.assertEqual((claims, evidence), snapshot)
        request.assert_called_once()
        draft["sentences"][2]["text"] = rendered[2].replace("879,000,000", "1,978,000,000")
        with patch.object(answer, "_request", return_value=json.dumps(draft)):
            with self.assertRaisesRegex(GenerationError, "^generation_failed$"):
                generate_answer("국외 이전 사례의 처분 비교", claims, evidence)


if __name__ == "__main__":
    unittest.main()
