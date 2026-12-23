"""reason.py·verify.py 시험. Neo4j 없이, 검색 결과(SearchResult)를 손으로 만들어 넣는다.

값은 graph_schema 6절·architecture 5.1의 실제 처분(DEC_003·DEC_004)을 본떴다.
구절(quote)은 시험용으로 줄여 쓴 것이다.
"""

import unittest

from src.agent.reason import build_claims
from src.agent.verify import verify_claims


def ev(eid, doc, quote, retriever="graph"):
    return {"evidence_id": eid, "span_id": eid if retriever == "graph" else None, "doc_id": doc,
            "title": "t", "url": "u", "chunk_ids": [], "start": 0, "end": len(quote),
            "source_hash": "h", "quote": quote, "page": None, "role": None,
            "retriever": retriever, "score": None, "path_ids": []}


def result(template, rows, evidence, status="ok"):
    return {"status": status, "mode": "graph", "template": template, "rows": rows,
            "evidence": evidence, "paths": [], "missing": [], "fallback": None,
            "error_code": None, "truncated": False, "elapsed_ms": 1}


# C1: DEC_001/R06과 같은 위반인 DEC_004의 과징금
C1_ROW = {"source": "DEC_001", "req": "R06", "source_finding": "DEC_001_F01", "source_role": "위반",
          "other": "DEC_004", "other_finding": "DEC_004_F01", "other_role": "위반",
          "other_facts": ["F04"], "other_judgment": ["S20"], "mid": "DEC_004_M1", "kind": "과징금",
          "outcome": "imposed", "amount": 879000000, "amount_scope": "국외이전 미공개",
          "orders": ["S24"], "linked_finding": "DEC_004_F01", "links": ["S21", "S23"]}
C1_EV = [ev("S20", "DEC_004", "국외 이전 사실을 공개하지 않은 행위는 위반에 해당한다"),
         ev("S21", "DEC_004", "국외 이전 미공개 행위에 대해 과징금을 산정한다"),
         ev("S23", "DEC_004", "최종 과징금 879,000천 원으로 결정한다"),
         ev("S24", "DEC_004", "과 징 금 : 879,000,000원")]

# C4: DEC_003 처분 목록(M1 행태정보 과징금은 R06에 연결 없음, M2 국외이전 미부과)
C4_ROWS = [
    {"doc_id": "DEC_003", "mid": "DEC_003_M1", "kind": "과징금", "outcome": "imposed",
     "amount": 10306000000, "amount_scope": "행태정보", "orders": ["S15"], "reasons": [],
     "req": None, "linked_finding": None, "links": [], "finding": None, "role": None,
     "facts": [], "judgment": []},
    {"doc_id": "DEC_003", "mid": "DEC_003_M2", "kind": "과징금", "outcome": "not_imposed",
     "amount": None, "amount_scope": None, "orders": ["S16"], "reasons": [], "req": "R06",
     "linked_finding": "DEC_003_F01", "links": ["S16"], "finding": "DEC_003_F01", "role": "위반",
     "facts": ["F03"], "judgment": ["S14"]},
]
C4_EV = [ev("S14", "DEC_003", "국외 이전 관련 동의를 받지 않은 것은 위반에 해당한다"),
         ev("S15", "DEC_003", "과징금 : 10,306,000,000원"),
         ev("S16", "DEC_003", "국외 이전 위반행위에 대해서는 과징금을 부과하지 않는다")]


def ids(claims):
    return [c["claim_id"] for c in claims]


class ReasonTest(unittest.TestCase):
    def test_c1_splits_outcome_and_amount(self):
        claims = build_claims("q", result("C1", [C1_ROW], C1_EV))
        self.assertEqual(ids(claims), ["DEC_004_F01:finding", "DEC_004_M1:outcome", "DEC_004_M1:amount"])
        self.assertTrue(all(c["verdict"] == "unchecked" for c in claims))
        self.assertEqual(claims[1]["finding_id"], "DEC_004_F01")

    def test_not_imposed_has_no_amount_claim(self):
        claims = build_claims("q", result("C4", C4_ROWS, C4_EV))
        self.assertNotIn("DEC_003_M2:amount", ids(claims))
        self.assertIn("DEC_003_M1:amount", ids(claims))

    def test_conflicting_amounts_split(self):
        other = {**C1_ROW, "amount": 900000000}
        claims = build_claims("q", result("C1", [C1_ROW, other], C1_EV))
        self.assertIn("DEC_004_M1:amount#1", ids(claims))
        self.assertIn("DEC_004_M1:amount#2", ids(claims))

    def test_error_result_gives_no_claims(self):
        self.assertEqual(build_claims("q", result("C1", [], [], status="error")), [])


class VerifyTest(unittest.TestCase):
    def run_verify(self, template, rows, evidence, round=1, target_req=None, claims=None):
        res = result(template, rows, evidence)
        claims = claims if claims is not None else build_claims("q", res)
        return verify_claims("q", claims, res, round, target_req=target_req)

    def test_c1_all_supported(self):
        v = self.run_verify("C1", [C1_ROW], C1_EV)
        self.assertEqual(v["status"], "sufficient")
        self.assertEqual(v["next_action"], "answer")
        self.assertEqual(len(v["allowed_claims"]), 3)

    def test_amount_mismatch_rejects_amount_only(self):
        evs = [e if e["evidence_id"] != "S24" else ev("S24", "DEC_004", "과 징 금 : 800,000,000원") for e in C1_EV]
        v = self.run_verify("C1", [C1_ROW], evs)
        self.assertEqual(v["status"], "partial")
        self.assertIn("DEC_004_M1:outcome", ids(v["allowed_claims"]))
        self.assertEqual(v["rejected"], [{"claim_id": "DEC_004_M1:amount", "reason": "amount_not_in_order"}])

    def test_dec003_main_and_related(self):
        # 5.1 예: R06 질문 → M2 미부과는 채택, M1 행태정보 과징금은 참고(related)
        v = self.run_verify("C4", C4_ROWS, C4_EV, target_req="R06")
        self.assertIn("DEC_003_M2:outcome", ids(v["allowed_claims"]))
        self.assertEqual(ids(v["related_claims"]), ["DEC_003_M1:outcome", "DEC_003_M1:amount"])
        self.assertEqual(v["status"], "sufficient")

    def test_dec003_c3_not_linked(self):
        # c3: 국외이전 지적(F01)에 M1 과징금을 붙인 주장 → 연결 없음으로 탈락
        c3 = {"claim_id": "DEC_003_M1:outcome", "text": "국외이전에 M1 과징금", "finding_id": "DEC_003_F01",
              "measure_id": "DEC_003_M1", "evidence_ids": ["S15"], "qualification": "위반", "verdict": "unchecked"}
        v = self.run_verify("C4", C4_ROWS, C4_EV, claims=[c3])
        self.assertEqual(v["rejected"], [{"claim_id": "DEC_003_M1:outcome", "reason": "not_linked"}])
        self.assertEqual(v["status"], "insufficient")

    def test_not_imposed_needs_explicit_words(self):
        evs = [e if e["evidence_id"] != "S16" else ev("S16", "DEC_003", "과징금 관련 의견을 들었다") for e in C4_EV]
        v = self.run_verify("C4", C4_ROWS, evs, target_req="R06")
        self.assertIn({"claim_id": "DEC_003_M2:outcome", "reason": "not_imposed_not_stated"}, v["rejected"])

    def test_vector_only_cannot_attribute(self):
        evs = [{**e, "retriever": "vector"} if e["evidence_id"] == "S24" else e for e in C1_EV]
        v = self.run_verify("C1", [C1_ROW], evs)
        reasons = {r["claim_id"]: r["reason"] for r in v["rejected"]}
        self.assertEqual(reasons["DEC_004_M1:outcome"], "vector_only_attribution")
        self.assertEqual(reasons["DEC_004_M1:amount"], "vector_only_attribution")

    def test_missing_evidence_round1_research_round2_hold(self):
        evs = [e for e in C1_EV if e["evidence_id"] not in ("S20", "S24")]
        v1 = self.run_verify("C1", [C1_ROW], evs, round=1)
        self.assertEqual((v1["status"], v1["next_action"]), ("insufficient", "research"))
        self.assertIn("S20", v1["missing"])
        v2 = self.run_verify("C1", [C1_ROW], evs, round=2)
        self.assertEqual((v2["status"], v2["next_action"]), ("insufficient", "hold"))

    def test_conflict_only_holds(self):
        other = {**C1_ROW, "outcome": "not_imposed", "amount": None}
        res = result("C1", [C1_ROW, other], C1_EV)
        claims = [c for c in build_claims("q", res) if ":outcome" in c["claim_id"]]
        v = verify_claims("q", claims, res, 1)
        self.assertEqual((v["status"], v["next_action"]), ("conflict", "hold"))

    def test_conflict_with_independent_claim_is_partial_answer(self):
        other = {**C1_ROW, "amount": 900000000}
        v = self.run_verify("C1", [C1_ROW, other], C1_EV)
        self.assertEqual((v["status"], v["next_action"]), ("partial", "answer"))
        self.assertIn("DEC_004_M1:outcome", ids(v["allowed_claims"]))


if __name__ == "__main__":
    unittest.main()