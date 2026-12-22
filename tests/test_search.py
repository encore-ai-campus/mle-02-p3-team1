"""③ 검색 서브그래프(search.py)와 결합(merge.py) 시험. 가짜 검색 함수로 Neo4j 없이 돌린다."""

import unittest

from src.agent.search import SearchServices, build_search
from src.retrieval.merge import merge_results, merge_rounds


def ev(eid, doc="DEC_001", start=0, end=10, retriever="graph", score=None):
    """근거 하나를 만든다."""
    return {"evidence_id": eid, "span_id": eid if retriever == "graph" else None, "doc_id": doc,
            "title": "", "url": "", "chunk_ids": [], "start": start, "end": end, "source_hash": "",
            "quote": "", "page": None, "role": None, "retriever": retriever, "score": score,
            "path_ids": []}


def res(status="ok", mode="graph", evidence=(), error_code=None, missing=()):
    """검색 결과 하나를 만든다."""
    return {"status": status, "mode": mode, "template": "C1" if mode == "graph" else None,
            "rows": [], "evidence": list(evidence), "paths": [], "missing": list(missing),
            "fallback": None, "error_code": error_code, "truncated": False, "elapsed_ms": 1}


class Fake:
    """가짜 검색 함수. 무엇으로 불렸는지 calls에 남긴다."""

    def __init__(self, graph=None, vector=None, boom=False):
        self.graph, self.vector, self.boom, self.calls = graph, vector, boom, []

    def graph_search(self, template, params):
        self.calls.append(("graph", template, params))
        if self.boom:
            raise RuntimeError("연결 끊김")
        return self.graph

    def vector_search(self, query):
        self.calls.append(("vector", query))
        return self.vector


def state(intent="case_compare", task="initial", results=None, result=None, trajectory=None, **plan):
    """서브그래프에 넣을 상태를 만든다."""
    base = {"intent": intent, "requested_parts": [], "mode": None, "template": None,
            "doc_id": "DEC_001", "req": "R06", "issue_id": None, "search_query": "국외이전 과징금",
            "alternate_query": "국외 이전 처분 사례", "round": 1, "reason": "initial"}
    base.update(plan)
    return {"question": "질문", "plan": base, "task": task, "results": results or [],
            "result": result, "trajectory": trajectory or [], "errors": []}


def run(fake, st):
    return build_search(SearchServices(vector_search=fake.vector_search,
                                       graph_search=fake.graph_search)).invoke(st)


class TestSearch(unittest.TestCase):
    def test_initial_c1(self):
        """사례 비교 질문은 그래프 C1을 doc_id·req로 부른다."""
        fake = Fake(graph=res(evidence=[ev("S1")]))
        out = run(fake, state())
        self.assertEqual(fake.calls, [("graph", "C1", {"doc_id": "DEC_001", "req": "R06"})])
        self.assertEqual(len(out["results"]), 1)
        self.assertEqual(out["result"]["status"], "ok")

    def test_initial_c3_hybrid(self):
        """도입 전 점검 질문은 C3와 벡터를 한 회차로 결합한다."""
        fake = Fake(graph=res(evidence=[ev("S1")]),
                    vector=res(mode="vector", evidence=[ev("CH1", start=50, end=60, retriever="vector", score=0.7)]))
        out = run(fake, state(intent="guide", issue_id="ISS_TRANSFER"))
        self.assertEqual([c[0] for c in fake.calls], ["graph", "vector"])
        self.assertEqual(len(out["results"]), 1)
        self.assertEqual(out["result"]["mode"], "hybrid")

    def test_fallback_after_empty(self):
        """첫 그래프 검색이 0건이면 기본 질의로 벡터 전환, 회차는 따로 2개."""
        first = res(status="empty")
        fake = Fake(vector=res(mode="vector", evidence=[ev("CH1", retriever="vector", score=0.6)]))
        out = run(fake, state(task="fallback", results=[first], result=first))
        self.assertEqual(fake.calls, [("vector", "국외이전 과징금")])
        self.assertEqual(len(out["results"]), 2)
        self.assertEqual(out["result"]["fallback"], "graph→vector")

    def test_no_fallback_on_db_down(self):
        """Neo4j 장애(db_unavailable)면 벡터로 바꾸지 않는다."""
        first = res(status="error", error_code="db_unavailable")
        fake = Fake()
        out = run(fake, state(task="fallback", results=[first], result=first))
        self.assertEqual(fake.calls, [])
        self.assertEqual(len(out["results"]), 1)
        self.assertTrue(out["trajectory"][-1]["skipped"])

    def test_supplement_appends(self):
        """보완 검색은 대체 질의로 벡터를 부르고, 앞 근거 뒤에 새 근거를 붙인다."""
        first = res(evidence=[ev("S1")], missing=["S2"])
        fake = Fake(vector=res(mode="vector", evidence=[ev("CH9", start=90, end=99, retriever="vector", score=0.5)]))
        out = run(fake, state(task="supplement", results=[first], result=first))
        self.assertEqual(fake.calls, [("vector", "국외 이전 처분 사례")])
        self.assertEqual([e["evidence_id"] for e in out["result"]["evidence"]], ["S1", "CH9"])

    def test_supplement_same_query_skipped(self):
        """대체 질의가 기본 질의와 같으면(공백·대소문자 무시) 보완하지 않는다."""
        first = res(evidence=[ev("S1")])
        fake = Fake()
        out = run(fake, state(task="supplement", results=[first], result=first,
                              alternate_query="  국외이전   과징금 "))
        self.assertEqual(fake.calls, [])
        self.assertEqual(len(out["results"]), 1)

    def test_third_round_blocked(self):
        """검색은 질문당 2회차까지만."""
        fake = Fake()
        two = [res(status="empty"), res(mode="vector", status="empty")]
        out = run(fake, state(task="supplement", results=two, result=two[1]))
        self.assertEqual(fake.calls, [])
        self.assertEqual(len(out["results"]), 2)

    def test_exception_no_round(self):
        """결과 반환 전 예외면 회차를 남기지 않고 system_error로 보류."""
        fake = Fake(boom=True)
        out = run(fake, state())
        self.assertEqual(out["results"], [])
        self.assertEqual(out["failure"], "system_error")


class TestMerge(unittest.TestCase):
    def test_dedupe_same_span(self):
        """그래프·벡터가 같은 문서·구간을 가져오면 하나로 합친다. 그래프가 앞."""
        g = res(evidence=[ev("S1", start=0, end=10)])
        v = res(mode="vector", evidence=[ev("CH1", start=0, end=10, retriever="vector", score=0.9),
                                         ev("CH2", start=20, end=30, retriever="vector", score=0.8)])
        out = merge_results(v, g)
        self.assertEqual([e["evidence_id"] for e in out["evidence"]], ["S1", "CH2"])
        self.assertEqual(out["status"], "ok")

    def test_one_side_failed(self):
        """한쪽만 성공하면 partial, 둘 다 실패하면 error."""
        ok = res(mode="vector", evidence=[ev("CH1", retriever="vector", score=0.5)])
        bad = res(status="error", error_code="query_error")
        self.assertEqual(merge_results(ok, bad)["status"], "partial")
        self.assertEqual(merge_results(res(mode="vector", status="error"), bad)["status"], "error")

    def test_cut_at_ten(self):
        """근거는 최대 10건, 넘치면 truncated."""
        g = res(evidence=[ev(f"S{i}", start=i * 10, end=i * 10 + 5) for i in range(12)])
        out = merge_results(res(mode="vector", status="empty"), g)
        self.assertEqual(len(out["evidence"]), 10)
        self.assertTrue(out["truncated"])

    def test_rounds_keep_old_on_empty(self):
        """보완 검색이 0건이면 앞서 확보한 근거를 그대로 쓴다."""
        first = res(evidence=[ev("S1")], missing=["S2"])
        out = merge_rounds(first, res(mode="vector", status="empty"))
        self.assertEqual([e["evidence_id"] for e in out["evidence"]], ["S1"])
        self.assertEqual(out["missing"], ["S2"])


if __name__ == "__main__":
    unittest.main()