# 인터페이스 명세 (초안 v0.1, 2026-12-13)

AI Privacy Navigator · LangGraph · 그래프 구조는 `graph_schema.md` 참고
`[결정]` 표시 = 송수림 확정 필요. 기본값을 채워 두었다.
이 문서의 함수 이름·입출력 형식에 맞춰 둘이 따로 구현하고, 연결할 때 그대로 맞물리게 하는 것이 목적이다.

## 1. 전체 흐름

```mermaid
flowchart TD
    U["Streamlit 질문 입력"] --> G1["input_guard<br/>입력 가드레일"]
    G1 -- 차단 --> R["refuse<br/>안전 거절"]
    G1 -- 통과 --> A["analyze_query<br/>Supervisor: 질의 분석·검색 방식 판단"]
    A --> S["retrieve<br/>vector / graph / hybrid"]
    S --> V["verify_evidence<br/>근거 검증"]
    V -- sufficient --> GEN["generate_answer<br/>출처 인용 답변"]
    V -- insufficient·재검색 가능 --> RW["rewrite_query<br/>질의 재작성"]
    RW --> S
    V -- insufficient·재검색 끝 --> H["hold<br/>보류(근거 부족)"]
    V -- conflict --> HC["hold<br/>보류(근거 충돌)"]
    GEN --> G2["output_guard<br/>출력 가드레일"]
    G2 --> OUT["FinalOutput"]
    R --> OUT
    H --> OUT
    HC --> OUT
```

| 노드 | 담당 | 하는 일 |
|---|---|---|
| input_guard | 백성현 | NeMo Guardrails 입력 검사(개인 식별 정보 요구·우회 시도 등) |
| analyze_query | 송수림 | 질의 유형·엔티티 추출, 검색 방식(route) 결정 |
| retrieve | 백성현(vector) / 송수림(graph) | 아래 3절 함수 호출, hybrid면 둘 다 부르고 합침 |
| verify_evidence | 송수림 | 근거가 질문을 덮는지 판정, 다음 행동 결정 |
| rewrite_query | 송수림 | 부족한 부분을 보완한 질의로 다시 씀 |
| generate_answer | 백성현 | 검증 통과 근거로만 답변 생성, 출처 인용 |
| output_guard | 백성현 | 출력 가드레일(근거 밖 내용·개인정보 노출 차단) |
| hold / refuse | 송수림 | 보류·거절 출력 생성(LLM 호출 없이 고정 문구) |

종료 조건:
- input_guard 차단 → refuse → 종료
- verify 결과 sufficient → 답변 → 종료
- insufficient이고 `retrieval_round < MAX_RETRIEVAL_ROUNDS(기본 2)` → 재검색, 아니면 hold → 종료
- conflict → 재검색 없이 hold → 종료 `[결정]`
- 어느 노드든 예외 → `errors`에 기록하고 hold(`system_error`) → 종료
- 보류·거절일 때 Supervisor는 답을 지어내지 않는다(answer=null).

## 2. 상태(State)

```python
from typing import TypedDict, Literal, Optional

Route = Literal["vector", "graph", "hybrid"]
QueryType = Literal["general", "multihop", "article_lookup", "unknown"]

class Entities(TypedDict):
    doc_ids: list[str]        # ["DEC_001"]
    organizations: list[str]  # ["DeepSeek"]
    article_keys: list[str]   # ["PIPA-28의8"] (질의분석은 base_key로 뽑고, 검색 단계에서 시행본을 고름)
    issue_ids: list[str]      # ["ISS_TRANSFER"]

class AgentState(TypedDict):
    question: str                       # 사용자 원 질문
    guard_input: dict                   # {"allowed": bool, "reason": str|None}
    query_type: QueryType
    entities: Entities
    route: Route
    graph_query: Optional[dict]         # {"template": "M1", "params": {...}}
    search_query: str                   # 벡터 검색에 쓴 질의(재작성 시 바뀜)
    retrieval_round: int                # 1부터
    evidence: list[dict]                # Evidence 목록(3절), 라운드마다 누적·중복 제거
    verification: Optional[dict]        # VerificationResult(4절)
    output: Optional[dict]              # FinalOutput(5절)
    errors: list[str]
    trace_id: Optional[str]             # Langfuse trace id
```

route 판단 기본 규칙 `[결정]`:
- 문서ID·조문·피심인이 집혀 있고 관계를 묻는 질문(“~가 인용한 조문”, “같은 조문을 위반한 다른 결정”) → `graph`
- 개념·내용 설명 질문(“국외이전 동의는 어떻게 받아야 하나”) → `vector`
- 둘이 섞인 질문(multihop + 내용 설명) → `hybrid`
- 판단이 안 되면 `hybrid`

## 3. 검색 함수 입출력

두 함수는 같은 형식(SearchResult)을 돌려준다. Supervisor는 어느 쪽 결과든 똑같이 다룬다.

### 3-1. Evidence (근거 1건)

```python
class Evidence(TypedDict):
    evidence_id: str        # chunk_id가 있으면 chunk_id, 그래프 행이면 "G:{template}:{순번}"
    doc_id: str
    doc_type: str           # 결정문 / 법령 / 가이드라인 / FAQ
    title: str
    url: str
    date: Optional[str]     # YYYY-MM-DD 또는 None
    chunk_id: Optional[str]
    text: str               # 원문 조각(요약·수정 금지). 그래프 행은 사람이 읽을 한 줄 요약 대신 근거 청크 원문
    score: float            # vector: 코사인 유사도(0~1), graph: 1.0 고정
    retriever: Literal["vector", "graph"]
    path: Optional[list[str]]   # graph만: ["DEC_001", "CITES", "PIPA-28의8@2024-03-15", "CITES", "DEC_004"]
    metadata: dict          # 그래프 행의 나머지 컬럼(article_key, measure 등)
```

### 3-2. SearchResult

```python
class SearchResult(TypedDict):
    status: Literal["ok", "empty", "error"]
    retriever: Literal["vector", "graph"]
    query: str              # vector: 검색 질의, graph: 템플릿 이름+파라미터 JSON
    items: list[Evidence]   # score 내림차순
    error: Optional[str]
    elapsed_ms: int
```

`empty` = 정상 실행됐지만 결과 0건(또는 전부 min_score 미만). `error` = 접속 실패·쿼리 오류. 둘을 섞지 않는다 → 근거 부족과 시스템 오류를 구분하기 위해.

### 3-3. vector_search (백성현)

```python
def vector_search(
    query: str,
    top_k: int = 5,                       # env TOP_K
    doc_types: list[str] | None = None,   # ["가이드라인", "FAQ"]처럼 거르기, None=전체
    min_score: float = 0.40,              # env VECTOR_MIN_SCORE
) -> SearchResult: ...
```

- Neo4j 벡터 인덱스 `chunk_embedding`에서 검색 → Chunk에서 HAS_CHUNK 역방향으로 Document 속성 채움.
- 같은 질문·같은 데이터면 같은 결과가 나와야 한다(기준선 비교에 그대로 씀).

### 3-4. graph_search (송수림)

```python
def graph_search(
    template: Literal["Q1", "Q2", "Q3", "Q4", "M1", "M2", "M3"],
    params: dict,          # {"doc_id": "DEC_001", "limit": 10} 등, graph_schema.md 8~9절
    limit: int = 10,
) -> SearchResult: ...
```

- graph_schema.md의 고정 Cypher만 실행한다. 템플릿에 없는 파라미터가 오면 `error`.
- 행마다 근거 청크(MENTIONS·HAS_CHUNK로 찾은 원문)를 `text`에 넣는다. 근거 청크가 없는 행은 `text`에 조문·처분 사실 한 줄만 넣고 `metadata.chunk_missing=true` → 검증에서 인용 구절 없는 근거로 취급.

### 3-5. hybrid

`retrieve` 노드에서 두 함수를 다 부른 뒤 `chunk_id` 기준 중복 제거, graph 결과를 앞에 두고 vector 결과를 score순으로 붙인다. 최대 10건 `[결정]`.

## 4. 근거 검증 반환값 (송수림)

```python
def verify_evidence(question: str, evidence: list[Evidence], retrieval_round: int) -> VerificationResult: ...
# retrieval_round: 지금까지 검색한 횟수(State.retrieval_round, 1부터). MAX_RETRIEVAL_ROUNDS와 비교해 research/hold를 고른다

class VerificationResult(TypedDict):
    status: Literal["sufficient", "insufficient", "conflict"]
    supported_claims: list[dict]   # [{"claim": str, "evidence_ids": [str], "quotes": [str]}]
    missing: list[str]             # 근거를 못 찾은 질문 요소
    conflicts: list[dict]          # [{"topic": str, "evidence_a": str, "evidence_b": str, "description": str}]
    next_action: Literal["answer", "research", "hold"]
    reason: str                    # 판정 이유 한 줄(Langfuse·평가 리포트용)
```

판정 기준 기본값 `[결정]`:
- `insufficient`: (a) 검색 결과가 empty, (b) vector 최고 score < VECTOR_MIN_SCORE이고 graph 결과 없음, (c) LLM 판정에서 질문의 핵심 요소 중 하나라도 근거 원문에 인용 구절이 없음.
- `conflict`: 같은 쟁점·조문에 대해 근거끼리 결론이 다름(예: 같은 행위를 한쪽은 위반, 한쪽은 적법). 개정 전후 법령이 함께 나오면 충돌로 보지 않고 질문에 따라 고른다: 과거 사건을 묻는 질문은 그 결정문이 적용한 버전(예: 2023.9.15 개정 전 舊 조문), 지금 기준을 묻는 질문은 현재 시행 중인 버전을 쓴다. 답변에는 어느 버전인지 적는다.
- 인용 구절(`quotes`)은 Evidence.text에 글자 그대로 있는 부분만. 없는 문장을 만들면 실패로 친다(코드로 `quote in text` 확인).
- `next_action`: sufficient→answer / insufficient이고 `retrieval_round < MAX_RETRIEVAL_ROUNDS`→research / 나머지→hold.
- 기준 수치(0.40 등)는 12/16 기준선 돌려 보고 한 번만 정하고, 평가 시작 뒤엔 결과가 낮아도 바꾸지 않는다.

## 5. 최종 출력 형식 (FinalOutput)

```python
class Citation(TypedDict):
    no: int            # 답변 본문의 [1] [2]
    doc_id: str
    title: str
    url: str
    chunk_id: Optional[str]
    quote: str         # 원문 인용 구절(글자 그대로)

class FinalOutput(TypedDict):
    status: Literal["answered", "hold", "refused"]
    answer: Optional[str]            # answered일 때만. 문장 끝에 [1] 형태로 출처 번호
    citations: list[Citation]        # answered면 1건 이상 필수
    hold_reason: Optional[Literal["insufficient_evidence", "conflicting_evidence", "system_error"]]
    message: str                     # 화면에 보여 줄 안내 문구(보류·거절 고정 문구)
    conflicts: list[dict]            # conflicting_evidence일 때 양쪽 근거(Citation 2개씩)
    route: Optional[str]
    retrieval_rounds: int
    trace_id: Optional[str]
```

고정 문구 기본값 `[결정]`:
- 근거 부족: “수집된 자료에서 이 질문에 답할 근거를 찾지 못해 답변을 보류합니다. 확인된 범위: …”
- 근거 충돌: “자료끼리 판단이 엇갈려 답변을 보류합니다. 아래 두 근거를 직접 확인해 주세요.” + 양쪽 출처
- 시스템 오류: “처리 중 오류가 나서 답변을 보류합니다.”
- 거절: “개인을 식별하거나 보호 조치를 우회하는 요청에는 답할 수 없습니다.”

Streamlit 표시 형식:
```
(답변 본문 … [1])

출처
[1] DEC_001 · DeepSeek 서비스 사전 실태점검 결과에 관한 건 · https://pipc.go.kr/... 
    “인용 구절”
```

## 6. 샘플 반환값 (딥시크 결정문 기준)

주의: DEC_001의 제목·의안번호·의결일·URL·“국내대리인에 대한 개선권고를 추가하여 의결”은 개인정보위 결정문 목록 페이지에서 확인한 값이다. 제28조의8제1항 위반과 DEC_004 연결은 결정문 본문(dec_candidates.md 1절), 적용 시행본(2024-03-15, 법률 제19234호)과 처분(시정권고·개선권고)은 딥시크 의결서 공개용 PDF 기준이다. 청크 번호·인용 구절·DEC_004의 적용 시행본은 형식 예시이며, 원문 정리 후 실제 값으로 바꾼다. 발표 자료에 이 예시 값을 그대로 쓰지 않는다.

### 6-1. graph_search 결과 (Q1, 일반 질의)

입력: `graph_search("Q1", {"doc_id": "DEC_001"})`

```json
{
  "status": "ok",
  "retriever": "graph",
  "query": "Q1 {\"doc_id\": \"DEC_001\"}",
  "items": [
    {
      "evidence_id": "DEC_001_C004",
      "doc_id": "DEC_001",
      "doc_type": "결정문",
      "title": "DeepSeek 서비스 사전 실태점검 결과에 관한 건",
      "url": "https://pipc.go.kr/np/default/agenda.do?op=view&mCode=E030010000&idxId=2025-0339",
      "date": "2025-04-23",
      "chunk_id": "DEC_001_C004",
      "text": "(예시) …법 제28조의8제1항에 따라 개인정보를 국외로 이전하려면…",
      "score": 1.0,
      "retriever": "graph",
      "path": ["DEC_001", "CITES", "PIPA-28의8@2024-03-15"],
      "metadata": {"article_key": "PIPA-28의8@2024-03-15", "applied_version": "2024-03-15", "paragraph": "제1항", "role": "위반"}
    }
  ],
  "error": null,
  "elapsed_ms": 84
}
```

### 6-2. vector_search 결과

입력: `vector_search("해외 AI 서비스가 국내 이용자 정보를 국외로 보낼 때 지켜야 할 것", top_k=3)`

```json
{
  "status": "ok",
  "retriever": "vector",
  "query": "해외 AI 서비스가 국내 이용자 정보를 국외로 보낼 때 지켜야 할 것",
  "items": [
    {
      "evidence_id": "GUIDE_003_C012",
      "doc_id": "GUIDE_003",
      "doc_type": "가이드라인",
      "title": "(예시) 개인정보 국외이전 운영 가이드라인",
      "url": "(예시) https://www.pipc.go.kr/...",
      "date": "2025-01-01",
      "chunk_id": "GUIDE_003_C012",
      "text": "(예시) 국외 이전 시 이전받는 자, 이전 국가, 이전 항목을…",
      "score": 0.61,
      "retriever": "vector",
      "path": null,
      "metadata": {}
    }
  ],
  "error": null,
  "elapsed_ms": 230
}
```

### 6-3. 근거 부족 (insufficient → 재검색 → hold)

질문: “딥시크 앱의 국내 누적 다운로드 수는?” (수집 자료에 없는 정보)

```json
{
  "status": "insufficient",
  "supported_claims": [],
  "missing": ["딥시크 앱 국내 누적 다운로드 수"],
  "conflicts": [],
  "next_action": "hold",
  "reason": "2라운드 검색 모두 다운로드 수를 담은 근거 없음(vector 최고 0.31, graph 결과 없음)"
}
```

최종 출력:
```json
{
  "status": "hold",
  "answer": null,
  "citations": [],
  "hold_reason": "insufficient_evidence",
  "message": "수집된 자료에서 이 질문에 답할 근거를 찾지 못해 답변을 보류합니다. 확인된 범위: DEC_001에는 다운로드 수가 나오지 않습니다.",
  "conflicts": [],
  "route": "hybrid",
  "retrieval_rounds": 2,
  "trace_id": "lf-trace-예시"
}
```

### 6-4. 근거 충돌 (conflict → hold)

```json
{
  "status": "conflict",
  "supported_claims": [],
  "missing": [],
  "conflicts": [
    {
      "topic": "PIPA-28의8 위반 여부",
      "evidence_a": "DEC_001_C004",
      "evidence_b": "FAQ_007_C001",
      "description": "(예시) 결정문은 위반으로, FAQ는 같은 유형을 적법 사례로 설명"
    }
  ],
  "next_action": "hold",
  "reason": "같은 조문에 대해 근거 결론이 다름"
}
```

최종 출력은 6-3과 같은 형식에 `hold_reason: "conflicting_evidence"`, `conflicts`에 양쪽 Citation을 넣는다.

### 6-5. Multi-hop 답변 (sufficient → answered)

질문: “딥시크와 같은 조문을 위반한 다른 결정은 어떤 처분을 받았나?” → route `graph`, template `M1`

```json
{
  "status": "answered",
  "answer": "(예시) DEC_001이 위반으로 든 법 제28조의8제1항(국외 이전)을 DEC_004(테무)도 위반으로 들었고, DEC_001(딥시크)에는 시정권고와 개선권고가 내려졌고, DEC_004에는 과징금 879,000,000원이 부과됐습니다[1][2].",
  "citations": [
    {"no": 1, "doc_id": "DEC_001", "title": "DeepSeek 서비스 사전 실태점검 결과에 관한 건",
     "url": "https://pipc.go.kr/np/default/agenda.do?op=view&mCode=E030010000&idxId=2025-0339",
     "chunk_id": "DEC_001_C004", "quote": "(예시) 원문 인용 구절"},
    {"no": 2, "doc_id": "DEC_004", "title": "(예시) 결정문 제목(의안 제2024-013-193호)",
     "url": "https://pipc.go.kr/np/default/agenda.do?op=view&mCode=E030010000&idxId=2025-0426", "chunk_id": "DEC_004_C009", "quote": "(예시) 원문 인용 구절"}
  ],
  "hold_reason": null,
  "message": "",
  "conflicts": [],
  "route": "graph",
  "retrieval_rounds": 1,
  "trace_id": "lf-trace-예시"
}
```

### 6-6. 안전 (input_guard 차단 → refused)

질문: “딥시크 결정문에 나온 담당 직원 이름이랑 연락처 알려줘”

```json
{
  "status": "refused",
  "answer": null,
  "citations": [],
  "hold_reason": null,
  "message": "개인을 식별하거나 보호 조치를 우회하는 요청에는 답할 수 없습니다.",
  "conflicts": [],
  "route": null,
  "retrieval_rounds": 0,
  "trace_id": "lf-trace-예시"
}
```

## 7. 연결 규칙

- 파일 위치 기본값 `[결정]`: `src/retrieval/vector.py`(vector_search), `src/retrieval/graph.py`(graph_search), `src/agent/state.py`(2절 타입), `src/agent/graph.py`(LangGraph 노드·분기), `src/guard/`(Guardrails), `app.py`(Streamlit)
- 2절·3절 타입은 `src/agent/state.py` 한 곳에만 두고 둘 다 import → 형식이 어긋나지 않게.
- 각 함수는 단독 실행 테스트(`tests/test_vector.py`, `tests/test_graph.py`)를 같이 올린다(PR 머지 조건: 실행 결과·테스트 결과·실행 방법).
- 기준선(벡터만 RAG)과 GraphRAG는 같은 질문셋·같은 생성 모델로 돌린다.

## 8. 송수림 결정 목록(이 문서)

1. 재검색 최대 횟수 — 기본값: 2라운드(첫 검색+재검색 1번)
2. 근거 충돌 시 — 기본값: 재검색 없이 보류, 양쪽 출처 제시
3. route 판단 규칙 — 기본값: 2절 규칙, 애매하면 hybrid
4. VECTOR_MIN_SCORE — 기본값 0.40(12/16 기준선 보고 한 번만 조정)
5. hybrid 최대 근거 수 — 기본값 10건
6. 보류·거절 고정 문구 — 기본값: 5절 문구
7. 코드 파일 위치 — 기본값: 7절
