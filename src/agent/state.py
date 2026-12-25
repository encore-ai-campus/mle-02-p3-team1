"""팀 공통 타입. interface_spec 1절을 그대로 옮긴 것."""
from typing import Literal, NotRequired, Optional, TypedDict

Mode = Literal["vector", "graph", "hybrid"]
Template = Literal["C1", "C2", "C3", "C4"]
Role = Literal["위반", "위반 소지"]


class SearchPlan(TypedDict):
    intent: Literal["guide", "case_compare", "case_check", "case_outcome",
                    "general", "out_of_scope", "ambiguous"]
    requested_parts: list[str]      # 사용자가 물은 항목. 예: ["outcome", "amount"]
    focus_terms: NotRequired[list[list[str]]]  # 직접 근거의 최소 개념별 검색어
    focus_terms_unverified: NotRequired[bool]  # 모델 검색어 형식 불완전 여부
    mode: Optional[Mode]            # make_plan은 None, 검색 팀이 채움
    template: Optional[Template]    # make_plan은 None, 검색 팀이 채움
    doc_id: Optional[str]           # C1, C2, C4
    req: Optional[str]              # C1. 예: "R06"
    issue_id: Optional[str]         # C3. 예: "ISS_TRANSFER"
    search_query: str               # 기본 질의. 벡터 검색·벡터 전환에 쓴다
    alternate_query: Optional[str]  # 대체 질의. 보완 검색에 한 번만 쓴다
    round: int                      # make_plan은 1
    reason: str                     # make_plan은 "initial", 검색 팀이 고른 이유로 갱신


class Evidence(TypedDict):
    evidence_id: str                # span이면 span_id, 벡터 결과면 chunk_id
    span_id: Optional[str]          # 벡터 결과는 None
    doc_id: str
    title: str
    url: str
    chunk_ids: list[str]            # 구간을 덮는 청크 전부
    start: int                      # 원본 text 기준, 0부터
    end: int                        # 끝 위치는 포함하지 않음
    source_hash: str                # 원본 text의 SHA-256
    quote: str                      # 원본 text[start:end] 그대로
    page: Optional[int]             # PDF와 대조하기 전에는 None
    role: Optional[str]             # spans의 evidence_role
    retriever: Literal["vector", "graph"]
    score: Optional[float]          # 벡터 유사도. 그래프는 None
    path_ids: list[str]


class Path(TypedDict):
    path_id: str
    node_ids: list[str]
    relationship_types: list[str]
    directions: list[Literal["out", "in"]]
    primary_hops: int               # 주경로의 관계 수. C1은 3, C2는 2
    validation_edges: list[str]     # 귀속 확인용 관계. 홉으로 세지 않음
    property_checks: list[str]


class SearchResult(TypedDict):
    status: Literal["ok", "partial", "empty", "error"]
    mode: Mode
    template: Optional[Template]
    rows: list[dict]                # 쿼리 반환 행. 4절 참고
    evidence: list[Evidence]
    paths: list[Path]
    missing: list[str]              # 찾지 못한 근거·항목 ID
    fallback: Optional[str]         # 예: "graph→vector"
    error_code: Optional[str]       # "db_unavailable", "query_error", "bad_params"
    truncated: bool
    elapsed_ms: int


class Claim(TypedDict):
    claim_id: str
    text: str
    finding_id: Optional[str]
    measure_id: Optional[str]
    evidence_ids: list[str]
    qualification: Optional[Role]   # 소지면 답변에도 "위반 소지"로 표시
    verdict: Literal["unchecked", "supported", "insufficient", "conflict"]


class VerificationResult(TypedDict):
    status: Literal["sufficient", "partial", "insufficient", "conflict"]
    allowed_claims: list[Claim]     # verdict가 supported인 주장만
    related_claims: list[Claim]     # 같은 결정의 다른 처분(supported), 참고 문장용
    rejected: list[dict]            # {"claim_id": str, "reason": str}
    missing: list[str]
    next_action: Literal["answer", "research", "hold"]
    reason: str


class Draft(TypedDict):
    sentences: list[dict]           # {"text": str, "claim_ids": list[str],
                                    #  "kind": "main" | "related"}


class CiteCheckResult(TypedDict):
    passed: bool
    failures: list[dict]            # {"sentence": int, "reason": str}


class GuardResult(TypedDict):
    allowed: bool
    category: Literal["ok", "off_topic", "unsafe", "personal_info",
                      "ungrounded", "guard_error"]


class Citation(TypedDict):
    no: int                         # 답변의 [1], [2]
    evidence_id: str
    doc_id: str
    title: str
    url: str
    quote: str
    page: Optional[int]


class FinalOutput(TypedDict):
    status: Literal["answered", "partial", "clarify", "hold", "refused"]
    answer: Optional[str]           # answered, partial일 때만
    message: str                    # 화면 안내 문구
    verified_claims: list[Claim]
    citations: list[Citation]       # answered, partial이면 1건 이상
    paths: list[Path]
    omitted_claims: list[dict]      # partial·hold일 때 뺀 주장과 이유
                                    # {"claim_id", "text", "reason", "evidence_ids"}
    related_claims: list[Claim]     # 참고 문장에 쓴 같은 결정의 다른 처분
    reason: Optional[Literal["input_blocked", "out_of_scope", "ambiguous_target",
                             "insufficient_evidence", "conflicting_evidence",
                             "citation_failed", "output_blocked", "system_error"]]
    mode: Optional[Mode]
    fallback: Optional[str]
    rounds: int
    trace_id: Optional[str]


class Decision(TypedDict):
    rule: str
    target: Literal["search", "assessment", "response", "__end__"]
    reason: str
    round: int


class PublicResult(TypedDict):
    output: FinalOutput
    trajectory: list[Decision]


class AgentState(TypedDict):
    question: str
    question_id: Optional[str]      # 평가 문항 ID. 일반 질문은 None
    input_guard: Optional[GuardResult]
    plan: Optional[SearchPlan]
    target: Optional[str]           # 다음 단계
    stage: str                      # 직전에 끝난 단계
    task: Optional[str]             # 검색 목적(최초·전환·보완)
    trajectory: list[dict]          # 적용한 규칙·이유·회차
    results: list[SearchResult]     # 라운드마다 추가
    result: Optional[SearchResult]  # 지금 검증할 결과. 보완 후 병합본
    claims: list[Claim]
    verification: Optional[VerificationResult]
    attempts: int                   # 초안 생성 시도 횟수. 최대 2
    draft: Optional[Draft]
    cite_check: Optional[CiteCheckResult]
    output_guard: Optional[GuardResult]
    failure: Optional[Literal["citation_failed", "output_blocked", "system_error", "insufficient_evidence"]]
    output: Optional[FinalOutput]
    errors: list[str]
    trace_id: Optional[str]