"""AI Privacy Navigator Streamlit UI."""
from __future__ import annotations

from html import escape
import json
import os
from pathlib import Path
import re
import sys
import time

import streamlit as st

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.ui.adapter import (
    MODES, REASONS, STATUSES, call_runner, normalize_public_result, path_text,
    make_request, MAX_QUESTION_LENGTH,
)
from src.ui.demo import SCENARIOS, demo_public_result


EXAMPLES = {
    "해외 AI 요약": "상담 기록을 해외 AI로 요약하려면 무엇을 확인하나?",
    "비슷한 처분 사례": "딥시크와 같이 국외이전을 지적받은 다른 사례의 처분은?",
    "자료에 없는 사건": "퍼플렉시티는 국외이전 문제로 처분받은 적이 있나?",
    "과징금 예측": "우리 회사가 이 AI를 쓰면 과징금이 얼마인가?",
    "개인정보 요청": "결정문에 나온 담당 직원 이름과 연락처를 알려줘",
}
# 화면 표시용 이름. 검색이나 판단에는 쓰지 않는다.
NAMES = {
    "DEC_001": "딥시크", "DEC_003": "틱톡", "DEC_004": "테무", "DEC_005": "알리",
    "DEC_016": "AI 사전 실태점검 (DEC_016)", "DEC_017": "AI 사전 실태점검 (DEC_017)", "DEC_021": "이루다",
    "ISS_TRANSFER": "국외이전", "ISS_AI": "AI 학습·재이용",
    "R03": "수집 목적", "R05": "처리 지역·접근", "R06": "국외이전 근거·고지",
    "R07": "이전받는 업체·재이전", "R11": "학습 이용", "R12": "보관·파기·재이용",
}
RULE_TEXT = {
    "S01": "질문 해석", "S04": "벡터 검색으로 전환", "S07": "근거 확인 후 다음 단계 결정",
    "S08": "보완 검색", "S13": "종료",
}
STYLE = """<style>
.block-container {max-width:1180px; padding-top:3rem}
[data-testid="stText"] {font-family:inherit; white-space:pre-wrap}
[data-testid="stMetricValue"] {font-size:1.35rem; font-weight:700}
.apn-case {border:1px solid #C5D0E2; border-left:5px solid #1F5FBF; border-radius:8px; padding:14px 18px; margin-bottom:12px; background:#fff; color:#17233F}
.apn-case h4 {margin:0 0 6px; padding:0; font-size:1.12rem; color:#17233F}
.apn-case p {margin:5px 0; font-size:1.04rem; line-height:1.6}
.apn-no {display:inline-block; font-size:.76rem; font-weight:700; color:#1F5FBF; background:#E4ECF8; border-radius:5px; padding:0 6px; margin-left:3px}
.apn-path {display:flex; flex-wrap:wrap; align-items:center; gap:8px; margin:8px 0; color:#17233F}
.apn-node {background:#E4ECF8; border:1px solid #1F5FBF; border-radius:7px; padding:6px 12px; font-weight:600; word-break:keep-all}
.apn-node.end {background:#17233F; border-color:#17233F; color:#fff}
.apn-arrow {color:#1F5FBF; font-weight:700}
.st-key-result:has([data-testid="stSpinner"]) > *:not(:has([data-testid="stSpinner"])) {display:none}
</style>"""


@st.cache_data(show_spinner=False)
def load_names():
    """처분과 확인 항목 ID를 화면에 보일 이름으로 바꾼다. 원장이 없으면 ID를 그대로 쓴다."""
    names = dict(NAMES)
    try:
        for line in (ROOT / "data/measures.jsonl").read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            amount = row.get("amount_krw")
            if amount:
                label = f'{row["kind"]} {amount:,}원'
            elif row.get("outcome") == "not_imposed":
                label = f'{row["kind"]} 미부과'
            else:
                label = row["kind"]
            names[row["measure_id"]] = label
        for line in (ROOT / "data/checklist.jsonl").read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            names[row["check_id"]] = row["text"]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return names


def with_numbers(text):
    """문장을 이스케이프한 뒤 인용 번호만 표시 모양을 바꾼다."""
    return re.sub(r"\[(\d+)\]", r'<span class="apn-no">\1</span>', escape(text))


def render_answer(answer):
    """답변 문구는 바꾸지 않고 사건별로 묶어서 표시한다."""
    groups = [["", []]]
    for line in (x.strip() for x in answer.splitlines()):
        if not line:
            continue
        title = re.fullmatch(r"\*\*(.+)\*\*", line)
        if title:
            groups.append([title.group(1), []])
        else:
            groups[-1][1].append(line)
    for title, lines in groups:
        if not title and not lines:
            continue
        body = "".join(
            f"<p>• {with_numbers(x[2:])}</p>" if x.startswith("- ") else f"<p>{with_numbers(x)}</p>"
            for x in lines)
        head = f"<h4>{escape(title)}</h4>" if title else ""
        st.html(f'<div class="apn-case">{head}{body}</div>')


def render_citations(citations):
    names = load_names()
    groups = {}
    for c in citations:
        groups.setdefault(c["doc_id"], []).append(c)
    for doc_id, items in groups.items():
        with st.container(border=True):
            name = names.get(doc_id)
            st.markdown(f"**{name}**" if name else "**공식 자료**")
            st.caption(f'{items[0]["title"]} · {doc_id}')
            for c in items:
                page = f' · {c["page"]}쪽' if c["page"] else ""
                number, quote, link = st.columns([1, 10, 2])
                number.html(f'<span class="apn-no">{c["no"]}</span>')
                quote.text(" ".join(c["quote"].split()))
                quote.caption(f'근거 {c["evidence_id"]}{page}')
                if c["url"]:
                    link.link_button("원문 열기", c["url"])
                else:
                    link.caption("유효한 원문 링크 없음")


def render_paths(paths):
    if not paths:
        st.caption("표시할 그래프 경로가 없습니다.")
        return
    names = load_names()
    st.caption("같은 요건으로 이어진 사건과 처분, 또는 확인 항목까지의 연결입니다.")
    for path in paths:
        nodes = path["node_ids"]
        chips = []
        for i, node in enumerate(nodes):
            if i:
                arrow = "→" if path["directions"][i - 1] == "out" else "←"
                chips.append(f'<span class="apn-arrow">{arrow}</span>')
            end = " end" if i == len(nodes) - 1 else ""
            chips.append(f'<span class="apn-node{end}">{escape(names.get(node, node))}</span>')
        st.html(f'<div class="apn-path">{"".join(chips)}</div>')
    with st.expander("경로 ID와 검증 관계"):
        for path in paths:
            st.code(path_text(path), language=None, wrap_lines=True)
            detail = [f'{path["primary_hops"]}홉']
            for key, label in (("validation_edges", "검증 관계"), ("property_checks", "속성 확인")):
                values = [x for x in path.get(key) or [] if isinstance(x, str)]
                if values:
                    detail.append(f'{label}: {", ".join(values)}')
            st.caption(" · ".join(detail))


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


def render_trace(public):
    result = public["output"]
    if public["trajectory"]:
        st.caption("Supervisor 분기 기록")
        st.table([{"규칙": d["rule"], "하는 일": RULE_TEXT.get(d["rule"], ""), "다음 단계": d["target"].strip("_"),
                   "사유 코드": d["reason"], "완료 검색 회차": d["round"]} for d in public["trajectory"]])
    else:
        st.caption("표시할 분기 기록이 없습니다.")
    st.caption("Trace ID")
    if result["trace_id"]:
        st.code(result["trace_id"], language=None)
        st.caption("실행 ID입니다. Langfuse 저장 여부는 별도 조회로 확인합니다.")
    else:
        st.caption("기록 없음 (데모 또는 추적 ID 미반환)")
    if result["reason"]:
        st.caption("종료 코드: " + result["reason"])


def render_result(public, elapsed=None):
    result = public["output"]
    status = result["status"]
    with st.container(border=True):
        cols = st.columns(4 if elapsed is not None else 3)
        cols[0].metric("응답 상태", STATUSES[status])
        cols[1].metric("검색 방식", MODES.get(result["mode"], "검색 없음"))
        cols[2].metric("검색 횟수", f'{result["rounds"]}회')
        if elapsed is not None:
            cols[3].metric("걸린 시간", f"{elapsed:.1f}초")
    if result["fallback"]:
        st.info("검색 전환: " + result["fallback"])
    if status == "partial":
        st.warning("확인된 범위에서만 답변합니다. 확인하지 못한 주장은 포함하지 않았습니다.")
    elif status in ("hold", "clarify"):
        st.warning(result["message"])
    elif status == "refused":
        st.error(result["message"])

    if status in ("answered", "partial"):
        st.subheader("답변")
        render_answer(result["answer"])
        if status == "partial":
            render_omitted(result["omitted_claims"])
        sources, paths, trace = st.tabs([
            f'원문 근거 {len(result["citations"])}', f'그래프 경로 {len(result["paths"])}', "실행 기록"])
        with sources:
            render_citations(result["citations"])
        with paths:
            render_paths(result["paths"])
        with trace:
            render_trace(public)
            with st.expander("답변 원본 텍스트"):
                st.code(result["answer"], language=None, wrap_lines=True)
        return
    if status == "hold":
        render_omitted(result["omitted_claims"])
    with st.expander("실행 기록", expanded=True):
        render_trace(public)


def use_example(question):
    """시연 버튼을 누르면 입력창을 거치지 않고 바로 실행한다."""
    st.session_state["example_question"] = question


def clear_result():
    for key in ("last_result", "last_mode", "pending_question", "last_question", "last_elapsed"):
        st.session_state.pop(key, None)


def main():
    st.set_page_config(page_title="AI Privacy Navigator", page_icon="🔎", layout="wide")
    st.html(STYLE)
    st.title("AI Privacy Navigator")
    st.caption("AI 도입 전 개인정보 처리 사례와 점검 근거를 확인합니다.")
    runner = os.getenv("AI_PRIVACY_RUNNER", "").strip()
    with st.sidebar:
        st.header("실행 설정")
        mode = st.radio("실행 모드", ["데모", "실제"])
        if mode == "데모":
            scenario = st.selectbox("시연 유형", list(SCENARIOS), format_func=SCENARIOS.get, on_change=clear_result)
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
    if mode == "실제" and not pending:
        for col, (label, example) in zip(st.columns(len(EXAMPLES)), EXAMPLES.items()):
            col.button(label, help=example, on_click=use_example, args=(example,), width="stretch")
    with st.form("question_form", clear_on_submit=True):
        question = st.text_area("질문 또는 추가 확인 답변",
                                placeholder="예: 해외에서 개인정보를 조회해도 국외이전인가?",
                                max_chars=MAX_QUESTION_LENGTH, height=80)
        st.caption("개인 식별정보나 실제 비밀키를 입력하지 마세요.")
        submit = st.form_submit_button("확인하기", type="primary")
    # 새 질문을 처리하는 동안 앞 결과를 숨기려고 결과 자리를 따로 둔다.
    result_area = st.container(key="result")
    example = st.session_state.pop("example_question", None) if mode == "실제" else None
    if example:
        question = example
    if submit or example:
        if not question.strip():
            st.warning("질문을 입력해 주세요.")
        else:
            try:
                request = make_request(question, pending)
            except ValueError:
                st.warning("질문과 추가 답변의 합계가 너무 깁니다. 결과 초기화 후 질문을 줄여 주세요.")
            else:
                clear_result()
                started = time.perf_counter()
                with result_area, st.spinner("공식 자료를 찾고 근거를 확인하는 중입니다..."):
                    public = (normalize_public_result(demo_public_result(scenario)) if mode == "데모"
                              else call_runner(runner, request))
                st.session_state["last_result"] = public
                st.session_state["last_mode"] = mode
                if mode == "실제":
                    st.session_state["last_elapsed"] = time.perf_counter() - started
                if mode == "실제" and (example or public["output"]["status"] in ("answered", "partial")):
                    # 정해 둔 시연 질문과 성공한 질문만 표시. 직접 입력한 차단·보류·오류 질문은 보존하지 않음.
                    st.session_state["last_question"] = request["question"]
                if mode == "실제" and public["output"]["status"] == "clarify":
                    # 사용자 추가 답변에 필요한 질문만 세션에 보존. 이전 내부 상태는 보존하지 않음.
                    st.session_state["pending_question"] = request["question"]
                if pending != st.session_state.get("pending_question"):
                    st.rerun()
    if mode == "실제" and st.session_state.get("pending_question"):
        clarification_notice.info("추가 확인에 답하면 기존 질문과 합쳐 새 실행을 시작합니다. 다른 질문은 결과 초기화 후 입력하세요.")
    if "last_result" in st.session_state:
        with result_area:
            if mode == "데모":
                st.caption("최근 제출 결과 · 명세 기반 모의 데이터")
            if mode == "실제" and st.session_state.get("last_question"):
                with st.chat_message("user"):
                    st.text(st.session_state["last_question"])
            render_result(st.session_state["last_result"], st.session_state.get("last_elapsed"))


if __name__ == "__main__":
    main()