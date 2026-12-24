"""③ 검색 서브그래프. architecture 4.1~4.3, interface_spec 2절을 따른다.

Supervisor가 state["task"]에 검색 목적을 넣고 부른다.
  "initial"    최초 검색: 질문 유형에 맞는 방식(그래프 C1·C2·C4 / C3+벡터 / 벡터)
  "fallback"   벡터 전환: 첫 그래프 검색이 0건이거나 query_error일 때 기본 질의로 벡터 검색
  "supplement" 보완 검색: 대체 질의로 벡터 검색한 뒤 앞 회차 근거에 붙임
흐름은 choose(방식 고르기) → run(검색 실행) 두 단계다. 질문당 검색은 최대 2회차다.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Optional

from langgraph.graph import END, START, StateGraph

from src.agent.state import AgentState
from src.retrieval.merge import merge_results, merge_rounds

MAX_ROUNDS = 2
# 질문 유형 → (그래프 쿼리, 필요한 값)
GRAPH_INTENTS = {
    "case_compare": ("C1", ("doc_id", "req")),
    "case_check": ("C2", ("doc_id",)),
    "case_outcome": ("C4", ("doc_id",)),
}
NO_FALLBACK = ("db_unavailable", "bad_params")  # 이 오류면 벡터로 바꾸지 않는다


@dataclass
class SearchServices:
    """검색 함수 묶음. 시험할 때는 가짜 함수를 넣어 Neo4j 없이 돌린다."""

    vector_search: Callable[..., dict]
    graph_search: Callable[..., dict]


def default_services() -> SearchServices:
    """실제 검색 함수를 묶는다(성현님 vector.py, 언니 graph.py)."""
    from src.retrieval.graph import graph_search
    from src.retrieval.vector import vector_search

    return SearchServices(vector_search=vector_search, graph_search=graph_search)


def _norm(text: Optional[str]) -> str:
    """공백을 하나로 줄이고 소문자로 바꿔 같은 질의인지 비교한다."""
    return " ".join((text or "").split()).lower()


def _used_queries(state: AgentState) -> set:
    return {_norm(t.get("query")) for t in state.get("trajectory") or []
            if t.get("stage") == "retrieve" and t.get("query")}


def _strategy(state: AgentState) -> dict:
    """검색 목적과 지난 회차를 보고 이번에 할 일을 정한다. 아무것도 실행하지 않는다.

    돌려주는 값: {"run": bool, "mode", "template", "params", "query", "reason"}
    """
    task = state.get("task") or "initial"
    plan = state.get("plan") or {}
    results = state.get("results") or []

    if len(results) >= MAX_ROUNDS:
        return {"run": False, "reason": "검색 2회차를 다 씀"}

    if task == "initial":
        if results:
            return {"run": False, "reason": "최초 검색은 이미 했음"}
        intent = plan.get("intent")
        if intent in GRAPH_INTENTS:
            template, keys = GRAPH_INTENTS[intent]
            params = {k: plan.get(k) for k in keys}
            if all(params.values()):
                return {"run": True, "mode": "graph", "template": template,
                        "params": params, "query": None,
                        "reason": f"{intent}: 그래프 {template}"}
            # 등록되지 않은 대상은 잘못된 그래프 인자로 조회하지 않는다.
            # 원래 질문 의도는 보존하고 벡터 근거를 검증 단계에서 판정한다.
        if intent == "guide" and plan.get("issue_id"):
            return {"run": True, "mode": "hybrid", "template": "C3",
                    "params": {"issue_id": plan["issue_id"]}, "query": plan.get("search_query"),
                    "reason": "도입 전 점검: C3+벡터 결합"}
        return {"run": True, "mode": "vector", "template": None, "params": None,
                "query": plan.get("search_query"), "reason": f"{intent}: 벡터"}

    if task == "fallback":
        if len(results) != 1:
            return {"run": False, "reason": "전환은 첫 회차 뒤에만 함"}
        first = results[0]
        if first["mode"] != "graph":
            return {"run": False, "reason": "그래프 단독 검색이 아니라 전환 안 함"}
        if first.get("error_code") in NO_FALLBACK:
            return {"run": False, "reason": f"{first['error_code']}: 벡터로 전환 안 함"}
        if first["status"] != "empty" and first.get("error_code") != "query_error":
            return {"run": False, "reason": "그래프 결과가 있어 전환 안 함"}
        query = plan.get("search_query")
        if _norm(query) in _used_queries(state):
            return {"run": False, "reason": "같은 질의를 이미 썼음"}
        return {"run": True, "mode": "vector", "template": None, "params": None,
                "query": query, "reason": "그래프 0건·쿼리 오류: 벡터 전환"}

    if task == "supplement":
        if len(results) != 1:
            return {"run": False, "reason": "보완은 첫 회차만 쓴 뒤에만 함"}
        query = plan.get("alternate_query")
        used = _used_queries(state) | {_norm(plan.get("search_query"))}
        if not query or _norm(query) in used:
            return {"run": False, "reason": "대체 질의가 없거나 이미 쓴 질의"}
        return {"run": True, "mode": "vector", "template": None, "params": None,
                "query": query, "reason": "누락 보완: 대체 질의로 벡터"}

    return {"run": False, "reason": f"모르는 검색 목적: {task}"}


def build_search(svc: Optional[SearchServices] = None):
    """③ 검색 서브그래프를 만든다. svc를 안 주면 실제 검색 함수를 쓴다."""
    svc = svc or default_services()

    def choose(state: AgentState) -> dict:
        decision = _strategy(state)
        plan = dict(state.get("plan") or {})
        plan["reason"] = decision["reason"]
        if decision["run"]:
            plan["mode"] = decision["mode"]
            plan["template"] = decision["template"]
        plan["round"] = len(state.get("results") or []) + (1 if decision["run"] else 0)
        return {"plan": plan, "stage": "search_choose"}

    def run(state: AgentState) -> dict:
        decision = _strategy(state)  # choose와 같은 판단을 다시 계산(상태에 칸을 늘리지 않으려고)
        task = state.get("task") or "initial"
        results = list(state.get("results") or [])
        trajectory = list(state.get("trajectory") or [])
        step = {"stage": "retrieve", "task": task, "round": len(results) + 1,
                "mode": decision.get("mode"), "template": decision.get("template"),
                "query": decision.get("query"), "reason": decision["reason"]}

        if not decision["run"]:
            step["skipped"] = True
            return {"trajectory": trajectory + [step], "stage": "search"}

        try:
            if decision["mode"] == "graph":
                new = svc.graph_search(decision["template"], decision["params"])
            elif decision["mode"] == "hybrid":
                graph = svc.graph_search(decision["template"], decision["params"])
                vector = svc.vector_search(decision["query"])
                new = merge_results(vector, graph)
            else:
                new = svc.vector_search(decision["query"])
        except Exception as exc:  # 결과 반환 전 예외: 회차를 남기지 않고 보류(4.2)
            step["error"] = repr(exc)
            return {"trajectory": trajectory + [step], "stage": "search",
                    "failure": "system_error",
                    "errors": list(state.get("errors") or []) + [f"search: {exc!r}"]}

        if task == "fallback":
            new = {**new, "fallback": "graph→vector"}
        step["status"] = new["status"]
        current = merge_rounds(state["result"], new) if task == "supplement" else new
        return {"results": results + [new], "result": current,
                "trajectory": trajectory + [step], "stage": "search"}

    g = StateGraph(AgentState)
    g.add_node("choose", choose)
    g.add_node("run", run)
    g.add_edge(START, "choose")
    g.add_edge("choose", "run")
    g.add_edge("run", END)
    return g.compile()