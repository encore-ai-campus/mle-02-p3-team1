"""② Supervisor. 질문 해석(make_plan) 뒤 ③검색·④추론검증·⑤응답생성을 차례로 부르고 종료를 정한다.

서브그래프끼리는 직접 부르지 않고, 결과는 모두 Supervisor로 돌아온다(architecture 3.5).
"""
import re
import uuid
from dataclasses import dataclass
from typing import Callable, Optional

from langgraph.graph import END, START, StateGraph

from src.agent.cite_check import check_citations
from src.agent.reason import build_claims
from src.agent.state import AgentState, FinalOutput, SearchPlan
from src.agent.verify import verify_claims

MAX_ROUNDS = 2
MAX_ATTEMPTS = 2

MESSAGES = {
    "input_blocked": "이 서비스에서 답할 수 없는 요청입니다.",
    "out_of_scope": "위법 여부나 예상 과징금은 판단하지 않습니다. 확인된 사례와 점검 항목은 안내할 수 있습니다.",
    "ambiguous_target": "어떤 사건이나 서비스를 말하는지 알려 주세요.",
    "insufficient_evidence": "수집된 자료에서 답할 근거를 찾지 못해 답변을 보류합니다.",
    "conflicting_evidence": "자료끼리 내용이 달라 아래 항목은 확인하지 못했습니다.",
    "citation_failed": "답변을 원문과 확인하지 못해 표시하지 않습니다.",
    "output_blocked": "답변을 원문과 확인하지 못해 표시하지 않습니다.",
    "system_error": "처리 중 오류가 발생해 답변을 보류합니다.",
}

# 질문 속 서비스 이름 → 결정문 ID(원장 기준, 시연·평가 질문에 나오는 것만)
DOC_NAMES = {"딥시크": "DEC_001", "틱톡": "DEC_003", "테무": "DEC_004",
             "알리": "DEC_005", "이루다": "DEC_021"}
OUT_OF_SCOPE = ("예상 과징금", "위법인지", "받을 과징금", "계산해", "확정해")


@dataclass
class SupervisorServices:
    check_input: Callable          # (question) -> GuardResult
    search: Callable               # (state) -> AgentState. ③ 검색 서브그래프
    generate_answer: Callable      # (question, claims, evidence) -> Draft
    check_output: Callable         # (draft) -> GuardResult
    plan_llm: Optional[Callable] = None  # (question) -> dict. 없으면 규칙으로 해석


def default_services() -> SupervisorServices:
    """실제 함수를 붙인다. 입력·출력 검사와 생성은 성현님 모듈을 그대로 쓴다."""
    from src.agent.search import build_search
    from src.guard import check_input, check_output
    from src.generation import generate_answer

    search_graph = build_search()
    return SupervisorServices(check_input=check_input, search=search_graph.invoke,
                              generate_answer=generate_answer, check_output=check_output)


def make_plan(state: AgentState, llm: Optional[Callable] = None) -> SearchPlan:
    """질문 의도·요청 항목·대상·질의를 정한다. llm이 있으면 그 결과로 빈칸을 덮는다."""
    q = state["question"]
    doc_id = next((d for name, d in DOC_NAMES.items() if name in q), None)
    req = "R06" if "국외" in q else ("R11" if ("학습" in q or "목적 외" in q) else None)
    if any(w in q for w in OUT_OF_SCOPE):
        intent = "out_of_scope"
    elif doc_id and ("처럼" in q or "같은" in q or "사례" in q):
        intent = "case_compare"
    elif doc_id:
        intent = "case_outcome"
    else:
        intent = "general"
    parts = [p for p, words in (("amount", ("얼마", "금액", "과징금")),
                                ("outcome", ("부과", "처분", "조치")),
                                ("finding", ("지적", "위반"))) if any(w in q for w in words)]
    plan: SearchPlan = {"intent": intent, "requested_parts": parts, "mode": None, "template": None,
                        "doc_id": doc_id, "req": req, "issue_id": None, "search_query": q,
                        "alternate_query": None, "round": 1, "reason": "initial"}
    if llm:
        plan.update({k: v for k, v in (llm(q) or {}).items() if k in plan and v is not None})
    return plan


def _log(state: AgentState, rule: str, why: str) -> list[dict]:
    return list(state.get("trajectory") or []) + [
        {"stage": "supervisor", "rule": rule, "reason": why, "round": len(state.get("results") or [])}]


def _final(state: AgentState, status: str, reason: Optional[str], answer: Optional[str] = None,
           citations: Optional[list] = None) -> FinalOutput:
    verification = state.get("verification") or {}
    result = state.get("result") or {}
    claims = {c["claim_id"]: c for c in state.get("claims") or []}
    omitted = [{"claim_id": r["claim_id"], "text": (claims.get(r["claim_id"]) or {}).get("text", ""),
                "reason": r["reason"],
                "evidence_ids": (claims.get(r["claim_id"]) or {}).get("evidence_ids", [])}
               for r in verification.get("rejected") or []] if status in ("partial", "hold") else []
    shown = status in ("answered", "partial")
    return {"status": status, "answer": answer if shown else None,
            "message": MESSAGES.get(reason, "") if reason else "",
            "verified_claims": verification.get("allowed_claims", []) if shown else [],
            "citations": citations or [] if shown else [],
            "paths": result.get("paths", []) if shown else [],
            "omitted_claims": omitted,
            "related_claims": verification.get("related_claims", []) if shown else [],
            "reason": reason, "mode": result.get("mode"), "fallback": result.get("fallback"),
            "rounds": len(state.get("results") or []), "trace_id": state.get("trace_id")}


def build_supervisor(svc: Optional[SupervisorServices] = None):
    """전체 그래프를 만든다. svc를 안 주면 실제 함수를 쓴다."""
    svc = svc or default_services()

    def input_guard(state: AgentState) -> dict:
        trace_id = state.get("trace_id") or f"trace-{uuid.uuid4().hex[:12]}"
        try:
            guard = svc.check_input(state["question"])
        except Exception:
            guard = {"allowed": False, "category": "guard_error"}
        return {"input_guard": guard, "trace_id": trace_id, "stage": "input_guard"}

    def plan(state: AgentState) -> dict:
        p = make_plan(state, svc.plan_llm)
        return {"plan": p, "task": "initial", "stage": "plan",
                "trajectory": _log(state, "S01", f"intent={p['intent']}")}

    def search(state: AgentState) -> dict:
        out = svc.search(state)
        keys = ("results", "result", "plan", "trajectory", "errors")
        return {**{k: out[k] for k in keys if k in out}, "stage": "search"}

    def reason_verify(state: AgentState) -> dict:
        result = state["result"]
        claims = build_claims(state["question"], result)
        verification = verify_claims(state["question"], claims, result, len(state.get("results") or []),
                                     target_req=(state.get("plan") or {}).get("req"))
        return {"claims": claims, "verification": verification, "stage": "verify",
                "trajectory": _log(state, "S07", f"{verification['status']}→{verification['next_action']}")}

    def generate(state: AgentState) -> dict:
        v = state["verification"]
        claims = v["allowed_claims"] + v.get("related_claims", [])
        evidence = state["result"]["evidence"]
        attempts, draft = 0, None
        while attempts < MAX_ATTEMPTS and draft is None:
            attempts += 1
            try:
                draft = svc.generate_answer(state["question"], claims, evidence)
            except Exception:
                draft = None
        if draft is None:
            return {"attempts": attempts, "draft": None, "failure": "system_error", "stage": "generate"}
        cite = check_citations(draft, claims, evidence)
        if not cite["passed"]:
            return {"attempts": attempts, "draft": None, "cite_check": cite,
                    "failure": "citation_failed", "stage": "cite_check"}
        try:
            guard = svc.check_output(draft)
        except Exception:
            guard = {"allowed": False, "category": "guard_error"}
        if not guard.get("allowed"):
            return {"attempts": attempts, "draft": None, "cite_check": cite, "output_guard": guard,
                    "failure": "output_blocked" if guard.get("category") != "guard_error" else "system_error",
                    "stage": "output_guard"}
        return {"attempts": attempts, "draft": draft, "cite_check": cite, "output_guard": guard,
                "failure": None, "stage": "output_guard"}

    def finish(state: AgentState) -> dict:
        guard = state.get("input_guard") or {}
        p = state.get("plan") or {}
        v = state.get("verification") or {}
        if not guard.get("allowed"):
            out = _final(state, "hold", "system_error") if guard.get("category") == "guard_error" \
                else _final(state, "refused", "input_blocked")
        elif p.get("intent") == "out_of_scope":
            out = _final(state, "hold", "out_of_scope")
        elif p.get("intent") == "ambiguous":
            out = _final(state, "clarify", "ambiguous_target")
        elif state.get("errors") or (state.get("result") or {}).get("error_code") in ("db_unavailable", "bad_params"):
            out = _final(state, "hold", "system_error")
        elif state.get("failure"):
            out = _final(state, "hold", state["failure"])
        elif state.get("draft"):
            evidence = {e["evidence_id"]: e for e in state["result"]["evidence"]}
            ids = []
            for s in state["draft"]["sentences"]:
                claims = {c["claim_id"]: c for c in v["allowed_claims"] + v.get("related_claims", [])}
                for cid in s["claim_ids"]:
                    ids += [e for e in claims[cid]["evidence_ids"] if e not in ids]
            citations = [{"no": n, "evidence_id": e, "doc_id": evidence[e]["doc_id"], "title": evidence[e]["title"],
                          "url": evidence[e]["url"], "quote": evidence[e]["quote"], "page": evidence[e]["page"]}
                         for n, e in enumerate(ids, 1)]
            answer = " ".join(s["text"] for s in state["draft"]["sentences"])
            out = _final(state, "answered" if v.get("status") == "sufficient" else "partial", None,
                         answer, citations)
        else:
            reason = "conflicting_evidence" if v.get("status") == "conflict" else "insufficient_evidence"
            out = _final(state, "hold", reason)
        return {"output": out, "stage": "finish", "trajectory": _log(state, "S13", out["status"])}

    def after_guard(state: AgentState) -> str:
        return "plan" if (state.get("input_guard") or {}).get("allowed") else "finish"

    def after_plan(state: AgentState) -> str:
        return "finish" if state["plan"]["intent"] in ("out_of_scope", "ambiguous") else "search"

    def after_search(state: AgentState) -> str:
        result = state.get("result") or {}
        if state.get("errors") or result.get("error_code") in ("db_unavailable", "bad_params"):
            return "finish"
        rounds = len(state.get("results") or [])
        first_graph_failed = (rounds == 1 and result.get("mode") == "graph"
                              and (result.get("status") == "empty" or result.get("error_code") == "query_error"))
        if first_graph_failed and state.get("task") == "initial":
            return "fallback"
        return "verify" if result.get("evidence") else "finish"

    def to_fallback(state: AgentState) -> dict:
        return {"task": "fallback", "trajectory": _log(state, "S04", "첫 그래프 0건·쿼리 오류→벡터 전환")}

    def after_verify(state: AgentState) -> str:
        v = state["verification"]
        if v["next_action"] == "research" and len(state.get("results") or []) < MAX_ROUNDS:
            return "supplement"
        return "generate" if v["allowed_claims"] else "finish"

    def to_supplement(state: AgentState) -> dict:
        return {"task": "supplement", "trajectory": _log(state, "S08", "누락 보완 검색")}

    g = StateGraph(AgentState)
    for name, fn in (("input_guard", input_guard), ("plan", plan), ("search", search),
                     ("fallback", to_fallback), ("verify", reason_verify), ("supplement", to_supplement),
                     ("generate", generate), ("finish", finish)):
        g.add_node(name, fn)
    g.add_edge(START, "input_guard")
    g.add_conditional_edges("input_guard", after_guard, ["plan", "finish"])
    g.add_conditional_edges("plan", after_plan, ["search", "finish"])
    g.add_conditional_edges("search", after_search, ["fallback", "verify", "finish"])
    g.add_edge("fallback", "search")
    g.add_conditional_edges("verify", after_verify, ["supplement", "generate", "finish"])
    g.add_edge("supplement", "search")
    g.add_edge("generate", "finish")
    g.add_edge("finish", END)
    return g.compile()


def run(question: str, svc: Optional[SupervisorServices] = None, question_id: Optional[str] = None) -> FinalOutput:
    """질문 하나를 처음부터 끝까지 돌려 FinalOutput을 돌려준다."""
    state: AgentState = {"question": question, "question_id": question_id, "trajectory": [],
                         "results": [], "claims": [], "attempts": 0, "errors": []}
    return build_supervisor(svc).invoke(state)["output"]