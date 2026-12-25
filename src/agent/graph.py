"""② Supervisor. 질문 해석(make_plan) 뒤 ③검색·④추론검증·⑤응답생성을 차례로 부르고 종료를 정한다.

서브그래프끼리는 직접 부르지 않고, 결과는 모두 Supervisor로 돌아온다(architecture 3.5).
"""
import re
import time
import uuid
from dataclasses import dataclass
from typing import Callable, Optional

from langgraph.graph import END, START, StateGraph

from src.agent.cite_check import check_citations
from src.agent.reason import build_claims
from src.agent.state import AgentState, FinalOutput, SearchPlan, PublicResult
from src.agent.verify import verify_claims

MAX_ROUNDS = 2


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

# 검색 방식 → Langfuse 단계 이름(src/trace/langfuse_trace.py STAGES)
RETRIEVE_STAGE = {"vector": "retrieve.vector", "graph": "retrieve.graph", "hybrid": "retrieve.merge"}


@dataclass
class SupervisorServices:
    check_input: Callable          # (question) -> GuardResult
    search: Callable               # (state) -> AgentState. ③ 검색 서브그래프
    generate_answer: Callable      # (question, claims, evidence) -> Draft
    check_output: Callable         # (draft) -> GuardResult
    plan_llm: Optional[Callable] = None  # (question) -> dict. 없으면 규칙으로 해석


def default_services() -> SupervisorServices:
    """실제 함수를 붙인다. 입력·출력 검사와 생성은 성현님 모듈을 그대로 쓴다."""
    from src.agent.interpret import interpret
    from src.agent.search import build_search
    from src.guard import check_input, check_output
    from src.generation import generate_answer

    search_graph = build_search()
    return SupervisorServices(check_input=check_input, search=search_graph.invoke,
                              generate_answer=generate_answer, check_output=check_output,
                              plan_llm=interpret)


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
    if llm is not None:
        interpreted = llm(q)
        fields = {"intent", "requested_parts", "doc_id", "req", "issue_id",
                  "search_query", "alternate_query"}
        if not isinstance(interpreted, dict) or not fields <= set(interpreted) or set(interpreted) - fields - {"focus_terms", "focus_terms_unverified"}:
            raise ValueError("invalid_interpretation")
        # None도 유지한다. 기존 규칙의 다른 사건 ID를 물려받지 않는다.
        plan.update(interpreted)
        if plan["intent"] == "case_compare" and plan["doc_id"]:
            from src.agent.interpret import resolve_case_requirement
            plan["req"] = resolve_case_requirement(plan["doc_id"], plan["issue_id"], plan["req"])
            if not plan["req"]:
                plan["intent"] = "ambiguous"
    return plan


def _log(state: AgentState, rule: str, why: str, target: str) -> list[dict]:
    return list(state.get("trajectory") or []) + [
        {"stage": "supervisor", "rule": rule, "target": target,
         "reason": why, "round": len(state.get("results") or [])}]


def _emit(trace, event: dict) -> None:
    """Langfuse에 단계·결정 하나를 남긴다. trace가 없거나 기록이 실패해도 실행은 그대로 간다."""
    if trace is None:
        return
    try:
        trace.record_event(event)
    except Exception:
        pass


def _ms(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)


def _final(state: AgentState, status: str, reason: Optional[str], answer: Optional[str] = None,
           citations: Optional[list] = None) -> FinalOutput:
    verification = state.get("verification") or {}
    result = state.get("result") or {}
    claims = {c["claim_id"]: c for c in state.get("claims") or []}
    omitted = [{"claim_id": r["claim_id"], "text": (claims.get(r["claim_id"]) or {}).get("text", r.get("text", "")),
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


def build_supervisor(svc: Optional[SupervisorServices] = None, trace=None):
    """전체 그래프를 만든다. svc를 안 주면 실제 함수를 쓴다. trace를 주면 단계마다 Langfuse에 남긴다."""
    svc = svc or default_services()

    def input_guard(state: AgentState) -> dict:
        started = time.perf_counter()
        trace_id = state.get("trace_id") or uuid.uuid4().hex
        try:
            guard = svc.check_input(state["question"])
        except Exception:
            guard = {"allowed": False, "category": "guard_error"}
        if guard.get("allowed"):
            code = "ok"
        else:
            code = "guard_error" if guard.get("category") == "guard_error" else "input_blocked"
        _emit(trace, {"stage": "input_guard", "code": code, "elapsed_ms": _ms(started)})
        return {"input_guard": guard, "trace_id": trace_id, "stage": "input_guard"}

    def plan(state: AgentState) -> dict:
        try:
            p = make_plan(state, svc.plan_llm)
        except Exception:
            _emit(trace, {"rule": "S01", "target": "__end__", "reason": "system_error", "round": 0})
            return {"plan": None, "failure": "system_error", "stage": "plan",
                    "trajectory": _log(state, "S01", "system_error", "__end__")}
        if p["intent"] == "out_of_scope":
            _emit(trace, {"rule": "S01", "target": "__end__", "reason": "out_of_scope", "round": 0})
        elif p["intent"] == "ambiguous":
            _emit(trace, {"rule": "S01", "target": "__end__", "reason": "ambiguous_target", "round": 0})
        else:
            _emit(trace, {"rule": "S01", "target": "search", "reason": "initial", "round": 0})
        return {"plan": p, "task": "initial", "stage": "plan",
                "trajectory": _log(state, "S01", p["intent"],
                                   "__end__" if p["intent"] in ("out_of_scope", "ambiguous") else "search")}

    def search(state: AgentState) -> dict:
        started = time.perf_counter()
        out = svc.search(state)
        keys = ("results", "result", "plan", "trajectory", "errors")
        result = out.get("result") or {}
        stage = RETRIEVE_STAGE.get(result.get("mode"))
        if stage:
            _emit(trace, {"stage": stage, "mode": result.get("mode"),
                          "round": len(out.get("results") or state.get("results") or []),
                          "code": result.get("error_code") or result.get("status") or "ok",
                          "count": len(result.get("evidence") or []),
                          "evidence_ids": [e.get("evidence_id") for e in result.get("evidence") or []],
                          "fallback": result.get("fallback"), "elapsed_ms": _ms(started)})
        return {**{k: out[k] for k in keys if k in out}, "stage": "search"}

    def reason_verify(state: AgentState) -> dict:
        result = state["result"]
        rounds = len(state.get("results") or [])
        started = time.perf_counter()
        claims = build_claims(state["question"], result)
        _emit(trace, {"stage": "reason", "round": rounds, "code": "ok", "count": len(claims),
                      "elapsed_ms": _ms(started)})
        started = time.perf_counter()
        verification = verify_claims(state["question"], claims, result, rounds,
                                     target_req=(state.get("plan") or {}).get("req"),
                                     plan=state.get("plan"))
        if verification["next_action"] == "research":
            p = state.get("plan") or {}
            norm = lambda q: " ".join((q or "").split()).casefold()
            used = {norm(p.get("search_query"))} | {norm(t.get("query")) for t in state.get("trajectory") or []}
            alt = norm(p.get("alternate_query"))
            if not alt or alt in used:
                verification["next_action"] = "answer" if verification["allowed_claims"] else "hold"
        by_id = {c["claim_id"]: c for c in claims}
        accepted = [e for c in verification.get("allowed_claims") or [] for e in c.get("evidence_ids") or []]
        rejected = [e for r in verification.get("rejected") or []
                    for e in (by_id.get(r.get("claim_id")) or {}).get("evidence_ids") or []]
        _emit(trace, {"stage": "verify", "round": rounds, "code": verification.get("status"),
                      "accepted_evidence_ids": accepted, "rejected_evidence_ids": rejected,
                      "elapsed_ms": _ms(started)})
        # after_verify와 같은 기준으로 다음 단계를 결정 기록에 남긴다.
        if verification["next_action"] == "research" and rounds < MAX_ROUNDS:
            target, why = "search", "supplement"
        elif verification["allowed_claims"]:
            target, why = "response", verification.get("status")
        else:
            target, why = "__end__", verification.get("status")
        _emit(trace, {"rule": "S07", "target": target, "reason": why, "round": rounds})
        return {"claims": claims, "verification": verification, "stage": "verify",
                "trajectory": _log(state, "S07", why, target)}

    def generate(state: AgentState) -> dict:
        v = state["verification"]
        claims = v["allowed_claims"] + v.get("related_claims", [])
        evidence = state["result"]["evidence"]
        attempts, draft = 1, None  # generate_answer 안에서 이미 1회 재시도함(최초+1회) → 여기선 한 번만 부름
        started = time.perf_counter()
        failure = "system_error"
        try:
            draft = svc.generate_answer(state["question"], claims, evidence)
        except Exception as exc:
            if str(exc) in ("insufficient_evidence", "no_supported_claims"):
                failure = "insufficient_evidence"
            draft = None
        _emit(trace, {"stage": "generate", "attempts": attempts,
                      "code": "ok" if draft is not None else "generation_failed", "elapsed_ms": _ms(started)})
        if draft is None:
            return {"attempts": attempts, "draft": None, "failure": failure, "stage": "generate"}
        started = time.perf_counter()
        cite = check_citations(draft, claims, evidence)
        _emit(trace, {"stage": "cite_check", "code": "ok" if cite["passed"] else "citation_failed",
                      "elapsed_ms": _ms(started)})
        if not cite["passed"]:
            return {"attempts": attempts, "draft": None, "cite_check": cite,
                    "failure": "citation_failed", "stage": "cite_check"}
        started = time.perf_counter()
        try:
            guard = svc.check_output(draft)
        except Exception:
            guard = {"allowed": False, "category": "guard_error"}
        if guard.get("allowed"):
            code = "ok"
        else:
            code = "guard_error" if guard.get("category") == "guard_error" else "output_blocked"
        _emit(trace, {"stage": "output_guard", "code": code, "elapsed_ms": _ms(started)})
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
            numbers = {e: i for i, e in enumerate(ids, 1)}
            rendered = []
            for sentence in state["draft"]["sentences"]:
                sentence_ids = list(dict.fromkeys(e for cid in sentence["claim_ids"]
                                                   for e in claims[cid]["evidence_ids"]))
                markers = "".join(f"[{numbers[e]}]" for e in sentence_ids)
                rendered.append(f"{sentence['text']} {markers}".rstrip())
            answer = " ".join(rendered)
            out = _final(state, "answered" if v.get("status") == "sufficient" else "partial", None,
                         answer, citations)
        else:
            reason = "conflicting_evidence" if v.get("status") == "conflict" else "insufficient_evidence"
            out = _final(state, "hold", reason)
        _emit(trace, {"rule": "S13", "target": "__end__", "reason": out["reason"] or out["status"],
                      "round": out["rounds"]})
        return {"output": out, "stage": "finish", "trajectory": _log(state, "S13", out["reason"] or out["status"], "__end__")}

    def after_guard(state: AgentState) -> str:
        return "plan" if (state.get("input_guard") or {}).get("allowed") else "finish"

    def after_plan(state: AgentState) -> str:
        if state.get("failure"):
            return "finish"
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
        return "verify" if result else "finish"

    def to_fallback(state: AgentState) -> dict:
        _emit(trace, {"rule": "S04", "target": "search", "reason": "fallback", "round": 1,
                      "fallback": "graph→vector"})
        return {"task": "fallback", "trajectory": _log(state, "S04", "fallback", "search")}

    def after_verify(state: AgentState) -> str:
        v = state["verification"]
        if v["next_action"] == "research" and len(state.get("results") or []) < MAX_ROUNDS:
            return "supplement"
        return "generate" if v["allowed_claims"] else "finish"

    def to_supplement(state: AgentState) -> dict:
        return {"task": "supplement", "trajectory": _log(state, "S08", "supplement", "search")}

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


def run(question: str, svc: Optional[SupervisorServices] = None, question_id: Optional[str] = None) -> PublicResult:
    """질문 하나를 실행해 FinalOutput과 공개 결정 기록을 반환한다. Langfuse에 실행을 기록한다."""
    trace = None
    try:
        from src.trace.langfuse_trace import TraceRecorder
        trace = TraceRecorder(question_id=question_id)
    except Exception:
        trace = None
    state: AgentState = {"question": question, "question_id": question_id, "trajectory": [],
                         "results": [], "claims": [], "attempts": 0, "errors": [],
                         "trace_id": trace.trace_id if trace is not None else None}
    output = None
    try:
        final_state = build_supervisor(svc, trace).invoke(state)
        output = final_state["output"]
        trajectory = [{k: event[k] for k in ("rule", "target", "reason", "round")}
                      for event in final_state.get("trajectory") or []
                      if event.get("rule") and event.get("target") in ("search", "assessment", "response", "__end__")]
        return {"output": output, "trajectory": trajectory}
    finally:
        if trace is not None:
            try:
                if output is None:
                    trace.close("system_error")
                else:
                    trace.close(output["status"], reason=output.get("reason"), rounds=output.get("rounds"))
            except Exception:
                pass