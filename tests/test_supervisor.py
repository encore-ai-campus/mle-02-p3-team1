"""cite_check.py·graph.py(Supervisor) 시험. Neo4j·LLM 없이 가짜 검색·생성·검사 함수를 넣는다.

검색 결과는 test_reason_verify의 C1(DEC_004 과징금) 예시를 그대로 쓴다.
"""

import unittest

from src.agent.cite_check import check_citations
from src.agent.graph import SupervisorServices, make_plan, run as run_public
from tests.test_reason_verify import C1_EV, C1_ROW, ev, result

def run(*args, **kwargs):
    return run_public(*args, **kwargs)["output"]


ALLOW = {"allowed": True, "category": "ok"}


def claim(cid, text, evidence_ids, qualification="위반"):
    return {"claim_id": cid, "text": text, "finding_id": None, "measure_id": None,
            "evidence_ids": evidence_ids, "qualification": qualification, "verdict": "supported"}


def draft(*sentences):
    return {"sentences": [{"text": t, "claim_ids": ids, "kind": "main"} for t, ids in sentences]}


def echo_draft(question, claims, evidence):
    """주장 문장을 그대로 한 문장씩 쓰는 가짜 생성기."""
    return draft(*[(c["text"], [c["claim_id"]]) for c in claims])


def search_returning(*rounds):
    """호출할 때마다 정해 둔 결과를 차례로 돌려주는 가짜 ③ 검색."""
    queue = list(rounds)

    def search(state):
        new = queue.pop(0)
        results = list(state.get("results") or []) + [new]
        return {"results": results, "result": new}
    return search


def services(search, generate=echo_draft, check_input=lambda q: ALLOW, check_output=lambda d: ALLOW):
    return SupervisorServices(check_input=check_input, search=search,
                              generate_answer=generate, check_output=check_output)


C1_OK = result("C1", [C1_ROW], C1_EV)
Q = "딥시크처럼 국외이전 문제가 지적된 사례 중 과징금 받은 곳은?"


class CiteCheckTest(unittest.TestCase):
    EV = [ev("S24", "DEC_004", "과 징 금 : 879,000,000원")]
    CL = [claim("c1", "DEC_004 과징금 879,000,000원", ["S24"])]

    def test_pass(self):
        out = check_citations(draft(("DEC_004는 과징금 879,000,000원을 받았다.", ["c1"])), self.CL, self.EV)
        self.assertTrue(out["passed"])

    def test_amount_changed(self):
        out = check_citations(draft(("DEC_004는 과징금 900,000,000원을 받았다.", ["c1"])), self.CL, self.EV)
        self.assertEqual(out["failures"][0]["reason"], "amount_mismatch")

    def test_unit_written_differently_still_matches(self):
        out = check_citations(draft(("과징금은 879,000천 원이다.", ["c1"])), self.CL, self.EV)
        self.assertTrue(out["passed"])

    def test_wrong_doc(self):
        out = check_citations(draft(("DEC_005는 과징금 879,000,000원을 받았다.", ["c1"])), self.CL, self.EV)
        self.assertTrue(out["failures"][0]["reason"].startswith("wrong_doc"))

    def test_sentence_without_claim(self):
        out = check_citations(draft(("근거 없는 문장이다.", [])), self.CL, self.EV)
        self.assertEqual(out["failures"][0]["reason"], "no_claim")

    def test_not_imposed_needs_source(self):
        out = check_citations(draft(("DEC_004에는 과징금을 부과하지 않았다.", ["c1"])), self.CL, self.EV)
        self.assertEqual(out["failures"][0]["reason"], "not_imposed_unsupported")

    def test_qualification_dropped(self):
        cl = [claim("c2", "DEC_016 학습 보호조치 부족 위반 소지", ["S33"], "위반 소지")]
        out = check_citations(draft(("DEC_016은 위반이다.", ["c2"])), cl, [ev("S33", "DEC_016", "소지가 있다")])
        self.assertEqual(out["failures"][0]["reason"], "qualification_dropped")

    def test_empty_draft(self):
        self.assertFalse(check_citations(None, self.CL, self.EV)["passed"])


class PlanTest(unittest.TestCase):
    def test_out_of_scope(self):
        self.assertEqual(make_plan({"question": "우리 회사 예상 과징금 계산해 주세요"})["intent"], "out_of_scope")

    def test_case_compare(self):
        p = make_plan({"question": Q})
        self.assertEqual((p["intent"], p["doc_id"], p["req"]), ("case_compare", "DEC_001", "R06"))


class SupervisorTest(unittest.TestCase):
    def test_answered_with_citations(self):
        out = run(Q, services(search_returning(C1_OK)))
        self.assertEqual(out["status"], "answered")
        self.assertIn("879,000,000원", out["answer"])
        self.assertEqual([c["evidence_id"] for c in out["citations"]][0], "S20")
        self.assertEqual(out["rounds"], 1)

    def test_input_blocked(self):
        out = run(Q, services(search_returning(), check_input=lambda q: {"allowed": False, "category": "unsafe"}))
        self.assertEqual((out["status"], out["reason"]), ("refused", "input_blocked"))

    def test_input_guard_error_holds(self):
        def broken(q):
            raise RuntimeError
        out = run(Q, services(search_returning(), check_input=broken))
        self.assertEqual((out["status"], out["reason"]), ("hold", "system_error"))

    def test_out_of_scope_skips_search(self):
        out = run("테무 금액 기준으로 우리 회사 예상 과징금 계산해 주세요", services(search_returning()))
        self.assertEqual((out["status"], out["reason"], out["rounds"]), ("hold", "out_of_scope", 0))

    def test_graph_empty_falls_back_to_vector(self):
        empty = result("C1", [], [], status="empty")
        vec = {**result(None, [], [ev("V1", "GUIDE_004", "국외 이전 안내", "vector")]), "mode": "vector",
               "fallback": "graph→vector"}
        out = run(Q, services(search_returning(empty, vec)))
        self.assertEqual(out["rounds"], 2)
        self.assertEqual((out["mode"], out["fallback"]), ("vector", "graph→vector"))
        self.assertEqual((out["status"], out["reason"]), ("hold", "insufficient_evidence"))
        self.assertFalse(out["citations"])

    def test_db_unavailable_holds(self):
        down = {**result("C1", [], [], status="error"), "error_code": "db_unavailable"}
        out = run(Q, services(search_returning(down)))
        self.assertEqual((out["status"], out["reason"], out["rounds"]), ("hold", "system_error", 1))

    def test_citation_failure_discards_draft(self):
        bad = lambda q, c, e: draft(("DEC_004는 과징금 900,000,000원을 받았다.", [c[0]["claim_id"]]))
        out = run(Q, services(search_returning(C1_OK), generate=bad))
        self.assertEqual((out["status"], out["reason"], out["answer"]), ("hold", "citation_failed", None))

    def test_generation_error_not_retried_again(self):
        calls = []

        def broken(q, c, e):
            calls.append(1)
            raise RuntimeError
        out = run(Q, services(search_returning(C1_OK), generate=broken))
        self.assertEqual((out["status"], out["reason"], len(calls)), ("hold", "system_error", 1))

    def test_output_blocked(self):
        out = run(Q, services(search_returning(C1_OK),
                              check_output=lambda d: {"allowed": False, "category": "personal_info"}))
        self.assertEqual((out["status"], out["reason"]), ("hold", "output_blocked"))


class PublicResultTest(unittest.TestCase):
    def test_public_result_contains_citations_and_safe_decisions(self):
        public = run_public(Q, services(search_returning(C1_OK)))
        self.assertEqual(set(public), {"output", "trajectory"})
        self.assertIn("[1]", public["output"]["answer"])
        self.assertTrue(public["trajectory"])
        self.assertTrue(all(set(d) == {"rule", "target", "reason", "round"} for d in public["trajectory"]))
        self.assertEqual(public["trajectory"][-1]["target"], "__end__")

    def test_interpretation_failure_holds_without_search(self):
        svc = services(search_returning())
        def broken(q):
            raise RuntimeError("model_unavailable")
        svc.plan_llm = broken
        out = run(Q, svc)
        self.assertEqual((out["status"], out["reason"], out["rounds"]), ("hold", "system_error", 0))

    def test_missing_alternate_query_terminates(self):
        vec = {**result(None, [], [ev("V1", "DEC_005", "다른 사건", "vector")]), "mode": "vector"}
        svc = services(search_returning(vec))
        svc.plan_llm = lambda q: {"intent": "case_outcome", "requested_parts": ["outcome"],
                                  "doc_id": None, "req": None, "issue_id": None,
                                  "search_query": q, "alternate_query": None}
        out = run("퍼플렉시티 처분은?", svc)
        self.assertEqual((out["status"], out["reason"], out["rounds"]), ("hold", "insufficient_evidence", 1))

    def test_generation_insufficient_evidence_is_not_system_error(self):
        def broken(q, c, e):
            raise RuntimeError("insufficient_evidence")
        out = run(Q, services(search_returning(C1_OK), generate=broken))
        self.assertEqual((out["status"], out["reason"]), ("hold", "insufficient_evidence"))


if __name__ == "__main__":
    unittest.main()