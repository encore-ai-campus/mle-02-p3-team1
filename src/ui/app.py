"""AI Privacy Navigator Streamlit UI."""
from __future__ import annotations

import os
import re
from pathlib import Path
import sys

import streamlit as st

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.ui.adapter import (
    MODES, REASONS, STATUSES, call_runner, normalize_public_result, path_text,
    make_request, MAX_QUESTION_LENGTH,
)
from src.ui.demo import SCENARIOS, demo_public_result


def render_omitted(items):
    if not items:
        return
    st.caption(f"제외된 주장: {len(items)}건")
    with st.expander("제외 사유"):
        for item in items:
            reason = item["reason"]
            st.text(f'{item["claim_id"] or "주장"}: {REASONS.get(reason, reason or "검증되지 않은 주장")}')
            if item["evidence_ids"]:
                st.caption("대조 근거 ID: " + ", ".join(item["evidence_ids"]))


def render_result(public):
    result = public["output"]
    status = result["status"]
    st.subheader("처리 결과")
    cols = st.columns(3)
    cols[0].metric("응답 상태", STATUSES[status])
    cols[1].metric("검색 방식", MODES.get(result["mode"], "검색 없음"))
    cols[2].metric("검색 라운드", f'{result["rounds"]}회')
    if result["fallback"]:
        st.info("검색 전환: " + result["fallback"])
    if status == "partial":
        st.warning("확인된 범위에서만 답변합니다. 확인하지 못한 주장은 포함하지 않았습니다.")
    elif status in ("hold", "clarify"):
        st.warning(result["message"])
    elif status == "refused":
        st.error(result["message"])

    if status in ("answered", "partial"):
        with st.container(border=True):
            st.subheader("답변")
            st.code(result["answer"], language=None, wrap_lines=True)
        if not re.search(r"\[\d+\]", result["answer"]):
            st.warning("문장별 출처 번호가 아직 반환되지 않아 Supervisor가 확인한 전체 출처 목록을 표시합니다.")
        if status == "partial":
            render_omitted(result["omitted_claims"])
        st.subheader("근거 출처")
        for c in result["citations"]:
            with st.expander(f'출처 [{c["no"]}]', expanded=True):
                st.text(c["title"])
                st.text(f'문서 ID: {c["doc_id"]} · 근거 ID: {c["evidence_id"]}')
                st.caption(f'페이지: {c["page"]}' if c["page"] else "페이지: 미확인")
                st.text(c["quote"])
                if c["url"]:
                    st.link_button("원문 열기", c["url"])
                else:
                    st.caption("유효한 원문 링크 없음")
        st.subheader("그래프 검색 경로")
        if not result["paths"]:
            st.caption("표시할 그래프 경로가 없습니다.")
        for path in result["paths"]:
            with st.container(border=True):
                st.caption(f'주경로 {path["primary_hops"]}홉')
                if path.get("path_id"):
                    st.caption(f'경로 ID: {path["path_id"]}')
                st.code(path_text(path), language=None, wrap_lines=True)
                edges = path.get("validation_edges")
                if isinstance(edges, list):
                    st.text("검증 관계: " + ", ".join(x for x in edges if isinstance(x, str)))
                checks = path.get("property_checks")
                if isinstance(checks, list):
                    st.text("속성 확인: " + ", ".join(x for x in checks if isinstance(x, str)))

    if status == "hold":
        render_omitted(result["omitted_claims"])

    with st.expander("실행 추적", expanded=True):
        st.caption("Trace ID")
        if result["trace_id"]:
            st.code(result["trace_id"], language=None)
            st.caption("실행 ID입니다. Langfuse 저장 여부는 별도 조회로 확인합니다.")
        else:
            st.caption("기록 없음 (데모 또는 추적 ID 미반환)")
        if result["reason"]:
            st.caption("종료 코드: " + result["reason"])
        if public["trajectory"]:
            st.caption("Supervisor 분기 기록")
            st.table([{"규칙": d["rule"], "다음 단계": d["target"], "사유 코드": d["reason"],
                       "완료 검색 회차": d["round"]} for d in public["trajectory"]])
        else:
            st.caption("표시할 분기 기록이 없습니다.")


def clear_result():
    for key in ("last_result", "last_mode", "pending_question", "last_question"):
        st.session_state.pop(key, None)


def main():
    st.set_page_config(page_title="AI Privacy Navigator", page_icon="🔎", layout="wide")
    st.title("AI Privacy Navigator")
    st.caption("AI 도입 전 개인정보 처리 사례와 점검 근거를 확인합니다.")
    runner = os.getenv("AI_PRIVACY_RUNNER", "").strip()
    with st.sidebar:
        st.header("실행 설정")
        mode = st.radio("실행 모드", ["데모", "실제"])
        if mode == "데모":
            scenario = st.selectbox("시연 유형", list(SCENARIOS), format_func=SCENARIOS.get)
            st.info("명세 예시 기반 고정 응답 · 외부 검색, LLM 및 Langfuse 호출 없음")
        else:
            scenario = None
            st.caption("연결된 Supervisor를 통해 처리합니다.")
        if st.button("결과 초기화"):
            clear_result()
    if st.session_state.get("last_mode") != mode:
        clear_result()
    if mode == "데모":
        st.info("데모 모드: 질문 내용에 따라 답변을 생성하지 않습니다. 선택한 시연 유형의 모의 결과를 표시합니다.")
    pending = st.session_state.get("pending_question") if mode == "실제" else None
    clarification_notice = st.empty()
    with st.form("question_form", clear_on_submit=True):
        question = st.text_area("질문 또는 추가 확인 답변",
                                placeholder="예: 해외에서 개인정보를 조회해도 국외이전인가?",
                                max_chars=MAX_QUESTION_LENGTH)
        st.caption("개인 식별정보나 실제 비밀키를 입력하지 마세요.")
        submit = st.form_submit_button("확인하기", type="primary")
    if submit:
        if not question.strip():
            st.warning("질문을 입력해 주세요.")
        else:
            try:
                request = make_request(question, pending)
            except ValueError:
                st.warning("질문과 추가 답변의 합계가 너무 깁니다. 결과 초기화 후 질문을 줄여 주세요.")
            else:
                clear_result()
                with st.spinner("처리 중..."):
                    public = (normalize_public_result(demo_public_result(scenario)) if mode == "데모"
                              else call_runner(runner, request))
                st.session_state["last_result"] = public
                st.session_state["last_mode"] = mode
                if mode == "실제" and public["output"]["status"] in ("answered", "partial"):
                    # 성공한 실제 실행의 질문만 표시. 차단·보류·오류 질문은 보존하지 않음.
                    st.session_state["last_question"] = request["question"]
                if mode == "실제" and public["output"]["status"] == "clarify":
                    # 사용자 추가 답변에 필요한 질문만 세션에 보존. 이전 내부 상태는 보존하지 않음.
                    st.session_state["pending_question"] = request["question"]
    if mode == "실제" and st.session_state.get("pending_question"):
        clarification_notice.info("추가 확인에 답하면 기존 질문과 합쳐 새 실행을 시작합니다. 다른 질문은 결과 초기화 후 입력하세요.")
    if "last_result" in st.session_state:
        if mode == "데모":
            st.caption("최근 제출 결과 · 명세 기반 모의 데이터")
        if mode == "실제" and st.session_state.get("last_question"):
            st.subheader("사용자 질문")
            st.text(st.session_state["last_question"])
        render_result(st.session_state["last_result"])


if __name__ == "__main__":
    main()
