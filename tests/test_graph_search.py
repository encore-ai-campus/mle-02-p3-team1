import unittest
from unittest import mock

from src.retrieval import graph as g


def evidence(span_id):
    return {"evidence_id": span_id, "span_id": span_id, "doc_id": "DEC_001", "path_ids": []}


C1_ROWS = [
    {"source": "DEC_001", "req": "R06", "source_finding": "DEC_001_F01", "source_role": "위반",
     "source_facts": ["F01"], "source_judgment": ["S09"], "other": "DEC_004", "other_finding": "DEC_004_F01",
     "other_role": "위반", "other_facts": ["F04"], "other_judgment": ["S20"], "mid": "DEC_004_M1",
     "kind": "과징금", "outcome": "imposed", "amount": 1, "amount_scope": None, "orders": ["O04"],
     "linked_finding": "DEC_004_F01", "links": ["L04"]},
    # 처분 연결이 없는 행은 귀속 후보에서 빠져야 한다.
    {"source": "DEC_001", "req": "R06", "source_finding": "DEC_001_F01", "source_role": "위반",
     "source_facts": ["F01"], "source_judgment": ["S09"], "other": "DEC_005", "other_finding": "DEC_005_F01",
     "other_role": "위반", "other_facts": ["F05"], "other_judgment": ["S25"], "mid": None, "kind": None,
     "outcome": None, "amount": None, "amount_scope": None, "orders": None, "linked_finding": None, "links": None},
]


class GraphSearchTest(unittest.TestCase):
    def run_search(self, template, params, rows, restore=evidence, allowed=("verified",)):
        with mock.patch.object(g, "settings", return_value={}), \
             mock.patch.object(g, "_run", return_value=rows), \
             mock.patch.object(g, "_restore", side_effect=restore):
            return g.graph_search(template, params, allowed)

    def test_missing_params_is_bad_params(self):
        result = g.graph_search("C1", {"doc_id": "DEC_001"})
        self.assertEqual((result["status"], result["error_code"]), ("error", "bad_params"))

    def test_unknown_status_is_bad_params(self):
        result = g.graph_search("C2", {"doc_id": "DEC_001"}, ("draft",))
        self.assertEqual(result["error_code"], "bad_params")

    def test_c1_keeps_only_linked_rows(self):
        result = self.run_search("C1", {"doc_id": "DEC_001", "req": "R06"}, [dict(r) for r in C1_ROWS])
        self.assertEqual(result["status"], "ok")
        self.assertEqual([row["other"] for row in result["rows"]], ["DEC_004"])
        self.assertEqual(result["paths"][0]["primary_hops"], 3)
        self.assertEqual({e["span_id"] for e in result["evidence"]}, {"F01", "S09", "F04", "S20", "O04", "L04"})

    def test_broken_span_goes_to_missing(self):
        restore = lambda span_id: None if span_id == "S20" else evidence(span_id)
        result = self.run_search("C1", {"doc_id": "DEC_001", "req": "R06"}, [dict(r) for r in C1_ROWS], restore)
        self.assertEqual((result["status"], result["missing"]), ("partial", ["S20"]))

    def test_no_rows_is_empty(self):
        result = self.run_search("C4", {"doc_id": "DEC_099"}, [])
        self.assertEqual(result["status"], "empty")

    def test_pending_check_hidden_in_service(self):
        rows = [{"issue": "ISS_TRANSFER", "req": "R06", "req_evidence": [["GUIDE_001", "c1", "G01"]],
                 "chk": "CHK_01", "item": "x", "check_status": "pending", "request_ids": [],
                 "check_evidence": [["GUIDE_001", "c2", "G02"]]}]
        result = self.run_search("C3", {"issue_id": "ISS_TRANSFER"}, rows)
        self.assertEqual(result["status"], "partial")
        self.assertIsNone(result["rows"][0]["item"])
        self.assertEqual(result["missing"], ["CHK_01"])
        self.assertEqual([e["span_id"] for e in result["evidence"]], ["G01"])


if __name__ == "__main__":
    unittest.main()
