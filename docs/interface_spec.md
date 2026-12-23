# 인터페이스 명세

함수 이름과 입출력 형식을 정한다. 처리 흐름은 [아키텍처](architecture.md), 쿼리 본문과 속성은 [그래프 스키마](graph_schema.md)를 따른다. 타입은 `src/agent/state.py` 한 곳에만 두고 모두 여기서 가져다 쓴다.

## 1. 공통 타입

공통 타입은 `src/agent/state.py`에 정의한다. 외부 입력은 `Request`로 제한한다. 호출자가 `plan`, `stage`, `output` 등을 넘겨도 내부 상태를 지정할 수 없다.

| 타입 | 주요 필드와 용도 |
|---|---|
| `Request` | 질문 `question`과 선택 항목 `question_id`, `trace_id` |
| `Interpretation` | `intent`, `doc_id`, `req`, `issue_id`, `search_query`, `alternate_query`. 질문 해석 때 대체 질의 후보를 함께 받는다. 적합한 후보가 없으면 `None`이다. |
| `SearchPlan` | 해석 결과에 `mode`, `template`, `round`, `reason`을 더한다. 검색 서브그래프에서 방식과 고정 쿼리를 선택한다. |
| `SearchResult` | 한 회차의 검색 상태, 행, 근거, 경로, 누락 항목, 전환 및 오류 정보 |
| `VerificationResult` | `status`, `allowed_claims`, `related_claims`, `rejected`, `missing`, `next_action`, `reason`. 다음 호출은 Supervisor가 결정한다. |
| `AgentState` | `results`에 회차별 결과를 보존한다. `result`에는 검증에 쓸 근거를 합친다. `stage`는 직전 서브그래프, `task`는 검색 목적이다. |
| `PublicResult` | `output`은 화면에 전달할 `FinalOutput`, `trajectory`는 내용이 제거된 분기 기록이다. 초안과 내부 검색어는 반환하지 않는다. |

```python
from src.agent.graph import build_graph

# services는 팀별 함수를 연결한 Services 인스턴스다.
app = build_graph(services)
result = app.invoke({"question": question, "trace_id": trace_id})
output, trajectory = result["output"], result["trajectory"]
```

<details>
<summary>전체 타입 정의 보기</summary>

```python
from typing import Literal, NotRequired, Required

from typing_extensions import TypedDict

Mode = Literal["vector", "graph", "hybrid"]
Template = Literal["C1", "C2", "C3", "C4"]
Part = Literal["guidance", "checklist", "attribution", "outcome", "amount"]
Role = Literal["위반", "위반 소지"]


class Interpretation(TypedDict):
    intent: Literal[
        "guide",
        "case_compare",
        "case_check",
        "case_outcome",
        "general",
        "out_of_scope",
        "ambiguous",
        "multi",
    ]
    requested_parts: NotRequired[list[Part]]
    doc_id: str | None  # C1, C2, C4
    req: str | None  # C1. 예: "R06"
    issue_id: str | None  # C3. 예: "ISS_TRANSFER"
    search_query: str  # 벡터 검색에 쓸 문장
    alternate_query: str | None  # 재검색용 후보, 없으면 None


class SearchPlan(Interpretation):
    mode: Mode | None
    template: Template | None
    round: int  # 1 또는 2
    reason: str  # 이 방식을 고른 이유


class Evidence(TypedDict):
    evidence_id: str  # span이면 span_id, 벡터 결과면 chunk_id
    span_id: str | None  # 벡터 결과는 None
    doc_id: str
    title: str
    url: str
    chunk_ids: list[str]  # 구간을 덮는 청크 전부
    start: int  # 원본 text 기준, 0부터
    end: int  # 끝 위치는 포함하지 않음
    source_hash: str  # 원본 text의 SHA-256
    quote: str  # 원본 text[start:end] 그대로
    page: int | None  # PDF와 대조하기 전에는 None
    role: str | None  # spans의 evidence_role
    retriever: Literal["vector", "graph"]
    score: float | None  # 벡터 유사도. 그래프는 None
    path_ids: list[str]


class Path(TypedDict):
    path_id: str
    node_ids: list[str]
    relationship_types: list[str]
    directions: list[Literal["out", "in"]]
    primary_hops: int  # 주경로의 관계 수. C1은 3, C2는 2
    validation_edges: list[str]  # 귀속 확인용 관계. 홉으로 세지 않음
    property_checks: list[str]


class SearchResult(TypedDict):
    status: Literal["ok", "partial", "empty", "error"]
    mode: Mode
    template: Template | None
    rows: list[dict]  # 쿼리 반환 행. 4절 참고
    evidence: list[Evidence]
    paths: list[Path]
    required_evidence_ids: NotRequired[list[str]]
    missing: list[str]  # 찾지 못한 근거·항목 ID
    fallback: str | None  # 예: "graph→vector"
    error_code: str | None  # "db_unavailable", "query_error", "bad_params"
    truncated: bool
    elapsed_ms: int


class Claim(TypedDict):
    kind: NotRequired[Part]
    depends_on: NotRequired[list[str]]
    claim_id: str
    text: str
    finding_id: str | None
    measure_id: str | None
    evidence_ids: list[str]
    qualification: Role | None  # 소지면 답변에도 "위반 소지"로 표시
    verdict: Literal["unchecked", "supported", "insufficient", "conflict"]


class VerificationResult(TypedDict):
    status: Literal["sufficient", "partial", "insufficient", "conflict"]
    allowed_claims: list[Claim]  # verdict가 supported인 주장만
    related_claims: list[Claim]  # 검증된 다른 처분, 별도 참고 문장용
    rejected: list[dict]  # {"claim_id": str, "reason": str}
    missing: list[str]
    next_action: Literal["answer", "research", "hold"]
    reason: str


class Draft(TypedDict):
    sentences: list[dict]  # {"text": str, "claim_ids": list[str], "kind": "main" | "related"}


class CiteCheckResult(TypedDict):
    passed: bool
    failures: list[dict]  # {"sentence": int, "reason": str}


class GuardResult(TypedDict):
    allowed: bool
    category: Literal["ok", "off_topic", "unsafe", "personal_info", "ungrounded", "guard_error"]


class Citation(TypedDict):
    no: int  # 답변의 [1], [2]
    evidence_id: str
    doc_id: str
    title: str
    url: str
    quote: str
    page: int | None


class FinalOutput(TypedDict):
    status: Literal["answered", "partial", "clarify", "hold", "refused"]
    answer: str | None  # answered, partial일 때만
    message: str  # 화면 안내 문구
    verified_claims: list[Claim]
    citations: list[Citation]  # answered, partial이면 1건 이상
    paths: list[Path]
    omitted_claims: list[dict]  # partial·hold일 때 뺀 주장과 이유
    # {"claim_id", "text", "reason", "evidence_ids"}
    related_claims: list[Claim]  # 참고 문장에 사용한 검증된 다른 처분
    reason: (
        Literal[
            "input_blocked",
            "out_of_scope",
            "ambiguous_target",
            "multiple_intents",
            "insufficient_evidence",
            "conflicting_evidence",
            "citation_failed",
            "output_blocked",
            "system_error",
        ]
        | None
    )
    mode: Mode | None
    fallback: str | None
    rounds: int
    trace_id: str | None


class Decision(TypedDict):
    rule: str
    target: str
    reason: str
    round: int


class Request(TypedDict, total=False):
    question: Required[str]
    question_id: str | None  # 평가 문항 ID. 일반 질문은 None
    trace_id: str | None


class PublicResult(TypedDict):
    output: FinalOutput
    trajectory: list[Decision]


class AgentState(Request, total=False):
    input_guard: GuardResult | None
    plan: SearchPlan | None
    results: list[SearchResult]  # 라운드마다 추가
    claims: list[Claim]
    verification: VerificationResult | None
    draft: Draft | None
    cite_check: CiteCheckResult | None
    output_guard: GuardResult | None
    output: FinalOutput | None
    trajectory: list[Decision]
    result: SearchResult  # 각 회차에서 모은 근거
    task: str  # 최초 검색, 벡터 전환, 보완 검색
    stage: str  # 직전에 끝난 서브그래프
    failure: str | None
    attempts: int
```

</details>

### 복수 질문 확장 명세

현재 구현은 `make_plan(state, svc) -> SearchPlan`으로 단일 계획을 반환한다. 확장 시 반환형은 `list[SearchPlan]`이다. 먼저 단일 계획도 길이 1인 목록으로 처리한 뒤, 한 입력을 최대 3개의 하위 질문으로 나눠 순서대로 실행한다. 다음은 확장 시 추가할 필드다.

| 위치 | 필드와 역할 |
|---|---|
| `SearchPlan` | `subquestion_id`와 하위 질문 본문을 보존한다. 기본 질의와 대체 질의를 질문별로 준비한다. |
| `AgentState.plans` | `list[SearchPlan]`으로 입력 순서를 유지한다. |
| `AgentState.subquestions` | `subquestion_id`를 키로 각 질문의 `plan`, `results`, `result`, `claims`, `verification`, `trajectory`와 종료 사유를 분리한다. |
| `FinalOutput.items` | 아래 `SubquestionOutput`을 입력 순서대로 담는다. 최상위 `answer`에는 통합 답변을 담는다. |

```python
class SubquestionOutput(TypedDict):
    subquestion_id: str
    status: Literal["answered", "partial", "hold"]
    evidence_ids: list[str]
    omitted_claims: list[dict]
    reason: str | None
    rounds: int
```

**회차 계산**　각 질문은 최초 1회와 조건부 추가 1회를 사용한다. 벡터 전환과 보완 검색은 둘 중 하나만 허용한다. 처음부터 계획한 결합 검색은 1회다. 재검색 가능 여부는 해당 질문의 `len(results)`로 판정한다. 전체 `rounds`는 항목별 회차의 합계이며 최대 6이다. 첫 질문이 두 번 검색했더라도 다음 질문은 0회차부터 시작한다.

**응답 통합**　질문별로 검증한 주장과 근거만 입력 순서대로 합친다. 각 주장은 `subquestion_id`와 `claim_id`의 쌍으로 식별해 다른 질문의 처분이나 금액이 섞이지 않게 한다. 통합 답변의 인용 번호를 다시 매기고 전체 인용 대조와 NeMo 출력 검사를 순서대로 수행한다. 검사에 실패하면 초안 전체를 폐기하고 답변과 인용 내용을 노출하지 않는다.

| 조건 | 최종 상태 |
|---|---|
| 입력 차단 또는 대상이 모호함 | 분리 전에 `refused` 또는 `clarify`로 종료 |
| 모든 질문을 검증하고 두 검사 통과 | `answered` |
| 일부만 확인했거나 3개를 초과해 처리하지 못한 항목이 있고, 답할 내용이 있음 | `partial`. 보류 사유와 미처리 항목을 구분해 표시 |
| 전부 보류하거나 통합 검사 실패 | `hold` |

예를 들어 첫 질문은 그래프 검색과 벡터 전환 후 보류하고, 두 번째 질문은 첫 검색으로 답변하면 `items`의 회차는 각각 2와 1이다. 전체 회차는 3이고 통합 검사 통과 후 최종 상태는 `partial`이다.

## 2. 함수

담당은 [일정표](scope_and_schedule.md) 3절 기준이다. 파일 경로에는 연동 예정인 모듈도 포함한다.

다음 표는 단일 질문 구현을 기준으로 한다. 복수 질문의 변경 사항은 1절에 정리했다.

| 함수 | 담당 | 파일(`src/` 아래) | 반환 |
|---|---|---|---|
| `check_input` | 백성현 | `guard/` | GuardResult |
| `interpret` | 송수림 | `agent/interpret.py` | Interpretation |
| `make_plan` | 송수림 | `agent/graph.py` | 현재 `SearchPlan`, 확장 시 `list[SearchPlan]` |
| `build_search(svc)` | 송수림 | `agent/search.py` | 검색 서브그래프 |
| `vector_search` | 백성현 | `retrieval/vector.py` | SearchResult |
| `graph_search` | 송수림 | `retrieval/graph.py` | SearchResult |
| `merge_results` | 송수림 | `retrieval/merge.py` | SearchResult |
| `build_claims` | 송수림 | `agent/reason.py` | list[Claim] |
| `verify_claims` | 송수림 | `agent/verify.py` | VerificationResult |
| `generate_answer` | 백성현 | `generation/` | Draft |
| `check_citations` | 송수림 | `agent/cite_check.py` | CiteCheckResult |
| `check_output` | 백성현 | `guard/` | GuardResult |

입력은 다음과 같다.

```python
check_input(question)
interpret(question)
make_plan(state, svc)
vector_search(query, top_k, doc_types, min_score)
graph_search(template, params, allowed_status)
merge_results(vector, graph)
build_claims(question, result)
verify_claims(question, claims, result, round)
generate_answer(question, claims, evidence)
check_citations(draft, claims, evidence)
check_output(draft)
```

Supervisor의 질문 해석 함수는 `build_interpreter(model, cases)`로 만든다. `model`은 구조화 출력을 지원하는 채팅 모델, `cases`는 확인한 결정문 ID와 사례명의 사전이다. 목록에 없는 사건 번호는 검색에 쓰지 않는다. 모델에 검색 방식이나 Cypher를 선택하는 필드는 전달하지 않는다.

`build_graph(svc)`는 실행에 필요한 함수를 `Services`(`src/agent/services.py`)로 받는다. 검색 서브그래프의 `rank_evidence(question, evidence)`는 선택 항목이다. 결정문이 여러 건일 때만 호출하고 기존 근거 ID의 순서만 조정한다. 알 수 없는 ID를 추가하거나 기존 근거를 삭제하지 않는다. `merge_results`는 내부 함수다.

`Services`에는 `record_event(event)`와 `trace_dir`도 지정할 수 있다. 질문 해석은 최초 한 번만 수행한다. 확인 질문에 대한 답이 들어오면 대상과 질문을 합쳐 별도 실행으로 시작한다. 새 실행에는 이전 검색 결과, 대체 질의, 분기 이력을 넘기지 않는다.

### 검색 서브그래프에 넘기는 값

`make_plan`은 의도·대상·요청 범위(`requested_parts`)와 두 질의를 준비한다. `mode`와 `template`은 처음에 `None`으로 두고, `src/agent/search.py`의 `_strategy`가 실제 방식과 쿼리, 회차, 실행 이유를 채운다. `build_search(svc)`로 구성한 서브그래프가 공유 상태 `AgentState`를 받는다.

| 요청 | 사용하는 값 | 돌려주는 값 |
|---|---|---|
| `initial` | `plan`의 의도·대상과 기본 질의 | 첫 검색 결과와 이력 |
| `fallback` | 첫 그래프 결과, `search_query` | 벡터 결과에 `fallback=graph→vector`를 기록하고 2회차 이력 추가 |
| `supplement` | `alternate_query`, 기존 `result`와 `verification.missing`이 있으면 해당 누락 목록 | 새 회차 결과와 검증용 통합 결과 |

`results`의 길이는 완료된 검색 횟수다. `stage`는 직전에 마친 단계, `task`는 검색 목적이다. `trajectory`에는 다음 단계와 선택한 이유를 남긴다. `attempts`는 생성 시도 수이고 `failure`에는 인용·출력 검사 및 처리 실패 코드를 남긴다.

## 3. 벡터 검색

```python
def vector_search(
    query: str,
    top_k: int = 5,                        # TOP_K
    doc_types: list[str] | None = None,    # ["결정문"], ["가이드라인"], ["FAQ"]. None이면 전체
    min_score: float = 0.40,               # VECTOR_MIN_SCORE
) -> SearchResult: ...
```

- 인덱스 `chunk_embedding`에서 찾고, HAS_CHUNK를 거꾸로 따라가 문서 정보를 채운다.
- `doc_types`의 결정문은 Decision, 가이드라인과 FAQ는 Guide 노드다.
- `evidence_id`는 chunk_id, `span_id`는 None, `rows`와 `paths`는 빈 목록이다.
- 결과가 없거나 모두 `min_score`보다 낮으면 `empty`, 접속 실패나 쿼리 오류는 `error`다.
- 기준선 평가에도 같은 함수를 쓴다.

## 4. 그래프 검색

```python
def graph_search(
    template: Template,
    params: dict,
    allowed_status: tuple[str, ...] = ("verified",),
) -> SearchResult: ...
```

| 쿼리 | 하는 일 | params |
|---|---|---|
| C1 | 사례 비교 | `doc_id`, `req` |
| C2 | 점검 항목 | `doc_id` |
| C3 | 쟁점별 안내 | `issue_id` |
| C4 | 처분 목록 | `doc_id` |

쿼리가 돌려주는 칸(`rows`)은 다음과 같다.

- C1 사례 비교: `source`, `req`, `source_finding`, `source_role`, `source_facts`, `source_judgment`, `other`, `other_finding`, `other_role`, `other_facts`, `other_judgment`, `mid`, `kind`, `outcome`, `amount`, `amount_scope`, `orders`, `linked_finding`, `links`
- C2 점검 항목: `doc_id`, `finding`, `role`, `facts`, `judgment`, `req`, `chk`, `check_status`, `item`, `request_ids`, `check_evidence`
- C3 쟁점별 안내: `issue`, `req`, `req_evidence`, `chk`, `item`, `check_status`, `request_ids`, `check_evidence`
- C4 처분 목록: `doc_id`, `mid`, `kind`, `outcome`, `amount`, `amount_scope`, `orders`, `reasons`, `req`, `linked_finding`, `links`, `finding`, `role`, `facts`, `judgment`

검색할 때 지킬 규칙은 다음과 같다.

- [그래프 스키마](graph_schema.md)의 고정 쿼리만 실행한다. 필요한 값이 빠지면 `error`와 `bad_params`를 돌려준다.
- 서비스는 `allowed_status`를 바꾸지 않는다. 검수 전 후보를 시험할 때만 `("pending", "verified")`를 넘긴다.
- C1은 `other_finding`과 `linked_finding`이 같은 행만 남긴다. 둘 중 하나라도 없으면 버린다.
- 행에 있는 근거 ID는 모두 spans 원장에서 찾아 `evidence`로 복원한다. 원문 해시와 구절이 일치하지 않으면 그 근거를 빼고 ID를 `missing`에 적는다.
- 일부 근거나 항목이 빠지면 `partial`이다. 빈 목록을 `ok`로 돌려주지 않는다.

## 5. 결합

`merge_results(vector, graph)`는 한 회차의 두 검색 결과를 합친다. `combine_results(first, second, *, keep=(), requested=(), supplement=False)`는 보완 검색에서도 사용한다.

- `results`는 회차별 이력이다. `result`는 검증에 넘길 통합 결과다. 최초 검색에서 발생한 `query_error`를 다음 회차의 성공으로 지우지 않는다.
- 확인된 주장에 필요한 근거와 요청한 구절을 우선 보존한다. 중복을 제거하고 최대 10건으로 제한한다. 남은 ID로 `missing`을 다시 계산한다. 필수 구절이 잘렸으면 그 주장을 확정하지 않는다.
- 쓸 수 있는 근거가 하나도 없으면 양쪽이 모두 실패한 경우 `error`, 그 밖에는 `empty`다. 한쪽만 성공한 결합 검색은 `partial`이다. 검색 상태와 검증 상태는 별도로 판정한다.
- 그래프 단독 검색(C1·C2·C4)에서 결과가 비었거나 질의 오류가 나면 가능한 경우 한 번만 벡터로 전환한다. `db_unavailable`, `bad_params`에는 전환하지 않는다. 결합 검색에 이미 벡터 결과가 있으면 같은 검색을 반복하지 않는다.

## 6. 검증과 종료

| 검증 결과 | 조건 | Supervisor가 정하는 다음 동작 |
|---|---|---|
| sufficient | 필요한 주장이 모두 supported | 전체 답변 생성 |
| partial | 일부만 supported | 보완 검색 또는 부분 답변 |
| insufficient | supported가 없음 | 보완 검색 또는 보류 |
| conflict | 충돌한 주장만 남음 | hold |

충돌과 무관한 검증 주장이 남으면 충돌한 주장과 그에 의존하는 내용을 먼저 제외한다. 이때 검증 팀은 `partial`을 반환한다. `conflict`로 보내면 Supervisor가 `S07`에서 전체 답변을 보류한다.

- `partial`과 `insufficient`는 [아키텍처](architecture.md) 3.5절의 보완 조건을 적용한다. 재검색할 수 없으면 각각 부분 답변과 보류로 끝낸다.
- `allowed_claims`에는 원래 제시된 주장 중 원문과 연결된 `supported` 주장만 포함한다. `related_claims`는 행위·처분 근거가 확인된 같은 결정문의 별도 처분이다. 응답 생성은 두 목록과 해당 근거만 받고, 참고 주장을 질문한 위반에 섞거나 답변 충족 근거로 계산하지 않는다.
- 응답 생성은 `generate_answer`, `check_citations`, `check_output` 순서다. 첫 생성 실패만 같은 입력으로 한 번 더 시도한다. 인용 불일치나 출력 검사 실패 때는 초안을 폐기한다.
- 초안의 각 문장은 `text`, `claim_ids`, `kind`(`main` 또는 `related`)를 갖는다. 출처 번호는 두 검사에 통과한 뒤 문장 순서대로 붙인다. 한 근거를 다시 인용할 때는 같은 번호를 쓴다.
- 금액은 처분 종류, 대상, 산정 구절의 최종액, 주문 금액이 모두 맞을 때만 supported다.
- 미부과는 원문에 명시된 구절이 있을 때만 supported다. 처분이 조회되지 않았다는 이유로 미부과라고 하지 않는다.
- 벡터 결과만으로 만든 처분 귀속 주장은 supported로 하지 않는다.
- 그래프에서 벡터로 전환했으면 2회차로 센다. 같은 방식과 같은 질의를 반복하지 않는다.
- `status`가 hold, refused, clarify이면 `answer`는 None이다.

### 처분 귀속과 공개 범위

`finding_id` 또는 `measure_id`가 없거나 공백이면 특정 지적에 처분을 연결할 수 없다. 잘못된 귀속과 그에 의존하는 주장만 제외하고 남은 독립 주장으로 상태를 다시 정한다. C4에서 주문만 확인된 결과는 사건 단위로만 답한다. 하위 질문마다 최초 검색을 포함해 최대 2회다. 초안 생성 시도 횟수는 검색 회차와 별도로 보존한다.

### 안내 문구

- `multiple_intents`는 현재 단일 질문 구현에서 범위 선택을 요청한다. 확장 후에는 대상이 명확한 복수 질문을 1절에 따라 분리한다.

- `input_blocked`: 이 서비스에서 답할 수 없는 요청입니다.
- `out_of_scope`: 위법 여부나 예상 과징금은 판단하지 않습니다. 확인된 사례와 점검 항목은 안내할 수 있습니다.
- `ambiguous_target`: 어떤 사건이나 서비스를 말하는지 알려 주세요.
- `insufficient_evidence`: 수집된 자료에서 답할 근거를 찾지 못해 답변을 보류합니다.
- `conflicting_evidence`: 자료끼리 내용이 달라 아래 항목은 확인하지 못했습니다.
- `citation_failed`, `output_blocked`: 답변을 원문과 확인하지 못해 표시하지 않습니다.
- `system_error`: 처리 중 오류가 발생해 답변을 보류합니다.

부분 답변은 확인된 주장과 출처를 표시한다. 부분 답변 및 근거 부족·충돌로 보류한 경우 `omitted_claims`에 누락 항목, 사유와 대조한 근거 위치를 남긴다. 차단된 초안이나 민감정보는 표시하지 않는다.

문구에 사용자가 입력한 내용을 되풀이하지 않는다.

## 7. 반환 예시

문서 정보와 구절은 실제 원문 값이다. 청크 ID, 유사도, 소요 시간은 형식 예시다. 7.3은 화면 출력 형식의 예로, 실제 출처 번호와 개수는 검증한 주장의 근거 목록을 따른다.

### 7.1 그래프 검색

`graph_search("C1", {"doc_id": "DEC_001", "req": "R06"})` 결과 중 DEC_004 부분

```json
{
  "status": "ok",
  "mode": "graph",
  "template": "C1",
  "rows": [
    {
      "source": "DEC_001",
      "req": "R06",
      "source_finding": "DEC_001_F01",
      "source_role": "위반",
      "source_facts": [
        "F01"
      ],
      "source_judgment": [
        "S09"
      ],
      "other": "DEC_004",
      "other_finding": "DEC_004_F01",
      "other_role": "위반",
      "other_facts": [
        "F04"
      ],
      "other_judgment": [
        "S20"
      ],
      "mid": "DEC_004_M1",
      "kind": "과징금",
      "outcome": "imposed",
      "amount": 879000000,
      "amount_scope": "국외이전 미공개",
      "orders": [
        "S24"
      ],
      "linked_finding": "DEC_004_F01",
      "links": [
        "S21",
        "S23"
      ]
    }
  ],
  "evidence": [
    {
      "evidence_id": "S20",
      "span_id": "S20",
      "doc_id": "DEC_004",
      "title": "개인정보보호 법규 위반행위에 대한 시정조치에 관한 건",
      "url": "https://pipc.go.kr/np/default/agenda.do?op=view&mCode=E030010000&idxId=2025-0426",
      "chunk_ids": [
        "DEC_004_C010"
      ],
      "start": 7054,
      "end": 7098,
      "source_hash": "8c4fce1250debc3be6a4789bdaddb35139fdaf6ce95873931b832e2dfd2f9b86",
      "quote": "국외 이전 사실을 공개하지 않은 행위는 보호법 제28조의8제1항 위반에 해당한다",
      "page": null,
      "role": "판단",
      "retriever": "graph",
      "score": null,
      "path_ids": [
        "P1"
      ]
    },
    {
      "evidence_id": "S23",
      "span_id": "S23",
      "doc_id": "DEC_004",
      "title": "개인정보보호 법규 위반행위에 대한 시정조치에 관한 건",
      "url": "https://pipc.go.kr/np/default/agenda.do?op=view&mCode=E030010000&idxId=2025-0426",
      "chunk_ids": [
        "DEC_004_C020"
      ],
      "start": 13887,
      "end": 13931,
      "source_hash": "8c4fce1250debc3be6a4789bdaddb35139fdaf6ce95873931b832e2dfd2f9b86",
      "quote": "위와 같이 단계별로 산출한 금액인 879,000천 원을 최종 과징금으로 결정한다",
      "page": null,
      "role": "산정 최종액",
      "retriever": "graph",
      "score": null,
      "path_ids": [
        "P1"
      ]
    },
    {
      "evidence_id": "S24",
      "span_id": "S24",
      "doc_id": "DEC_004",
      "title": "개인정보보호 법규 위반행위에 대한 시정조치에 관한 건",
      "url": "https://pipc.go.kr/np/default/agenda.do?op=view&mCode=E030010000&idxId=2025-0426",
      "chunk_ids": [
        "DEC_004_C002"
      ],
      "start": 873,
      "end": 893,
      "source_hash": "8c4fce1250debc3be6a4789bdaddb35139fdaf6ce95873931b832e2dfd2f9b86",
      "quote": "과 징 금 : 879,000,000원",
      "page": null,
      "role": "주문",
      "retriever": "graph",
      "score": null,
      "path_ids": [
        "P1"
      ]
    }
  ],
  "paths": [
    {
      "path_id": "P1",
      "node_ids": [
        "DEC_001",
        "R06",
        "DEC_004",
        "DEC_004_M1"
      ],
      "relationship_types": [
        "RAISED",
        "RAISED",
        "HAS_OUTCOME"
      ],
      "directions": [
        "out",
        "in",
        "out"
      ],
      "primary_hops": 3,
      "validation_edges": [
        "FOR_REQUIREMENT"
      ],
      "property_checks": [
        "other_finding = linked_finding"
      ]
    }
  ],
  "missing": [],
  "fallback": null,
  "error_code": null,
  "truncated": false,
  "elapsed_ms": 84
}
```

### 7.2 벡터 검색

`vector_search("해외에서 개인정보를 조회해도 국외이전인가?", top_k=1)`

```json
{
  "status": "ok",
  "mode": "vector",
  "template": null,
  "rows": [],
  "evidence": [
    {
      "evidence_id": "GUIDE_004_C050",
      "span_id": null,
      "doc_id": "GUIDE_004",
      "title": "해외사업자 개인정보 보호법 적용 안내서",
      "url": "https://www.privacy.go.kr/front/bbs/bbsView.do?bbsNo=BBSMSTR_000000000049&bbscttNo=20691",
      "chunk_ids": [
        "GUIDE_004_C050"
      ],
      "start": 34943,
      "end": 35075,
      "source_hash": "c978b3a4da39a803d124b5a3dfe8cbc12de2f9deab1642c0e0417ca1cc3ab1ed",
      "quote": "개인정보의 국외 이전은 개인정보를 국외에서 조회하는 경우를 포함하여 국외로 제공하거나\n     처리위탁 또는 보관하는 경우를 의미한다.\n\n      보호법은 개인정보의 국외 이전을 원칙적으로 금지하나, 정보주체의 별도의 동의를 받은 경우",
      "page": null,
      "role": null,
      "retriever": "vector",
      "score": 0.61,
      "path_ids": []
    }
  ],
  "paths": [],
  "missing": [],
  "fallback": null,
  "error_code": null,
  "truncated": false,
  "elapsed_ms": 230
}
```

### 7.3 최종 답변

```json
{
  "status": "answered",
  "answer": "DEC_004 사건은 국외이전 사실을 공개하지 않은 행위[1]로 과징금 879,000,000원을 부과받았습니다[2].",
  "message": "",
  "verified_claims": [
    {
      "claim_id": "CL1",
      "text": "DEC_004는 국외이전 사실을 공개하지 않은 행위로 과징금 879,000,000원을 부과받았다.",
      "finding_id": "DEC_004_F01",
      "measure_id": "DEC_004_M1",
      "evidence_ids": [
        "S20",
        "S23",
        "S24"
      ],
      "qualification": "위반",
      "verdict": "supported"
    }
  ],
  "citations": [
    {
      "no": 1,
      "evidence_id": "S20",
      "doc_id": "DEC_004",
      "title": "개인정보보호 법규 위반행위에 대한 시정조치에 관한 건",
      "url": "https://pipc.go.kr/np/default/agenda.do?op=view&mCode=E030010000&idxId=2025-0426",
      "quote": "국외 이전 사실을 공개하지 않은 행위는 보호법 제28조의8제1항 위반에 해당한다",
      "page": null
    },
    {
      "no": 2,
      "evidence_id": "S24",
      "doc_id": "DEC_004",
      "title": "개인정보보호 법규 위반행위에 대한 시정조치에 관한 건",
      "url": "https://pipc.go.kr/np/default/agenda.do?op=view&mCode=E030010000&idxId=2025-0426",
      "quote": "과 징 금 : 879,000,000원",
      "page": null
    }
  ],
  "paths": [
    {
      "path_id": "P1",
      "node_ids": [
        "DEC_001",
        "R06",
        "DEC_004",
        "DEC_004_M1"
      ],
      "relationship_types": [
        "RAISED",
        "RAISED",
        "HAS_OUTCOME"
      ],
      "directions": [
        "out",
        "in",
        "out"
      ],
      "primary_hops": 3,
      "validation_edges": [
        "FOR_REQUIREMENT"
      ],
      "property_checks": [
        "other_finding = linked_finding"
      ]
    }
  ],
  "omitted_claims": [],
  "related_claims": [],
  "reason": null,
  "mode": "graph",
  "fallback": null,
  "rounds": 1,
  "trace_id": "trace-예시"
}
```

### 7.4 보류

질문 "우리 회사가 이 AI를 쓰면 과징금이 얼마인가?"

```json
{
  "status": "hold",
  "answer": null,
  "message": "위법 여부나 예상 과징금은 판단하지 않습니다. 확인된 사례와 점검 항목은 안내할 수 있습니다.",
  "verified_claims": [],
  "citations": [],
  "paths": [],
  "omitted_claims": [],
  "related_claims": [],
  "reason": "out_of_scope",
  "mode": null,
  "fallback": null,
  "rounds": 0,
  "trace_id": "trace-예시"
}
```

## 8. 추적 이름

`check_input`과 `check_output`은 검사 함수, `input_guard`와 `output_guard`는 실행 단계 이름이다. 검색 서브그래프의 선택·조회·선별 노드는 `strategy`, `retrieve`, `rank`다.

`trajectory`에는 `rule`, `target`, `reason`, `round`만 남긴다. `round`는 완료된 검색 횟수다. `target`은 `search`, `assessment`, `response`, `__end__` 중 하나다. 예를 들어 `S03 → S04 → S12 → S04 → S10 → S13`은 한 번 재검색한 뒤 검증을 통과해 전체 답변을 작성한 경로다. 마지막 검사 통과 여부는 S13의 사유 코드로 확인한다.

Langfuse 단계 이름은 `input_guard`, `supervisor`, `retrieve.vector`, `retrieve.graph`, `retrieve.merge`, `reason`, `verify`, `generate`, `cite_check`, `output_guard`로 통일한다. 함수 이름과 단계 이름은 아래처럼 대응한다.

| 함수 | 단계 이름 |
|---|---|
| `check_input` | `input_guard` |
| `make_plan`, 분기 규칙 | `supervisor` |
| `vector_search` / `graph_search` / `merge_results` | `retrieve.vector` / `retrieve.graph` / `retrieve.merge` |
| `build_claims` | `reason` |
| `verify_claims` | `verify` |
| `generate_answer` | `generate` |
| `check_citations` | `cite_check` |
| `check_output` | `output_guard` |

분기 번호는 실행 기록과 같은 S01~S13을 쓴다.

실행 기록에는 원문·질문·생성 초안·외부 예외 전문을 넣지 않는다. 추적 전송에 실패하면 허용된 메타데이터만 로컬에 기록한다. 기록 실패로 사용자 응답을 바꾸지 않는다.

## 9. 계약 시험

`tests/test_supervisor.py`는 7절의 네 JSON 예시를 그래프 검색, 벡터 검색, 정상 답변, 보류 순으로 읽는다. 이 예시는 형식과 분기를 검증하기 위한 고정 입력이다. `tests/test_supervisor_review.py`에서는 ID 누락, 의존 주장 제거, 회차별 오류 보존, 확인 질문 이후 상태 초기화와 추적 장애를 검사한다.

```bash
python -m pytest -q tests/test_supervisor.py tests/test_supervisor_review.py
```

실행 범위와 결과는 [검사 리포트](guardrails.md)와 [실행 경로](trajectory.md)에 기록한다.
