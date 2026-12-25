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


def with_kind(draft):
    """모델 응답에는 없는 출력 명세의 kind를 생성 코드가 붙인다."""
    return {"sentences": [{**row, "kind": "main"} for row in draft["sentences"]]}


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
            self.assertEqual(generate_answer(self.question, self.claims, self.evidence), with_kind(reversed_draft))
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

    def _qualified_measure_fixture(self):
        # 실제 사건을 재정의하지 않는 합성 입력. 상위 reason.py의 정형 주장 형태.
        claim = {
            "claim_id": "DEC_901_M1:outcome",
            "text": "DEC_901 DEC_901_M1: 개선권고 비금전 처분 (비금전)",
            "finding_id": "DEC_901_F1", "measure_id": "DEC_901_M1",
            "qualification": "위반 소지", "verdict": "supported", "evidence_ids": ["S1"],
        }
        evidence = [{"evidence_id": "S1", "doc_id": "DEC_901", "retriever": "graph",
                     "quote": "합성 시험 근거: 개선권고"}]
        return claim, evidence

    def test_qualified_graph_measure_preserves_qualification_and_citation(self):
        from src.agent.cite_check import check_citations
        for suffix, text, expected in (
            ("outcome", "개선권고 비금전 처분 (비금전)", "개선권고 처분이 내려졌습니다"),
            ("amount", "과징금 12,345원", "12,345원"),
        ):
            with self.subTest(suffix=suffix):
                claim, evidence = self._qualified_measure_fixture()
                claim.update(claim_id=f"DEC_901_M1:{suffix}", text=f"DEC_901 DEC_901_M1: {text}")
                evidence[0]["quote"] = f"합성 시험 근거: {text}"
                claims = [claim]
                snapshot = deepcopy((claims, evidence))

                def copy_prompt(messages):
                    rows = json.loads(messages[1]["content"])["claims"]
                    self.assertIn("위반 소지", rows[0]["text"])
                    return json.dumps({"sentences": [{"text": row["text"],
                                                       "claim_ids": [row["claim_id"]]} for row in rows]})

                with patch.object(answer, "_request", side_effect=copy_prompt) as request:
                    draft = generate_answer(self.question, claims, evidence)
                request.assert_called_once()
                self.assertEqual(draft["sentences"][0]["claim_ids"], [claim["claim_id"]])
                self.assertIn(expected, draft["sentences"][0]["text"])
                self.assertIn("위반 소지", draft["sentences"][0]["text"])
                self.assertTrue(check_citations(draft, claims, evidence)["passed"])
                self.assertEqual((claims, evidence), snapshot)

    def test_missing_qualification_still_rejected_for_invalid_measure_or_finding(self):
        for claim_update, evidence_update in (
            ({}, {"retriever": "vector"}),
            ({}, {"doc_id": "DEC_902"}),
            ({"claim_id": "DEC_901_M1:general"}, {}),
            ({"finding_id": "DEC_902_F1"}, {}),
            ({"finding_id": None}, {}),
            ({"text": "DEC_901 DEC_901_M1: 구조가 불명확한 주장"}, {}),
            ({"claim_id": "DEC_901_F1:finding",
              "text": "DEC_901 DEC_901_F1: R11 위반", "measure_id": None}, {}),
        ):
            with self.subTest(claim_update=claim_update, evidence_update=evidence_update):
                claim, evidence = self._qualified_measure_fixture()
                claim.update(claim_update)
                evidence[0].update(evidence_update)
                with patch.object(answer, "_request") as request:
                    with self.assertRaisesRegex(GenerationError, "missing_qualification"):
                        generate_answer(self.question, [claim], evidence)
                    request.assert_not_called()
                    self.assertEqual(answer.get_generation_attempts(), 0)

    def test_qualified_graph_measure_rejects_model_dropping_qualification(self):
        claim, evidence = self._qualified_measure_fixture()

        def drop_qualification(messages):
            row = json.loads(messages[1]["content"])["claims"][0]
            text = row["text"].replace(" (위반 소지로 판단된 사안)", "")
            self.assertNotIn("위반 소지", text)
            return json.dumps({"sentences": [{"text": text, "claim_ids": [row["claim_id"]]}]})

        with patch.object(answer, "_request", side_effect=drop_qualification) as request:
            with self.assertRaisesRegex(GenerationError, "^generation_failed$"):
                generate_answer(self.question, [claim], evidence)
            self.assertEqual(request.call_count, 2)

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
            self.assertEqual(generate_answer(self.question, self.claims, self.evidence), with_kind(self.draft))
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
            self.assertEqual(generate_answer(self.question, self.claims, self.evidence), with_kind(self.draft))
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
            self.assertEqual(generate_answer(self.question, claims, self.evidence), with_kind(self.draft))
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
        # GUIDE_004 실제 청크에서 조건과 문장 끝까지 포함한 구절을 선택한다.
        excerpt = ("개인정보의 국외 이전은 개인정보를 국외에서 조회하는 경우를 포함하여 국외로 제공하거나 "
                   "처리위탁 또는 보관하는 경우를 의미한다.")
        expected = {"sentences": [{"text": excerpt, "claim_ids": [claims[0]["claim_id"]]}]}
        snapshot = deepcopy((claims, evidence))
        with patch.object(answer, "_request", return_value=json.dumps(expected)) as request:
            draft = generate_answer(question, claims, evidence)
        self.assertEqual(draft, with_kind(expected))
        self.assertTrue(check_citations(draft, claims, evidence)["passed"])
        self.assertEqual((claims, evidence), snapshot)
        self.assertTrue(json.loads(request.call_args.args[0][1]["content"])["claims"][0]["extractive"])
        request.assert_called_once()

    def test_vector_accepts_list_without_sentence_end_and_normalizes_whitespace(self):
        evidence = [{"evidence_id": "E1", "doc_id": "GUIDE_001", "retriever": "vector",
                     "quote": "서론\n\n1. 처리 목적\n  2. 보유 기간\n\n부록"}]
        claims = [{"claim_id": "E1:general", "text": evidence[0]["quote"],
                   "evidence_ids": ["E1"], "verdict": "supported"}]
        expected = {"sentences": [{"text": "1. 처리 목적 2. 보유 기간", "claim_ids": ["E1:general"]}]}
        with patch.object(answer, "_request", return_value=json.dumps(expected)):
            self.assertEqual(generate_answer("알려야 할 항목?", claims, evidence), with_kind(expected))

    def _assert_excerpt_preserved(self, quote, rejected):
        """실제 원문에 존재하더라도 뜻을 바꾸는 부분 인용은 생성 단계에서 거절한다."""
        evidence = [{"evidence_id": "E1", "doc_id": "GUIDE_001", "retriever": "vector", "quote": quote}]
        claims = [{"claim_id": "E1:general", "text": quote, "evidence_ids": ["E1"], "verdict": "supported"}]
        original = deepcopy((claims, evidence))
        full = " ".join(quote.split())
        valid = {"sentences": [{"text": full, "claim_ids": ["E1:general"]}]}
        for excerpt in rejected:
            with self.subTest(excerpt=excerpt):
                self.assertIn(excerpt, full)  # 기존의 부분 문자열 검사만으로는 통과하는 사례
                invalid = {"sentences": [{"text": excerpt, "claim_ids": ["E1:general"]}]}
                with patch.object(answer, "_request", return_value=json.dumps(invalid)) as request:
                    with self.assertRaisesRegex(GenerationError, "^generation_failed$"):
                        generate_answer("자료의 기준을 설명해 주세요.", claims, evidence)
                    self.assertEqual(request.call_count, 2)
        with patch.object(answer, "_request", return_value=json.dumps(valid)) as request:
            self.assertEqual(generate_answer("자료의 기준을 설명해 주세요.", claims, evidence), with_kind(valid))
            request.assert_called_once()
        self.assertEqual((claims, evidence), original)

    def test_vector_preserves_conditions_before_and_after_statement(self):
        for quote, excerpt in [
            ("별도의 동의를 받은 경우에만 개인정보를 이전할 수 있다.", "개인정보를 이전할 수 있다."),
            ("자료 사용은 사전에 승인받은 경우에 한한다.", "자료 사용은 사전에 승인받은 경우"),
            ("접근 권한이 있는 경우에만\n자료를 열람할 수 있다.", "자료를 열람할 수 있다."),
            ("보호조치를 완료한 경우에만\n\n서비스를 이용할 수 있다.", "서비스를 이용할 수 있다."),
        ]:
            with self.subTest(quote=quote):
                self._assert_excerpt_preserved(quote, [excerpt])

    def test_vector_preserves_negation(self):
        for quote, excerpt in [
            ("자료를 임의로 사용할 수 있다는 뜻은 아니다.", "자료를 임의로 사용할 수 있다"),
            ("업체에 개인정보를 제공하여서는 아니 된다.", "업체에 개인정보를 제공하여서는"),
            ("미승인 업체에는 자료 제공 금지", "자료 제공"),
        ]:
            with self.subTest(quote=quote):
                self._assert_excerpt_preserved(quote, [excerpt])

    def test_vector_preserves_exception_in_following_sentence(self):
        self._assert_excerpt_preserved(
            "자료의 재사용은 가능하다.\n\n다만, 승인되지 않은 목적으로는 사용할 수 없다.",
            ["자료의 재사용은 가능하다.", "다만, 승인되지 않은 목적으로는 사용할 수 없다."],
        )

    def test_vector_preserves_conditions_of_numbered_list(self):
        self._assert_excerpt_preserved(
            "다음 조건을 모두 충족해야 한다.\n\n1. 사전에 승인받음\n\n2. 다른 목적으로 재사용하지 않음",
            ["1. 사전에 승인받음", "2. 다른 목적으로 재사용하지 않음",
             "다음 조건을 모두 충족해야 한다. 1. 사전에 승인받음"],
        )

    def test_vector_retries_clipped_excerpt_then_retains_complete_citation(self):
        from src.agent.cite_check import check_citations
        quote = "계약상 재사용이 허용된 경우에도 승인 범위를 벗어나서는 안 된다."
        evidence = [{"evidence_id": "E1", "doc_id": "GUIDE_001", "retriever": "vector", "quote": quote}]
        claims = [{"claim_id": "E1:general", "text": quote, "evidence_ids": ["E1"], "verdict": "supported"}]
        draft = {"sentences": [{"text": quote, "claim_ids": ["E1:general"]}]}
        cropped = {"sentences": [{"text": "계약상 재사용이 허용된 경우", "claim_ids": ["E1:general"]}]}
        with patch.object(answer, "_request", side_effect=[json.dumps(cropped), json.dumps(draft)]) as request:
            actual = generate_answer("계약서에서 확인할 사항은?", claims, evidence)
        self.assertEqual(actual, with_kind(draft))
        self.assertEqual(request.call_count, 2)
        self.assertEqual(request.call_args_list[0], request.call_args_list[1])
        self.assertTrue(check_citations(actual, claims, evidence)["passed"])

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
            ("DEC_005_M1:outcome", "DEC_005 DEC_005_M1: 과징금 부과 (국외이전 별도 동의 누락)", "DEC_005_F01", "DEC_005_M1", "위반"),
            ("DEC_005_M1:amount", "DEC_005 DEC_005_M1: 과징금 1,978,000,000원", "DEC_005_F01", "DEC_005_M1", "위반"),
            ("DEC_019_M1:outcome", "DEC_019 DEC_019_M1: 경고 비금전 처분 (비금전)", "DEC_019_F01", "DEC_019_M1", "위반"),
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
        self.assertIn("국외이전 근거·고지 요건", rendered[0])
        self.assertIn("테무 (DEC_004)", rendered[0])
        self.assertNotIn("DEC_004", rendered[1])
        self.assertNotIn("DEC_004_M1", " ".join(rendered))
        self.assertTrue(all(row["kind"] == "main" for row in draft["sentences"]))
        self.assertIn("국외이전 미공개", rendered[1])
        self.assertIn("879,000,000원", rendered[2])
        self.assertIn("미부과", rendered[3])
        self.assertIn("위반 소지", rendered[4])
        self.assertIn("알리 (DEC_005)", rendered[5])
        self.assertIn("1,978,000,000원", rendered[6])
        self.assertIn("경고 처분이 내려졌습니다", rendered[7])
        self.assertTrue(all(not text.endswith("\n") for text in rendered))
        final = " ".join(f"{text} [{i}]" for i, text in enumerate(rendered, 1))
        self.assertIn("확인되었습니다. [1] \n- 과징금", final)
        self.assertEqual([row["claim_ids"][0] for row in draft["sentences"]], [c["claim_id"] for c in claims])
        self.assertTrue(check_citations(draft, claims, evidence)["passed"])
        self.assertEqual((claims, evidence), snapshot)
        request.assert_called_once()
        # 형식 불일치가 아니라 실제 금액 변조만으로 거절되는지 확인한다.
        modified = json.loads(copy_prompt(request.call_args.args[0]))
        modified["sentences"][2]["text"] = modified["sentences"][2]["text"].replace("879,000,000", "1,978,000,000")
        with patch.object(answer, "_request", return_value=json.dumps(modified)):
            with self.assertRaisesRegex(GenerationError, "^generation_failed$"):
                generate_answer("국외 이전 사례의 처분 비교", claims, evidence)


    def test_checklist_uses_requirement_names_and_keeps_inline_citations(self):
        from src.agent.cite_check import check_citations
        cases = [
            ("CK05_01", "R05", "실제 처리·저장 국가", "처리 지역 및 접근 요건"),
            ("CK07_01", "R07", "이전받는 업체와 역할", "이전받는 업체·재이전 요건"),
            ("CK06_01", "R06", "적용 근거와 전제 사실", "국외이전 근거·고지 요건"),
        ]
        claims, evidence = [], []
        for i, (check, req, item, _) in enumerate(cases, 1):
            eid = f"S{i}"
            claims.append({"claim_id": f"{check}:check", "text": f"{req} {check}: {item}",
                           "evidence_ids": [eid], "verdict": "supported"})
            evidence.append({"evidence_id": eid, "doc_id": "GUIDE_004",
                             "retriever": "graph", "quote": item})
        snapshot = deepcopy((claims, evidence))

        def copy_prompt(messages):
            rows = json.loads(messages[1]["content"])["claims"]
            return json.dumps({"sentences": [
                {"text": row["text"], "claim_ids": [row["claim_id"]]} for row in rows
            ]})

        with patch.object(answer, "_request", side_effect=copy_prompt):
            draft = generate_answer("무엇을 확인해야 하나요?", claims, evidence)
        rows = draft["sentences"]
        self.assertEqual([row["text"] for row in rows], [
            ("" if i == 0 else "\n") + f"- {name}의 확인 항목: {item}"
            for i, (_, _, item, name) in enumerate(cases)
        ])
        self.assertEqual([row["claim_ids"] for row in rows],
                         [[claim["claim_id"]] for claim in claims])
        # Supervisor의 문장별 인용 번호 결합과 동일한 출력 방식으로 검증.
        final = " ".join(f"{row['text']} [{i}]" for i, row in enumerate(rows, 1))
        self.assertIn("[1] \n- ", final)
        self.assertIn("[2] \n- ", final)
        self.assertTrue(check_citations(draft, claims, evidence)["passed"])
        self.assertEqual((claims, evidence), snapshot)

    def test_vector_multiple_selected_passages_from_one_source_keep_links(self):
        from src.agent.cite_check import check_citations
        quote = "서론. 확인할 항목은 처리 목적이다. 관련 없는 통계. 데이터 보유 기간을 확인한다."
        evidence = [{"evidence_id": "E1", "doc_id": "GUIDE_001", "retriever": "vector", "quote": quote}]
        claims = [{"claim_id": "E1:general", "text": quote, "evidence_ids": ["E1"], "verdict": "supported"}]
        picked = ["확인할 항목은 처리 목적이다.", "데이터 보유 기간을 확인한다."]
        raw = {"sentences": [{"text": text, "claim_ids": ["E1:general"]} for text in picked]}
        snapshot = deepcopy((claims, evidence))
        with patch.object(answer, "_request", return_value=json.dumps(raw)) as request:
            draft = generate_answer("외부 서비스 도입 전 무엇을 확인하나요?", claims, evidence)
        result = draft["sentences"]
        self.assertEqual(len(result), 2)
        for row, text in zip(result, picked):
            self.assertIn("- " + text, row["text"])
            self.assertEqual(row["claim_ids"], ["E1:general"])
            self.assertEqual(row["kind"], "main")
            self.assertFalse(row["text"].endswith("\n"))
        final = " ".join(f"{row['text']} [1]" for row in result)
        self.assertIn("[1] \n- ", final)
        self.assertNotIn("관련 없는 통계", " ".join(row["text"] for row in result))
        self.assertTrue(check_citations(draft, claims, evidence)["passed"])
        self.assertEqual((claims, evidence), snapshot)
        request.assert_called_once()
        # 같은 구절의 중복, 선택 원문에 없는 새 사실을 거절한다.
        for bad in ([raw["sentences"][0]] * 2,
                    [{"text": "보유 기간은 10년이다.", "claim_ids": ["E1:general"]}]):
            with self.subTest(bad=bad), patch.object(answer, "_request", return_value=json.dumps({"sentences": bad})) as req:
                with self.assertRaisesRegex(GenerationError, "^generation_failed$"):
                    generate_answer("확인할 사항은?", claims, evidence)
                self.assertEqual(req.call_count, 2)

    def test_vector_comparison_table_preserves_actual_guide_footnote_and_layout(self):
        """실제 GUIDE_001의 표와 다음 청크 각주를 원래 승인 ID로 인용한다."""
        from src.agent.cite_check import check_citations
        from src.agent.reason import build_claims
        from src.ingest.documents import read_documents, split_document

        document, = read_documents(answer.ROOT, ["GUIDE_001"])
        chunks = {chunk.chunk_id: chunk for chunk in split_document(document)}
        evidence = []
        for eid in ("GUIDE_001_C044", "GUIDE_001_C045"):
            chunk = chunks[eid]
            evidence.append({"evidence_id": eid, "doc_id": document.doc_id,
                             "retriever": "vector", "quote": chunk.text,
                             "source_hash": chunk.source_hash, "start": chunk.start, "end": chunk.end})
        question = "개인용과 기업용 API의 기본 학습 설정은 각각 어떻게 다른가요?"
        claims = build_claims(question, {"status": "ok", "evidence": evidence})
        for claim in claims:
            claim["verdict"] = "supported"
        table = next(block.strip("\n") for block in evidence[0]["quote"].split("\n\n")
                     if block.lstrip().startswith("구분"))
        note = "17) OpenAI ChatGPT 서비스 중심으로 정리(’25. 8. 3. 기준)"
        raw = {"sentences": [{"text": " ".join(table.split()), "claim_ids": [claims[0]["claim_id"]]}]}
        snapshot = deepcopy((claims, evidence))
        with patch.object(answer, "_request", return_value=json.dumps(raw)) as request:
            draft = generate_answer(question, claims, evidence)
        rows = draft["sentences"]
        self.assertEqual([row["claim_ids"] for row in rows],
                         [["GUIDE_001_C044:general"], ["GUIDE_001_C045:general"]])
        self.assertIn("```text\n", rows[0]["text"])
        self.assertIn("개인용 vs. 기업용 API 라이선스 비교17)", rows[0]["text"])
        self.assertIn("기본적으로 학습 활용(opt-out 가능)", rows[0]["text"])
        self.assertIn("학습 미활용(기본값)", rows[0]["text"])
        self.assertTrue(any(line.lstrip().startswith("AI 학습 활용")
                            for line in rows[0]["text"].splitlines()))
        self.assertTrue(rows[0]["text"].endswith("```\n"))
        self.assertTrue(rows[1]["text"].endswith(note))
        self.assertNotIn("16) API(", rows[1]["text"])
        final = " ".join(f"{row['text']} [{i}]" for i, row in enumerate(rows, 1))
        self.assertIn("```\n [1]", final)
        self.assertTrue(final.endswith(note + " [2]"))
        self.assertTrue(check_citations(draft, claims, evidence)["passed"])
        self.assertEqual((claims, evidence), snapshot)
        request.assert_called_once()

    def _comparison_fixture(self, *, numbered=True):
        table = "구분    A 방식    B 방식\n학습    기본 허용. 선택 해제 가능    학습 미활용"
        quote = ("<방식 비교7)>\n\n" if numbered else "<방식 비교>\n\n") + table + "\n\n다른 설명."
        note = "7) 2025년 기준, 특정 서비스에 한함."
        tail = note + "\n\n별도 설명."
        evidence = [
            {"evidence_id": "G1", "doc_id": "GUIDE_099", "retriever": "vector",
             "source_hash": "same-source", "start": 0, "end": len(quote), "quote": quote},
            {"evidence_id": "G2", "doc_id": "GUIDE_099", "retriever": "vector",
             "source_hash": "same-source", "start": len(quote), "end": len(quote) + len(tail), "quote": tail},
        ]
        claims = [{"claim_id": f"{e['evidence_id']}:general", "text": e["quote"],
                   "evidence_ids": [e["evidence_id"]], "verdict": "supported"} for e in evidence]
        picked = {"text": " ".join(table.split()), "claim_ids": ["G1:general"]}
        return evidence, claims, picked, note

    def test_vector_comparison_table_rejects_partial_row_and_keeps_unmarked_table(self):
        evidence, claims, picked, _ = self._comparison_fixture(numbered=False)
        clipped = {**picked, "text": "선택 해제 가능 학습 미활용"}
        self.assertIn(clipped["text"], picked["text"])
        with patch.object(answer, "_request", return_value=json.dumps({"sentences": [clipped]})) as request:
            with self.assertRaisesRegex(GenerationError, "^generation_failed$"):
                generate_answer("학습 설정 비교", claims, evidence)
            self.assertEqual(request.call_count, 2)
        with patch.object(answer, "_request", return_value=json.dumps({"sentences": [picked]})) as request:
            draft = generate_answer("학습 설정 비교", claims[:1], evidence[:1])
        self.assertEqual(len(draft["sentences"]), 1)
        self.assertIn("A 방식    B 방식\n학습", draft["sentences"][0]["text"])
        request.assert_called_once()

    def test_vector_comparison_table_rejects_unverified_or_wrong_footnote(self):
        for variant in ("missing", "unsupported", "other_doc", "other_hash", "nonadjacent", "truncated", "ambiguous"):
            with self.subTest(variant=variant):
                evidence, claims, picked, note = self._comparison_fixture()
                if variant == "missing":
                    evidence, claims = evidence[:1], claims[:1]
                elif variant == "unsupported":
                    claims[1]["verdict"] = "insufficient"
                elif variant == "other_doc":
                    evidence[1]["doc_id"] = "GUIDE_098"
                elif variant == "other_hash":
                    evidence[1]["source_hash"] = "different-source"
                elif variant == "nonadjacent":
                    evidence[1]["start"] += 100
                    evidence[1]["end"] += 100
                elif variant == "truncated":
                    evidence[1]["quote"] = "7) 2025년 기준, 특정 서비스에"
                    evidence[1]["end"] = evidence[1]["start"] + len(evidence[1]["quote"])
                    claims[1]["text"] = evidence[1]["quote"]
                elif variant == "ambiguous":
                    evidence[1]["quote"] = note + "\n\n7) 다른 기준\n\n별도 설명."
                    evidence[1]["end"] = evidence[1]["start"] + len(evidence[1]["quote"])
                    claims[1]["text"] = evidence[1]["quote"]
                with patch.object(answer, "_request", return_value=json.dumps({"sentences": [picked]})) as request:
                    with self.assertRaisesRegex(GenerationError, "^insufficient_evidence$"):
                        generate_answer("학습 설정 비교", claims, evidence)
                    request.assert_called_once()

    def test_vector_comparison_table_does_not_duplicate_selected_footnote(self):
        evidence, claims, picked, note = self._comparison_fixture()
        raw = {"sentences": [picked, {"text": note, "claim_ids": ["G2:general"]}]}
        with patch.object(answer, "_request", return_value=json.dumps(raw)) as request:
            draft = generate_answer("학습 설정 비교", claims, evidence)
        self.assertEqual(len(draft["sentences"]), 2)
        self.assertEqual(sum(row["text"].count(note) for row in draft["sentences"]), 1)
        self.assertEqual(draft["sentences"][1]["claim_ids"], ["G2:general"])
        request.assert_called_once()

    def test_graph_groups_distinct_measures_without_moving_amounts_between_them(self):
        from src.agent.cite_check import check_citations
        # 알려진 사건에 한정하지 않는 일반 그룹 규칙. 두 처분의 금액과 부과 여부를 섞으면 안 된다.
        doc = "DEC_099"
        evidence = []
        claims = []
        for i, (mid, field, detail) in enumerate([
            ("DEC_099_M1", "outcome", "과징금 부과 (제1 위반)"),
            ("DEC_099_M2", "outcome", "과징금 부과 (제2 위반)"),
            ("DEC_099_M1", "amount", "과징금 100원"),
            ("DEC_099_M2", "amount", "과징금 200원"),
        ]):
            text = f"{doc} {mid}: {detail}"
            eid = f"S{i}"
            claims.append({"claim_id": f"{mid}:{field}", "text": text, "measure_id": mid,
                           "verdict": "supported", "evidence_ids": [eid]})
            evidence.append({"evidence_id": eid, "doc_id": doc, "retriever": "graph", "quote": text})
        def copy_prompt(messages):
            rows = json.loads(messages[1]["content"])["claims"]
            return json.dumps({"sentences": [{"text": r["text"], "claim_ids": [r["claim_id"]]} for r in rows]})
        snapshot = deepcopy((claims, evidence))
        with patch.object(answer, "_request", side_effect=copy_prompt):
            result = generate_answer("확인된 처분을 알려줘", claims, evidence)
        rows = result["sentences"]
        self.assertEqual([row["claim_ids"][0] for row in rows],
                         ["DEC_099_M1:outcome", "DEC_099_M1:amount", "DEC_099_M2:outcome", "DEC_099_M2:amount"])
        self.assertIn("처분 1", rows[0]["text"])
        self.assertIn("처분 1", rows[1]["text"])
        self.assertIn("100원", rows[1]["text"])
        self.assertIn("처분 2", rows[2]["text"])
        self.assertIn("처분 2", rows[3]["text"])
        self.assertIn("200원", rows[3]["text"])
        self.assertTrue(check_citations(result, claims, evidence)["passed"])
        self.assertEqual((claims, evidence), snapshot)


if __name__ == "__main__":
    unittest.main()
