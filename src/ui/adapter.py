"""Streamlit과 팀 Supervisor 사이의 어댑터 (외부 호출은 지정된 runner만)."""
from __future__ import annotations

import importlib
import re
from collections.abc import Mapping
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

if TYPE_CHECKING:
    from src.agent.state import FinalOutput

REASONS = {
    "input_blocked": "이 서비스에서 답할 수 없는 요청입니다.",
    "out_of_scope": "위법 여부나 예상 과징금은 판단하지 않습니다. 확인된 사례와 점검 항목은 안내할 수 있습니다.",
    "ambiguous_target": "어떤 사건이나 서비스를 말하는지 알려 주세요.",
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
        "trace_id": trace_id if isinstance(trace_id, str) and TRACE_ID.fullmatch(trace_id) else None,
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
    paths = [p for p in paths if path_text(p) is not None] if isinstance(paths, list) else []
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


def call_runner(spec: str, question: str):
    """운영자가 환경변수로 지정한 module:function. 입력 str, 반환 FinalOutput."""
    try:
        module, name = spec.split(":", 1)
        if not module or not name or not name.isidentifier():
            raise ValueError("invalid runner")
        runner = getattr(importlib.import_module(module), name)
        if not callable(runner):
            raise TypeError("not callable")
        return normalize_output(runner(question))
    except Exception:
        # 원래 예외 메시지/질문/초안을 노출하지 않는다.
        return blank_output()
