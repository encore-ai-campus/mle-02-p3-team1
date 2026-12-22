# Langfuse 실행 추적

AI Privacy Navigator의 실행 단계를 하나의 Trace로 묶어 기록합니다. 사용자 질문·원문·답변을 수집하지 않고, 단계명·처리 시간·검색 방식·근거 ID·처리 결과 등 필요한 메타데이터만 Langfuse로 전송합니다.

## 파일 구성

| 파일 | 역할 |
|---|---|
| `langfuse_trace.py` | Trace ID 생성, 단계별 기록, Langfuse 전송, 실패 시 로컬 기록, 데모 및 단위 시험 |
| `check_trace.py` | Observations API v2로 특정 Trace ID의 실제 저장 여부 확인 |

## 실행 환경

저장소 루트의 기존 `.env` 설정을 이용합니다. 환경변수가 이미 설정되어 있으면 기존 환경변수가 우선합니다.

```dotenv
LANGFUSE_PUBLIC_KEY=기존_공개키
LANGFUSE_SECRET_KEY=기존_비밀키
LANGFUSE_BASE_URL=기존_Langfuse_주소
```

- 실제 키는 코드, README, 로그, GitHub에 포함하지 않습니다.
- 전송 모듈은 Langfuse의 OpenTelemetry(OTLP/HTTP JSON) 수집 API를 직접 사용합니다. HTTPS 연결, Basic 인증, `x-langfuse-ingestion-version: 4` 헤더 적용 방식입니다.
- 조회 스크립트는 Langfuse Python SDK의 Observations API v2를 사용합니다.
- 개인 스크립트 실행에 필요한 의존성은 각 파일의 uv 스크립트 메타데이터로 설치합니다. Windows 환경에서는 truststore로 시스템 인증서를 사용합니다.
- Supervisor에서 모듈을 import하여 실행할 경우에는 전체 애플리케이션의 실행 환경에도 필요한 의존성(`python-dotenv`, Windows의 `truststore`)이 설치되어 있어야 합니다.

## 추적 단계

| 단계명 | 역할 |
|---|---|
| `input_guard` | 사용자 입력 검사 |
| `supervisor` | 검색 경로 결정 |
| `retrieve.vector` | 벡터 검색 |
| `retrieve.graph` | 그래프 검색 |
| `retrieve.merge` | 검색 결과 통합 |
| `reason` | 근거 기반 추론 |
| `verify` | 근거 검증 |
| `generate` | 답변 생성 |
| `cite_check` | 인용 검증 |
| `output_guard` | 최종 출력 검사 |

하나의 Trace ID 아래 최상위 Span 1개와 실제 실행한 단계별 하위 Span을 기록합니다. 실행하지 않은 단계는 기록하지 않습니다.

## 연결 인터페이스

```python
from src.observability.langfuse_trace import TraceRecorder

with TraceRecorder() as trace:
    with trace.step("input_guard") as result:
        # 실제 입력 검사 함수 호출 및 판정
        result["code"] = "ok"

    with trace.step("retrieve.vector", mode="vector") as result:
        # 실제 검색 함수 호출 및 검색 결과의 메타데이터 추출
        result["evidence_ids"] = ["S01", "S02"]  # 예시 ID
        result["count"] = 2
        result["code"] = "ok"

    # 실제 최종 결과가 answered인 경우에만 적용
    trace.close("answered")

print(trace.trace_id)
print(trace.delivery)
```

- `TraceRecorder()`: 요청 단위 실행 추적 객체 생성. `trace_id`는 32자리 16진수 문자열입니다.
- `step(stage, mode=None)`: 단계별 실행 시간을 측정하는 컨텍스트 매니저입니다. `result`는 처리 결과를 담을 딕셔너리이며, 실제 검색 결과에서 근거 ID와 건수만 가져와 전달합니다. 예시 값을 운영 코드에 고정하지 않습니다.
- `mode`: `vector`, `graph`, `hybrid`만 허용.
- `evidence_ids`: 문자열 ID의 리스트 또는 튜플. 허용 형식(예: `S01`, `GUIDE_004_C001`)만 기록하고 나머지는 제외합니다. 통합 시 팀의 실제 ID 형식이 허용 목록과 일치하는지 확인합니다.
- `count`: 0 이상 1,000,000 이하 정수.
- `code`: `ok`, `error`, `answered`, `refused`, `hold` 등 코드에서 허용한 문자열. 미등록 값은 `unknown`으로 저장됩니다.
- `close(code)`: 전체 Trace를 한 번 전송하고 전달 상태를 반환합니다. 명시 호출이 없으면 with 블록 종료 시 자동으로 호출됩니다. 명시 호출 시 모든 단계가 종료된 후 실제 최종 상태를 전달합니다.
- Supervisor에서 요청별로 하나의 TraceRecorder를 공유하고, 최종 응답의 `trace_id`에 동일한 값을 연결할 예정입니다. 실제 Supervisor 연동은 별도 작업입니다.

## 개인정보 및 실패 처리

| 기록 허용 | 기록 금지 |
|---|---|
| Trace/Span ID, 단계명 | 사용자 질문 원문 |
| 시작·종료 시각, 소요 시간 | 검색 문서 본문 |
| 검색 방식, 건수, 허용된 근거 ID | 생성 답변·차단 초안 원문 |
| 허용 목록의 처리 결과 코드 | 개인정보, API 키, 예외 메시지 원문 |

- 허용된 필드만 전송하며 임의의 입력 및 출력 데이터를 자동 수집하지 않습니다.
- ID는 형식 검사를 거치지만 실제 개인정보가 없는지까지 보장하는 것은 아닙니다. 사전에 정의된 문서·근거 ID만 전달합니다.
- 전체 앱에 별도의 LLM 자동 추적 또는 디버그 로깅을 활성화하면 원문이 수집될 수 있으므로 통합 시 별도 점검이 필요합니다.
- Langfuse 전송에 실패하면 메타데이터만 저장소 루트의 `.local/langfuse_fallback.jsonl`에 기록합니다. 연결 장애만으로 답변 처리 자체를 실패시키지 않습니다. 업무 로직의 예외는 상위 호출자에게 전달합니다.
- 외부 전송 타임아웃 설정은 5초입니다. 전송은 Trace 종료 시 동기적으로 이루어지므로 장애 시 응답 지연이 발생할 수 있습니다.
- 로컬 저장은 장애 확인용이며 자동 재전송은 구현하지 않았습니다. 로컬 파일은 접근권한과 보관기간을 관리하고 Git에 포함하지 않습니다.

| `delivery` | 의미 |
|---|---|
| `langfuse` | 서버가 전송 요청을 수락하고 응답에서 거절 Span이 확인되지 않음 |
| `local` | 서버 전송 실패, 로컬 기록 성공 |
| `lost` | 서버 전송 및 로컬 기록 모두 실패 |

`delivery: langfuse`만으로 저장 및 조회 성공을 확정하지 않습니다. 아래 조회 시험으로 확인합니다.

## 시험 방법

VS Code에서 프로젝트 폴더를 열고 터미널을 저장소 최상위로 이동한 후 순서대로 실행합니다.

### 1. 단위 시험 (외부 API·DB 호출 없음)

```powershell
uv run src/observability/langfuse_trace.py --test
```

| 테스트 | 검증 항목 |
|---|---|
| `test_trace_id` | Trace ID 형식 |
| `test_stage_recording` | 단계명과 부모 Span 연결 |
| `test_privacy` | 허용되지 않은 값의 전송 제외 |
| `test_success` | 모의 전송 성공과 중복 전송 방지 |
| `test_fallback` | 모의 연결 실패 시 로컬 파일 기록 |
| `test_business_exception` | 업무 예외 전달 및 예외 원문 비기록 |

정상 결과: `Ran 6 tests`, `OK`.

### 2. 실제 Langfuse 전송 시험

```powershell
uv run src/observability/langfuse_trace.py --demo
```

실제 실행 결과(2026-12-21):

```json
{
  "trace_id": "ef2593476e4d479d833451a322fcfa48",
  "stage_count": 5,
  "delivery": "langfuse"
}
```

데모는 모의 실행 메타데이터로 5개 단계를 기록하며 실제 검색이나 LLM 호출을 하지 않습니다. 재실행할 때마다 새로운 Trace ID가 생성됩니다.

### 3. 실제 저장 및 조회 시험

2단계에서 출력된 Trace ID를 실행 인자로 전달합니다. 현재 조회 코드는 최근 7일의 관측 기록을 검색합니다. 실제 Trace ID를 코드에 저장하거나 커밋하지 않습니다.

```powershell
uv run src/observability/check_trace.py "발급받은_32자리_Trace_ID"
```

실제 실행 결과(2026-12-21):

```text
인증 성공
Trace ID: (실제 Trace ID 생략)
Observation 수: 6
Trace 조회 성공
- generate (SPAN)
- ai-privacy-navigator (SPAN)
- supervisor (SPAN)
- retrieve.vector (SPAN)
- input_guard (SPAN)
- output_guard (SPAN)
```

최상위 Span 1개와 하위 단계 5개가 조회되면 데모 기록 전체의 저장 확인입니다. 출력 순서는 다를 수 있습니다.

- 조회는 `langfuse.api.observations.get_many(trace_id=...)`를 사용합니다. 이전 Trace 조회 API 대신 Observations API v2를 사용합니다.
- 조회가 0건일 경우 최근 실행인지, ID·프로젝트·호스트가 일치하는지 확인하고 잠시 후 다시 조회합니다. 전송 수락과 실제 조회 가능 시점은 다를 수 있습니다.
- 인증 성공은 저장 성공을 의미하지 않습니다. API 오류 또는 일부 단계 누락 시 별도 점검합니다.

## 검증 현황

2026-12-21 Windows 로컬 실행 결과 기준:

- 단위 시험 6/6 통과.
- 실제 Langfuse 전송 및 API 인증 성공.
- 동일 Trace ID의 Observation 6/6 조회 성공.
- 개인정보 비기록은 단위 시험에서 확인했으며, 실제 전체 앱의 기록 내용에 대한 검증은 미완료.
- Supervisor 연결 및 전체 에이전트 통합 시험은 미진행.

공식 문서: [OpenTelemetry 연동](https://langfuse.com/integrations/native/opentelemetry), [Public API / Observations API v2](https://langfuse.com/docs/api-and-data-platform/features/public-api), [Trace 조회 방식](https://langfuse.com/faq/all/export-single-trace-or-session).
