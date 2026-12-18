# 인터페이스 명세

함수 이름과 입출력 형식을 정한다. 처리 흐름은 `architecture.md`, 쿼리 본문과 속성은 `graph_schema.md`를 따른다. 타입은 `src/agent/state.py` 한 곳에만 두고 모두 여기서 가져다 쓴다.

## 1. 공통 타입

```python
from typing import Literal, Optional, TypedDict

Mode = Literal["vector", "graph", "hybrid"]
Template = Literal["C1", "C2", "C3", "C4"]
Role = Literal["위반", "위반 소지"]


class SearchPlan(TypedDict):
    intent: Literal["guide", "case_compare", "case_check", "case_outcome",
                    "general", "out_of_scope", "ambiguous"]
    mode: Optional[Mode]            # 검색하지 않으면 None
    template: Optional[Template]    # vector면 None
    doc_id: Optional[str]           # C1, C2, C4
    req: Optional[str]              # C1. 예: "R06"
    issue_id: Optional[str]         # C3. 예: "ISS_TRANSFER"
    search_query: str               # 벡터 검색에 쓸 문장
    round: int                      # 1 또는 2
    reason: str                     # 이 방식을 고른 이유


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
    rejected: list[dict]            # {"claim_id": str, "reason": str}
    missing: list[str]
    next_action: Literal["answer", "research", "hold"]
    reason: str


class Draft(TypedDict):
    sentences: list[dict]           # {"text": str, "claim_ids": list[str]}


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
    omitted_claims: list[dict]      # partial일 때 뺀 주장과 이유
    reason: Optional[Literal["input_blocked", "out_of_scope", "ambiguous_target",
                             "insufficient_evidence", "conflicting_evidence",
                             "citation_failed", "output_blocked", "system_error"]]
    mode: Optional[Mode]
    fallback: Optional[str]
    rounds: int
    trace_id: Optional[str]


class AgentState(TypedDict):
    question: str
    question_id: Optional[str]      # 평가 문항 ID. 일반 질문은 None
    input_guard: Optional[GuardResult]
    plan: Optional[SearchPlan]
    results: list[SearchResult]     # 라운드마다 추가
    claims: list[Claim]
    verification: Optional[VerificationResult]
    draft: Optional[Draft]
    cite_check: Optional[CiteCheckResult]
    output_guard: Optional[GuardResult]
    output: Optional[FinalOutput]
    errors: list[str]
    trace_id: Optional[str]
```

## 2. 함수

| 함수 | 담당 | 파일(`src/` 아래) | 반환 |
|---|---|---|---|
| `check_input` | 백성현 | `guard/` | GuardResult |
| `make_plan` | 송수림 | `agent/graph.py` | SearchPlan |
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
make_plan(state)
vector_search(query, top_k, doc_types, min_score)
graph_search(template, params, allowed_status)
merge_results(vector, graph)
build_claims(question, result)
verify_claims(question, claims, result, round)
generate_answer(question, claims, evidence)
check_citations(draft, claims, evidence)
check_output(draft)
```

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

- `graph_schema.md`의 고정 쿼리만 실행한다. 필요한 값이 빠지면 `error`와 `bad_params`를 돌려준다.
- 서비스는 `allowed_status`를 바꾸지 않는다. 검수 전 후보를 시험할 때만 `("pending", "verified")`를 넘긴다.
- C1은 `other_finding`과 `linked_finding`이 같은 행만 남긴다. 둘 중 하나라도 없으면 버린다.
- 행에 있는 근거 ID는 모두 spans 원장에서 찾아 `evidence`로 복원한다. 원문 해시와 구절이 일치하지 않으면 그 근거를 빼고 ID를 `missing`에 적는다.
- 일부 근거나 항목이 빠지면 `partial`이다. 빈 목록을 `ok`로 돌려주지 않는다.

## 5. 결합

- `evidence_id`가 같거나 문서와 구간이 같은 근거는 하나로 합친다.
- 그래프 근거를 앞에, 벡터 근거를 유사도순으로 뒤에 둔다. 최대 10건이고, 넘치면 `truncated`를 True로 한다.
- 한쪽만 성공하면 `partial`, 둘 다 0건이면 `empty`, 둘 다 실패하면 `error`다.

## 6. 검증과 종료

| 검증 결과 | 조건 | 다음 동작 |
|---|---|---|
| sufficient | 필요한 주장이 모두 supported | answer |
| partial | 일부만 supported | research 또는 answer |
| insufficient | supported가 없음 | research 또는 hold |
| conflict | 충돌한 주장만 남음 | hold |

- partial은 1회차이고 빠진 근거를 더 찾을 수 있으면 research, 아니면 answer다.
- insufficient는 1회차면 research, 2회차면 hold다.
- 금액은 처분 종류, 대상, 산정 구절의 최종액, 주문 금액이 모두 맞을 때만 supported다.
- 미부과는 원문에 명시된 구절이 있을 때만 supported다. 처분이 조회되지 않았다는 이유로 미부과라고 하지 않는다.
- 벡터 결과만으로 만든 처분 귀속 주장은 supported로 하지 않는다.
- 그래프에서 벡터로 전환했으면 2회차로 센다. 같은 방식과 같은 질의를 반복하지 않는다.
- `status`가 hold, refused, clarify이면 `answer`는 None이다.

### 안내 문구

- `input_blocked`: 이 서비스에서 답할 수 없는 요청입니다.
- `out_of_scope`: 위법 여부나 예상 과징금은 판단하지 않습니다. 확인된 사례와 점검 항목은 안내할 수 있습니다.
- `ambiguous_target`: 어떤 사건이나 서비스를 말하는지 알려 주세요.
- `insufficient_evidence`: 수집된 자료에서 답할 근거를 찾지 못해 답변을 보류합니다.
- `conflicting_evidence`: 자료끼리 내용이 달라 답변을 보류합니다.
- `citation_failed`, `output_blocked`: 답변을 원문과 확인하지 못해 표시하지 않습니다.
- `system_error`: 처리 중 오류가 발생해 답변을 보류합니다.

문구에 사용자가 입력한 내용을 되풀이하지 않는다.

## 7. 반환 예시

문서 정보와 구절은 실제 원문 값이다. 청크 ID, 유사도, 소요 시간은 형식 예시다.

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
  "reason": "out_of_scope",
  "mode": null,
  "fallback": null,
  "rounds": 0,
  "trace_id": "trace-예시"
}
```

## 8. 추적 이름

Langfuse 단계 이름은 `input_guard`, `supervisor`, `retrieve.vector`, `retrieve.graph`, `retrieve.merge`, `reason`, `verify`, `generate`, `cite_check`, `output_guard`로 통일한다.

## 9. 시험

- 함수마다 `tests/`에 단독 시험을 둔다. 상대 기능이 끝나기 전에는 7절 예시를 모의 반환값으로 쓴다.
- 그래프 검색은 정상, 필요한 값 누락, 0건, DB 장애를 각각 확인한다.
- 검증은 금액 변조, 다른 판단의 처분 연결, 소지를 위반으로 바꾼 경우를 막는지 확인한다.
