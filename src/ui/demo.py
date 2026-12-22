"""interface_spec.md 7.3/7.4을 기반으로 한 서버 불필요 시연 데이터."""
from __future__ import annotations

from copy import deepcopy
from src.ui.adapter import blank_output

SCENARIOS = {
    "graph": "정상 답변 · 그래프",
    "vector": "정상 답변 · 벡터",
    "partial": "부분 답변 · 검색 전환",
    "hold": "답변 보류",
    "refused": "요청 차단",
    "clarify": "추가 확인",
    "multiple_intents": "복수 질문 · 범위 선택",
    "error": "시스템 오류",
}

EXAMPLE_PATH = {
    "path_id": "P1", "node_ids": ["DEC_001", "R06", "DEC_004", "DEC_004_M1"],
    "relationship_types": ["RAISED", "RAISED", "HAS_OUTCOME"],
    "directions": ["out", "in", "out"], "primary_hops": 3,
    "validation_edges": ["FOR_REQUIREMENT"],
    "property_checks": ["other_finding = linked_finding"],
}
DEC_TITLE = "개인정보보호 법규 위반행위에 대한 시정조치에 관한 건"
DEC_URL = "https://pipc.go.kr/np/default/agenda.do?op=view&mCode=E030010000&idxId=2025-0426"
GRAPH_EXAMPLE = {
    "status": "answered",
    "answer": "DEC_004 사건은 국외이전 사실을 공개하지 않은 행위[1]로 과징금 879,000,000원을 부과받았습니다[2].",
    "message": "",
    "verified_claims": [{
        "claim_id": "CL1", "text": "DEC_004는 국외이전 사실을 공개하지 않은 행위로 과징금 879,000,000원을 부과받았다.",
        "finding_id": "DEC_004_F01", "measure_id": "DEC_004_M1",
        "evidence_ids": ["S20", "S23", "S24"], "qualification": "위반", "verdict": "supported"
    }],
    "citations": [
        {"no": 1, "evidence_id": "S20", "doc_id": "DEC_004", "title": DEC_TITLE,
         "url": DEC_URL, "quote": "국외 이전 사실을 공개하지 않은 행위는 보호법 제28조의8제1항 위반에 해당한다", "page": None},
        {"no": 2, "evidence_id": "S24", "doc_id": "DEC_004", "title": DEC_TITLE,
         "url": DEC_URL, "quote": "과 징 금 : 879,000,000원", "page": None},
    ],
    "paths": [EXAMPLE_PATH], "omitted_claims": [], "reason": None,
    "mode": "graph", "fallback": None, "rounds": 1, "trace_id": None,
}
VECTOR_EXAMPLE = {
    "status": "answered",
    "answer": "안내서에서는 개인정보를 국외에서 조회하는 경우도 국외 이전에 포함된다고 설명합니다[1].",
    "message": "", "verified_claims": [{
        "claim_id": "CL1", "text": "개인정보를 국외에서 조회하는 경우도 국외 이전에 포함된다.",
        "finding_id": None, "measure_id": None, "evidence_ids": ["GUIDE_004_C050"],
        "qualification": None, "verdict": "supported",
    }],
    "citations": [{
        "no": 1, "evidence_id": "GUIDE_004_C050", "doc_id": "GUIDE_004",
        "title": "해외사업자 개인정보 보호법 적용 안내서",
        "url": "https://www.privacy.go.kr/front/bbs/bbsView.do?bbsNo=BBSMSTR_000000000049&bbscttNo=20691",
        "quote": "개인정보의 국외 이전은 개인정보를 국외에서 조회하는 경우를 포함하여 국외로 제공하거나",
        "page": None,
    }],
    "paths": [], "omitted_claims": [], "reason": None, "mode": "vector",
    "fallback": None, "rounds": 1, "trace_id": None,
}


def demo_output(scenario):
    if scenario == "graph":
        return deepcopy(GRAPH_EXAMPLE)
    if scenario == "vector":
        return deepcopy(VECTOR_EXAMPLE)
    if scenario == "partial":
        result = deepcopy(VECTOR_EXAMPLE)
        result.update(status="partial", rounds=2, fallback="graph→vector",
                      reason="insufficient_evidence",
                      omitted_claims=[{"claim_id": "CL2", "reason": "insufficient_evidence"}])
        return result
    if scenario == "hold":
        return blank_output("hold", "out_of_scope")
    if scenario == "refused":
        return blank_output("refused", "input_blocked")
    if scenario == "clarify":
        return blank_output("clarify", "ambiguous_target")
    if scenario == "multiple_intents":
        return blank_output("clarify", "multiple_intents")
    return blank_output()


def demo_public_result(scenario):
    """고정 화면 시연. 실제 검색·Supervisor·추적을 수행하지 않음."""
    output = demo_output(scenario)
    # 명세의 Decision 구조를 보여 주는 모의 분기. 실제 처리 기록 아님.
    if scenario in {"graph", "vector"}:
        trajectory = [
            {"rule": "S03", "target": "search", "reason": "initial", "round": 0},
            {"rule": "S04", "target": "assessment", "reason": "ok", "round": 1},
            {"rule": "S10", "target": "response", "reason": "sufficient", "round": 1},
            {"rule": "S13", "target": "__end__", "reason": "answered", "round": 1},
        ]
    else:
        trajectory = []
    return {"output": output, "trajectory": trajectory}
