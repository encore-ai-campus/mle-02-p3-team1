"""Streamlit과 팀 Supervisor 사이의 어댑터 (외부 호출은 지정된 runner만)."""
from __future__ import annotations

import importlib
import re
import uuid
from collections.abc import Mapping
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

if TYPE_CHECKING:
    from src.agent.state import FinalOutput, Request, PublicResult

REASONS = {
    "input_blocked": "이 서비스에서 답할 수 없는 요청입니다.",
    "out_of_scope": "위법 여부나 예상 과징금은 판단하지 않습니다. 확인된 사례와 점검 항목은 안내할 수 있습니다.",
    "ambiguous_target": "어떤 사건이나 서비스를 말하는지 알려 주세요.",
    "multiple_intents": "여러 질문 중 어떤 질문부터 확인할지 알려 주세요.",
    "insufficient_evidence": "수집된 자료에서 답할 근거를 찾지 못해 답변을 보류합니다.",
    "conflicting_evidence": "자료끼리 내용이 달라 답변을 보류합니다.",
    "citation_failed": "답변을 원문과 확인하지 못해 표시하지 않습니다.",
    "output_blocked": "답변을 원문과 확인하지 못해 표시하지 않습니다.",
    "system_error": "처리 중 오류가 발생해 답변을 보류합니다.",
}
STATUSES = {
    "answered": "답변 완료", "partial": "부분 답변",
    "clarify": "추가 확인 필요", "hold": "답변 보류", "refused": "요청 차단",
}
MODES = {"vector": "벡터 검색", "graph": "그래프 검색", "hybrid": "하이브리드 검색"}
FALLBACK = re.compile(r"(?:vector|graph|hybrid)\s*(?:→|->)\s*(?:vector|graph|hybrid)")
TRACE_ID = re.compile(r"[0-9a-f]{32}", re.ASCII)
RULES = frozenset(f"S{i:02d}" for i in range(1, 14))
TARGETS = frozenset({"search", "assessment", "response", "__end__"})
DECISION_REASONS = frozenset(REASONS) | frozenset({
    "ok", "error", "empty", "partial", "sufficient", "insufficient", "conflict",
    "initial", "fallback", "supplement", "answered", "hold", "refused", "clarify",
    "db_unavailable", "query_error", "bad_params", "guard_error", "generation_failed",
    "supported", "passed", "blocked", "graph→vector", "unknown",
    "off_topic", "personal_info", "unsafe", "ungrounded", "unchecked",
})
MAX_QUESTION_LENGTH = 2000
ID = re.compile(r"[A-Za-z0-9_\-:.]{1,100}", re.ASCII)


def blank_output(status="hold", reason="system_error") -> FinalOutput:
    return {
        "status": status, "answer": None, "message": REASONS[reason],
        "verified_claims": [], "citations": [], "paths": [], "omitted_claims": [],
        "reason": reason, "mode": None, "fallback": None, "rounds": 0,
        "trace_id": None,
    }


def safe_url(value):
    if not isinstance(value, str) or any(c.isspace() for c in value):
        return None
    try:
        parsed = urlsplit(value)
        if (parsed.scheme in ("https", "http") and parsed.hostname
                and not parsed.username and not parsed.password):
            return value
    except ValueError:
        pass
    return None


def path_text(path):
    """Path의 노드, 관계 및 방향을 그대로 표시. 역방향 관계는 왼쪽 화살표."""
    if not isinstance(path, Mapping):
        return None
    nodes, rels, dirs = (path.get(k) for k in ("node_ids", "relationship_types", "directions"))
    if not all(isinstance(x, list) for x in (nodes, rels, dirs)):
        return None
    if not nodes or len(nodes) != len(rels) + 1 or len(rels) != len(dirs):
        return None
    if not all(isinstance(x, str) and ID.fullmatch(x) for x in nodes + rels):
        return None
    if not all(d in ("in", "out") for d in dirs):
        return None
    if type(path.get("primary_hops")) is not int or path["primary_hops"] != len(rels):
        return None
    output = f"<{nodes[0]}>"
    for rel, direction, node in zip(rels, dirs, nodes[1:]):
        edge = f" —({rel})→ " if direction == "out" else f" ←({rel})— "
        output += edge + f"<{node}>"
    return output


def normalize_output(raw):
    """FinalOutput 구조 확인 및 화면용 필드 제한. 검증/가드레일을 대체하지 않음."""
    if not isinstance(raw, Mapping):
        return blank_output()
    status = raw.get("status")
    if not isinstance(status, str) or status not in STATUSES:
        return blank_output()
    raw_reason = raw.get("reason")
    reason = raw_reason if isinstance(raw_reason, str) and raw_reason in REASONS else None
    mode = raw.get("mode")
    fallback = raw.get("fallback")
    rounds = raw.get("rounds")
    trace_id = raw.get("trace_id")
    meta = {
        "mode": mode if isinstance(mode, str) and mode in MODES else None,
        "fallback": fallback if isinstance(fallback, str) and FALLBACK.fullmatch(fallback) else None,
        "rounds": rounds if type(rounds) is int and 0 <= rounds <= 2 else 0,
        "trace_id": trace_id if isinstance(trace_id, str) and TRACE_ID.fullmatch(trace_id) and int(trace_id, 16) else None,
    }

    if status not in ("answered", "partial"):
        default = {"refused": "input_blocked", "clarify": "ambiguous_target", "hold": "system_error"}
        return {**blank_output(status, reason or default[status]), **meta}

    answer, citations = raw.get("answer"), raw.get("citations")
    if not isinstance(answer, str) or not answer.strip() or not isinstance(citations, list) or not citations:
        return {**blank_output(reason="citation_failed"), **meta}
    safe_citations = []
    numbers = set()
    for c in citations:
        if not isinstance(c, Mapping):
            return {**blank_output(reason="citation_failed"), **meta}
        no = c.get("no")
        if (type(no) is not int or no < 1 or no in numbers or
                not all(isinstance(c.get(k), str) and c[k].strip()
                        for k in ("evidence_id", "doc_id", "title", "quote", "url"))):
            return {**blank_output(reason="citation_failed"), **meta}
        numbers.add(no)
        page = c.get("page")
        safe_citations.append({
            "no": no, "evidence_id": c["evidence_id"], "doc_id": c["doc_id"],
            "title": c["title"], "quote": c["quote"], "url": safe_url(c["url"]),
            "page": page if type(page) is int and page > 0 else None,
        })
    refs = {int(n) for n in re.findall(r"\[(\d+)\]", answer)}
    if refs != numbers:
        return {**blank_output(reason="citation_failed"), **meta}

    paths = raw.get("paths")
    paths = [
        {k: p[k] for k in ("node_ids", "relationship_types", "directions", "primary_hops")}
        | {k: [x for x in p.get(k, []) if isinstance(x, str) and x in allowed]
           for k, allowed in (
               ("validation_edges", {"RAISED", "HAS_OUTCOME", "FOR_REQUIREMENT", "AGAINST", "HAS_REQUIREMENT", "CHECKED_BY", "SUPPORTED_BY", "HAS_CHUNK"}),
               ("property_checks", {"other_finding = linked_finding", "finding = linked_finding"}),
           ) if isinstance(p.get(k), list)}
        for p in paths if path_text(p) is not None
    ] if isinstance(paths, list) else []
    omitted = raw.get("omitted_claims")
    omitted_safe = []
    if isinstance(omitted, list):
        for item in omitted:
            if not isinstance(item, Mapping):
                continue
            cid = item.get("claim_id")
            code = item.get("reason")
            omitted_safe.append({
                "claim_id": cid if isinstance(cid, str) and re.fullmatch(r"CL[0-9]{1,6}", cid) else None,
                "reason": code if isinstance(code, str) and code in REASONS else None,
            })
    return {
        "status": status, "answer": answer, "message": "",
        "verified_claims": [],  # UI는 주장 초안이나 검증 내부 데이터를 출력하지 않음
        "citations": sorted(safe_citations, key=lambda c: c["no"]),
        "paths": paths, "omitted_claims": omitted_safe if status == "partial" else [],
        "reason": reason, **meta,
    }


def blank_public():
    return {"output": blank_output(), "trajectory": []}


def make_request(question: str, prior_question: str | None = None) -> Request:
    """확인 답변은 이전 질문과 합쳐 새 Request로 생성. 내부 상태는 넘기지 않음."""
    if not isinstance(question, str) or not question.strip():
        raise ValueError("empty_question")
    combined = question.strip()
    if prior_question:
        combined = f"{prior_question.strip()}\n\n추가 확인: {combined}"
    if len(combined) > MAX_QUESTION_LENGTH:
        raise ValueError("question_too_long")
    return {"question": combined, "question_id": None, "trace_id": uuid.uuid4().hex}


def normalize_trajectory(raw):
    """Decision의 정해진 네 필드만 허용. 자유문장과 내부 상태는 표시하지 않음."""
    if not isinstance(raw, list):
        return []
    rows = []
    for item in raw[:100]:
        if not isinstance(item, Mapping):
            continue
        rule, target, reason, rounds = (item.get(k) for k in ("rule", "target", "reason", "round"))
        if (not isinstance(rule, str) or rule not in RULES or
                not isinstance(target, str) or target not in TARGETS or
                type(rounds) is not int or not 0 <= rounds <= 2):
            continue
        rows.append({"rule": rule, "target": target,
                     "reason": reason if isinstance(reason, str) and reason in DECISION_REASONS else "unknown",
                     "round": rounds})
    return rows


def normalize_public_result(raw, *, request_trace_id=None):
    """최신 PublicResult의 output을 표시하고 승인된 trajectory만 별도로 보존."""
    if not isinstance(raw, Mapping) or not isinstance(raw.get("output"), Mapping) or not isinstance(raw.get("trajectory"), list):
        return blank_public()
    output = normalize_output(raw["output"])
    returned = raw["output"].get("trace_id")
    # 다른 실행의 ID 또는 잘못된 ID를 현재 요청에 연결하지 않음.
    if returned is not None and request_trace_id is not None and returned != request_trace_id:
        output["trace_id"] = None  # 추적 메타데이터 문제만으로 정상 답변을 바꾸지 않음
    return {"output": output, "trajectory": normalize_trajectory(raw["trajectory"])}


def call_runner(spec: str, request: Request):
    """운영자가 지정한 module:function: Request -> PublicResult."""
    try:
        if not isinstance(request, Mapping):
            return blank_public()
        # Request의 세 필드만 전달하며 이전 내부 상태는 전달하지 않음.
        question = request.get("question")
        trace_id = request.get("trace_id")
        if not isinstance(question, str) or not question.strip() or len(question) > MAX_QUESTION_LENGTH:
            return blank_public()
        if not isinstance(trace_id, str) or not TRACE_ID.fullmatch(trace_id) or not int(trace_id, 16):
            return blank_public()
        clean = {"question": question, "question_id": None, "trace_id": trace_id}
        module, name = spec.split(":", 1)
        if not module or not name or not name.isidentifier():
            raise ValueError("invalid runner")
        runner = getattr(importlib.import_module(module), name)
        if not callable(runner):
            raise TypeError("not callable")
        return normalize_public_result(runner(clean), request_trace_id=trace_id)
    except Exception:
        # 원래 예외 메시지/질문/초안을 노출하지 않는다.
        return blank_public()
