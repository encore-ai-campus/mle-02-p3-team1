# Langfuse 실행 추적

- 목적: 하나의 실행에서 질문 검사, 검색, 검증, 생성, 종료까지 어떤 단계를 거쳤는지 메타데이터만 기록.
- 기준: 최신 팀 `docs/interface_spec.md` 1·2·8절, `docs/architecture.md` 3.4·8절 (main 3ab88af).
- 구현 위치: `src/trace/`. 기존 `src/observability/`의 import 및 실행 명령도 호환용으로 유지.
- Supervisor 전체 동작이 아직 main에 반영되지 않았으므로 본 모듈은 실행 추적 기능 및 이벤트 연결점의 구현. 실제 Services에서 발행하는 이벤트의 상세 스키마·사유 코드와 연동 시험은 팀 구현 후 확정 필요.

## 1. 파일 구성

| 경로 | 역할 |
|---|---|
| `src/trace/langfuse_trace.py` | Trace ID, 단계별 기록, 분기 이벤트, Langfuse 전송 및 로컬 실패 기록 |
| `src/trace/check_trace.py` | 원격 Observations API v2 또는 로컬 기록 조회 |
| `src/trace/__init__.py` | 공개 import 진입점 |
| `src/observability/*.py` | 기존 경로에 대한 호환 호출 |
| `tests/test_trace.py` | 외부 호출 없는 단위·연동 계약 테스트 |
| `.gitignore` | 개인 로컬 추적 결과 Git 제외 |
| `requirements.txt` | Windows truststore 의존성 추가, 기존 팀 패키지 버전 유지 |

## 2. 전체 흐름

```mermaid
flowchart TD
    A["Request: question_id / trace_id"] --> B["TraceRecorder: 요청별 한 개"]
    B --> C["Supervisor와 Subgraph 실행"]
    C --> D["Services.record_event(event)"]
    D --> E["허용된 메타데이터만 선택"]
    E --> F["동일 Trace에 하위 Span 저장"]
    C --> G["최종 FinalOutput"]
    F --> H["close: 최종 상태·사유·회차"]
    G --> H
    H --> I{"Langfuse 수집 API"}
    I -->|성공| J["delivery=langfuse"]
    I -->|실패| K[".local/langfuse_fallback.jsonl"]
    K -->|쓰기 성공| L["delivery=local"]
    K -->|쓰기 실패| M["delivery=lost"]
```

- 정상 응답 및 보류·거절·실패 응답 모두 동일한 Trace ID로 추적.
- 실행하지 않은 단계는 인위적으로 기록하지 않음.
- 추적 장애는 사용자 응답을 바꾸지 않음. 업무 예외는 그대로 상위 호출자에게 전달.
- 전송·로컬 기록은 실행 종료 시 한 번만 수행. 전송 타임아웃 5초. 장애 시 지연 가능.
- 하나의 recorder를 여러 요청에서 공유하지 않음.

## 3. 최종 팀 연동 방식

### 3.1 요청 및 Trace ID

```python
from src.trace import TraceRecorder, disable_automatic_tracing

# 애플리케이션 시작 시 모델 SDK 생성 전에 실행
disable_automatic_tracing()

# 사용자 요청마다 새로운 recorder 생성
trace = TraceRecorder(
    trace_id=request.get("trace_id"),
    question_id=request.get("question_id"),
    trace_dir=trace_dir,  # None이면 기본 .local/
)
```

| 값 | 어디서 가져오는가 | 자료형·사용 목적 |
|---|---|---|
| `trace_id` | 외부 Request의 선택 필드 | str 또는 None. 유효한 32자리 16진수 ID는 그대로 연결 |
| `question_id` | 팀의 평가 질문·진단 원장 | str 또는 None. 실제 원장에 있는 ID만 기록 |
| `trace_dir` | 운영자가 정한 로컬 기록 디렉터리 | Path, str 또는 None. 기본 저장소 루트 .local |
| `record_event` | 생성한 TraceRecorder 인스턴스 | 호출 가능한 함수. Services에 연결 |

- 외부 Trace ID가 없거나 형식이 유효하지 않으면 새 32자리 ID 발급. 0만 있는 ID 불허. 대문자는 소문자로 정규화.
- 발급된 `trace.trace_id`를 실제 Request 및 반환 FinalOutput에서 같은 값으로 사용. 확인 질문의 후속 요청은 별도 새 실행.
- 실제 코드에서는 raw request 전체를 이벤트로 보내지 않음.

### 3.2 Supervisor의 Services 연결 예시

아래 예시는 공식 Supervisor와 Services가 반영된 뒤 연결할 위치를 설명하기 위한 코드. Services에 필요한 다른 함수 및 정확한 이벤트 발생 지점은 송수림님 구현에 따름.

```python
# 요청마다 실행
with TraceRecorder(
    trace_id=request.get("trace_id"),
    question_id=request.get("question_id"),
    trace_dir=trace_dir,
) as trace:
    # Services의 나머지 필수 호출 함수는 팀 구현에 맞게 전달
    services = Services(..., record_event=trace.record_event, trace_dir=trace_dir)
    app = build_graph(services)
    result = app.invoke({
        "question": request["question"],
        "question_id": request.get("question_id"),
        "trace_id": trace.trace_id,
    })
    output = result["output"]
    trace.close(
        output["status"],
        reason=output.get("reason"),
        rounds=output.get("rounds"),
    )

# output["trace_id"]가 trace.trace_id와 일치하는지 통합 테스트에서 확인
```

- 공식 명세의 PublicResult에는 output 및 trajectory 포함. 원문·질문·초안·검색어를 trace에 전달하지 않음.
- 아래 `record_event`는 최신 명세가 지정한 콜백 이름을 구현하되, 세부 단계 이벤트 필드 정의는 아직 공개된 공식 Services가 없으므로 **제안한 연결 형식**. 팀과 합의할 사항.
- 이벤트가 이미 기록된 경우 PublicResult.trajectory를 다시 넣지 않아 중복 기록을 방지.

### 3.3 이벤트 형식

**A. Supervisor 분기 기록 — 명세의 Decision 그대로 전달**

```python
trace.record_event({
    "rule": "S03",
    "target": "search",
    "reason": "initial",
    "round": 0,
})
```

- rule: 현재 규칙 ID S01~S13.
- target: search, assessment, response, __end__.
- reason: 코드의 고정 허용 목록. 정의되지 않은 자유문장은 unknown으로 변경.
- round: 완료 검색 횟수 0~2 (현재 단일 질문 기준). 복수 질문 확장 시 재검토.
- 위 네 필드를 갖는 Decision은 supervisor 이름의 하위 Span으로 저장.

**B. 개별 실행 단계 — 허용 필드만 전달**

```python
# 예: 그래프 검색이나 검증의 구조화된 결과에서 메타데이터만 추출
trace.record_event({
    "stage": "verify",
    "code": "partial",
    "round": 1,
    "accepted_evidence_ids": ["S20"],
    "rejected_evidence_ids": ["S23"],
    "count": 1,
    "elapsed_ms": 25,
})
```

| 필드 | 의미 |
|---|---|
| stage | 팀 고정 추적 단계명 |
| code / reason | 검사 결과, 검증 상태, 종료 사유 등 허용 코드 |
| mode | vector, graph, hybrid |
| round | 완료 검색 횟수 0~2 |
| attempts | 답변 생성 시도 횟수 0~2. 검색과 독립 |
| fallback | graph→vector |
| count | 근거 등 처리 건수 |
| elapsed_ms | 호출자가 측정한 소요 시간. 없으면 생략 |
| evidence_ids | 검색된 근거 ID |
| accepted_evidence_ids / rejected_evidence_ids | 검증 단계에서 확인한 채택·제외 근거 ID |
| rule / target | Supervisor 분기 기록 시 사용 |
| trace_id | 선택 필드. 있으면 현재 Trace ID와 일치해야 함 |
| event_index | recorder가 자동 부여하는 이벤트 기록 순번 |

단계 이름: input_guard, supervisor, retrieve.vector, retrieve.graph, retrieve.merge, reason, verify, generate, cite_check, output_guard.

- 잘못된 stage 및 rule/target은 기록하지 않음. 잘못된 Trace ID의 이벤트는 다른 실행에 섞지 않음.
- 실제 지원 코드 외 값은 unknown 또는 생략. 공식 Supervisor에서 새 코드가 정의되면 허용 목록을 수정하고 테스트.
- record_event는 True(기록됨), False(기록 불가)를 반환. 반환값과 추적 오류로 업무 결과를 변경하지 않음.
- 기존 `trace.step(stage, mode=None)`도 지원. with 블록의 실행 시간을 직접 측정. 한 이벤트를 step 및 record_event로 중복 기록하지 않음.

## 4. 개인정보 비기록 및 근거 ID

| 기록 허용 | 기록 금지 |
|---|---|
| Trace/Span ID, 단계명, 순번, 시간 | 질문·내부 검색어 원문 |
| 규칙·분기·종료 사유 코드 | 검색 문서 본문·구절 |
| 검색 방식, 회차, 생성 횟수, 건수 | 답변·초안·개인정보 |
| 확정 원장에 존재하는 근거 ID와 채택 여부 | API 키, 예외 전문 및 자유문장 |

- data/sources.jsonl의 승인된 graph/search 문서와 text_length, 800자·100자 겹침 고정 청킹 규칙으로 청크 ID 계산.
- data/spans.jsonl에서 등록된 구절 ID만 허용. 근거가 승인 원장에 포함되는지 확인하는 과정이며 원문 내용의 의미·정확성을 검증하는 기능은 아님.
- 이전 정규식이 누락한 N01, N03, N04, N05, N16, F17A, N21, L21A 포함.
- 현재 main의 실제 허용 근거 ID 819개: 청크 743개 + 구절 76개. 문서 ID 및 근거 ID 재번호 부여 없음.
- 원장 누락·읽기 실패 시 해당 ID 기록을 생략하되 실행 자체는 계속.
- 등록된 평가 질문 ID만 허용. 실제 질문 문자열과 모델 입출력을 자동 수집하지 않음.
- LangSmith 자동 추적 비활성화 함수 제공. 전체 앱에서 다른 SDK의 입력·출력 자동 계측/원문 로깅을 켜지 않도록 추가 확인 필요.
- 전송 payload와 로컬 fallback 양쪽에 동일한 허용 필드 정책 적용.
- .local/ 기록은 Git에 포함하지 않음. trace_dir를 다른 경로로 바꾸면 Git 외부 또는 별도 제외 규칙 사용.

## 5. 실행 환경

저장소 루트의 기존 .env 이용. 운영체제 환경변수가 우선.

```dotenv
LANGFUSE_PUBLIC_KEY=기존_공개키
LANGFUSE_SECRET_KEY=기존_비밀키
LANGFUSE_BASE_URL=기존_Langfuse_주소
```

- 기존에 정상 조회된 OTLP/HTTP 전송 방식 유지. HTTPS 및 Basic 인증 사용, 리디렉션 금지.
- 조회는 팀 requirements의 langfuse==5.2.0 사용. 기존 Observations API v2 방식 유지.
- Windows truststore로 시스템 인증서 검증. .env·비밀키를 업로드하거나 공유하지 않음.
- Langfuse 실제 기록과 API 수락·인증의 성공은 별개.

## 6. 테스트 방법 (Windows CMD)

저장소 최상위 폴더에서 순서대로 실행.

### 6-1. 단위 테스트 (외부 호출 없음)

```cmd
uv run src/trace/langfuse_trace.py --test
```

정상 결과: 20개 테스트 통과.

- 기존 ID·단계·전송·fallback·업무 예외 동작.
- 외부 Trace ID·평가 ID, 분기 콜백, 단계 기록 순서, 회차, 생성 횟수.
- 실제 원장 기반 허용 ID, 누락된 8개 ID, 등록되지 않은 값 제외.
- 민감정보 비노출, 추적 실패가 업무 오류로 전파되지 않는지 검사.
- 모의 원격 전송, 실패 시 로컬 기록, 원격 조회 페이지 분할, 없는 ID, 예외 처리 및 호환 import.

### 6-2. 로컬 데모 (원격 호출 없음)

```cmd
uv run src/trace/langfuse_trace.py --local-demo
```

정상 예시 (trace_id는 매번 달라짐):

```json
{
  "trace_id": "32자리_16진수_ID",
  "stage_count": 17,
  "delivery": "local"
}
```

```cmd
uv run --no-project --with python-dotenv python src/trace/check_trace.py "출력된_Trace_ID" --local
```

- 로컬 조회는 Langfuse SDK 설치 없이 실행하는 명령. 원격 조회에는 SDK가 필요.
- 최상위 Span 1개 + 하위 Span 17개 = 18개.
- 모의 분기 S03 → S04 → S12 → S04 → S10 → S13, 검색 2회 및 생성 1회 확인.
- 사용자 질문·검색·LLM은 실제 실행하지 않음. 판단 사유와 ID는 실행 추적 형태 검증을 위한 예시.

### 6-3. 실제 Langfuse 전송 (기존 .env 설정 사용)

```cmd
uv run src/trace/langfuse_trace.py --demo
```

- 6-2와 같은 모의 단계 메타데이터만 실제 Langfuse로 전송. 실제 검색·LLM 호출 없음.
- 팀 공유 프로젝트로 기록하므로 해당 프로젝트 사용 권한 및 테스트 합의 확인 후 실행.

| delivery | 의미 |
|---|---|
| langfuse | 전송 요청이 수락됨. 실제 조회 시험 필요 |
| local | 원격 전송 실패, 로컬 기록 성공 |
| lost | 원격·로컬 모두 실패 |

```cmd
uv run src/trace/check_trace.py "출력된_Trace_ID"
```

- 인증 성공, Observation 수 18, Trace 조회 성공 확인 (표시 순서 다를 수 있음).
- 조회는 최근 7일 범위를 검색. 0건이면 프로젝트·Trace ID를 다시 확인하고 잠시 후 재조회.
- 로컬만 저장된 Trace는 원격 서버에서 조회되지 않음.
- 원격 조회 실패 시 예외 전문을 표시하지 않고 고정 오류 안내 및 종료 코드 1 반환.

이전 명령도 호환:

```cmd
uv run src/observability/langfuse_trace.py --test
uv run src/observability/langfuse_trace.py --demo
uv run src/observability/check_trace.py "출력된_Trace_ID"
```

## 7. 검증 현황 및 남은 작업

2026-12-22:
- 새 추적 단위 테스트 20개 통과. 이전 경로의 --test도 20개 통과.
- 최신 답변 생성 수정본을 함께 적용한 전체 회귀 테스트 100개 통과 (추적 테스트 20개 포함).
- 실제 main 원장 대조 및 로컬 데모 18개 Span 조회 성공.
- 모의 원격 수집·조회 시험 통과. 이번 수정본의 실제 원격 서비스 호출은 아직 미실행 (.env 미보유).
- 기존 수정 전 버전은 사용자 환경에서 실제 전송 및 동일 Trace ID 조회 성공한 기록이 있었음. 수정본은 사용자 환경에서 다시 확인.
- 공식 Services의 event 상세 구조 및 사유 코드, trace_id 일치, 모든 실행 단계의 호출 여부, 모델 로그 비노출은 전체 Supervisor 반영 후 통합 검증.
- 실패 사례의 실제 수정 전후 기록은 팀의 docs/trajectory.md에 추후 작성.
