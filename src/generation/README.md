# 답변 생성

- 목적: 검증 단계에서 승인한 주장 안에서만 질문과 관련된 답을 정리하여 인용 대조용 초안(Draft)을 생성하는 기능.
- 기준: 팀 `docs/interface_spec.md` 2·6·8절, `docs/architecture.md` 6절, PR #10의 Supervisor 호출 방식과 PR #11의 생성 코드.
- 변경 핵심: **벡터는 관련 구절만 선택하고, 그래프는 검증된 값을 읽기 쉬운 문장으로 표시.** Supervisor는 기존처럼 한 번만 호출하며 생성 실패 시에만 내부 재시도 1회.
- 최종 답변·인용 번호·출력 안전성 판단은 뒤 단계 및 Supervisor에서 처리.

## 1. 함수 인터페이스

```python
from src.generation import GenerationError, generate_answer

# verification은 추론·검증 Subgraph 결과.
# evidence는 현재 승인된 주장에 대응하는 검색 근거 목록.
draft = generate_answer(question, verification["allowed_claims"], evidence)
# 현재 Supervisor는 allowed_claims에 related_claims(검증된 참고 주장)를 합쳐 전달할 수도 있음.
```

| 이름 | 어디서 가져오는가 | 자료형 | 사용하는 이유 |
|---|---|---|---|
| `question` | 사용자 질문 | str | 승인 주장을 질문에 적합한 순서로 정리 |
| `claims` | VerificationResult의 allowed_claims 및 전달된 related_claims | list[Claim] | 검증된 supported 주장만 초안에 포함 |
| `evidence` | 검색 결과에서 승인 주장과 연결된 근거 | list[Evidence] | 근거 ID·원문·검색 방식 확인, 선택 구절 대조 |
| `draft` (반환) | 승인 주장에 대한 모델 출력의 구조 검사 결과 | Draft | 인용 대조와 출력 검사에 전달 |

- 공통 자료형은 팀의 `src/agent/state.py`를 TYPE_CHECKING에서만 가져오며 별도 정의하지 않음.
- 최신 Claim의 선택 필드 `kind`, `depends_on`이 있어도 동일한 함수·반환 형태 사용. 의존 주장 검증 자체는 앞 단계 담당.
- 모델에는 질문과 승인 주장만 전달. 벡터의 일반 설명 주장은 기존부터 청크 원문 자체이므로 해당 원문이 포함됨. 미승인 주장이나 별도의 전체 Evidence 객체는 전달하지 않음.
- 기존 `Claim`과 `Evidence`의 내용 및 ID를 변경하지 않음. `verified_claims` 반환 방식도 그대로 유지.
- 모든 초안 문장은 원래 주장 ID 하나를 유지. 미등록·중복 ID, 금액이나 대상 변경, 정형 주장 누락 및 원문 밖의 텍스트를 거부함.

### 1.1 검색 방식별 답변 정리

| 승인 주장 종류 | 처리 방식 | 검증 방법 |
|---|---|---|
| 벡터 일반 설명(`:general`) | LLM이 질문에 직접 관련된 원문 구절 선택. 관련 없는 청크는 생략 가능 | 한 주장에 연결된 실제 청크의 연속 구절인지 공백 정리 후 대조 |
| 그래프 지적·처분·금액·확인 항목 | 검증된 정형 데이터를 코드에서 읽기 쉬운 문장으로 표시. LLM은 순서만 정리 | 원본 ID·요건·처분 종류·부과 여부·금액·범위·위반 소지 표현을 유지 |
| 그 외 일반 승인 주장 | 기존 문구를 그대로 배치 | 이전과 동일한 일치 검사 |

- 예: `DEC_004 DEC_004_M1: 과징금 879,000,000원` → `DEC_004 사건의 DEC_004_M1 처분 금액은 과징금 879,000,000원입니다.`
- 벡터 구절은 길이 제한, 문장 종결형, 첫·마지막 문단 제외 같은 기계적 형식 제한 없이 선택. 목록도 가능.
- 선택 구절 자체가 Draft의 `text`에 들어가며 인용 검사에 그대로 전달됨. 다른 사건 원문이나 금액을 새로 붙여 넣으면 원문 일치 검사에서 거부.
- 위반·처분·금액에 관한 정형 주장이 벡터 근거만 가지는 경우 생성하지 않고 `insufficient_evidence` 발생.
- 직접 관련된 구절을 하나도 선택하지 않고 정형 주장도 없다면 `insufficient_evidence` 발생. 모델을 반복 호출하여 없는 근거를 만들지 않음.
- 새 LLM Judge, 재정렬, 특정 질문 전용 처리, 검색 조건 변경 없음.

### 1.2 현재 검증의 한계와 팀 연동 사항

- 현재 방식은 원문을 선별하는 **발췌**와 검증된 정형 데이터의 표현 개선임. 자유로운 요약 문장 생성 후 의미 전체를 검증하는 방식은 아님.
- 동일한 원문에서 잘못된 대상을 고르거나 조건·예외를 잘라 의미가 변하는지까지 문자 대조로 보장할 수 없음. LLM에 관련 구절·조건·부정 표현 보존을 요구하되, 사건 자체의 선택 및 위반·처분 귀속은 기존 Supervisor·추론·검증 단계가 담당.
- 실제 인용 검사는 선택 구절과 원래 Claim/Evidence 연결을 확인하지만 질문과의 의미적 관계 전체를 검증하지는 않음. 독립적인 의미 검증이 필요하면 팀과 설계 협의 후 진행.
- 최신 명세의 Draft 문장 `kind`는 주 답변과 참고 답변을 구분해야 함. 현재 Supervisor가 두 주장 목록을 합쳐 전달하므로 구별 정보를 알 수 없어 기존 반환 형식 유지. 출처 번호 및 주 답변/참고 표시의 최종 구성은 상위 단계 담당.
- 생성 함수는 `GenerationError("insufficient_evidence")`를 구별하지만 현재 Supervisor는 생성 예외를 `system_error`로 변환함. 최종 화면에서 근거 부족으로 분류하려면 담당자와 오류 전달 계약 협의 필요.
- 결정문 제목이 사건명을 구분하지 못하는 경우가 있어 사건명 추측 대신 기존 문서 ID를 유지함.


정상 반환 예시:

```json
{
  "sentences": [
    {
      "text": "안내서에는 개인정보를 국외에서 조회하는 경우도 국외 이전에 포함된다고 명시되어 있습니다.",
      "claim_ids": ["CL1"]
    }
  ]
}
```

## 2. 재시도 정책과 Supervisor 연결

- 기존 함수 계약 변경 없음: `generate_answer(question, claims, evidence) -> Draft`.
- Supervisor(PR #10)는 이 함수를 한 번만 호출하는 방식 유지.
- 최초 생성 실패 시에만 함수 내부에서 동일한 모델 요청을 한 번 더 실행. 최대 2회 시도.
- 입력 검증에서 실패한 경우 모델 요청 0회, 재시도 없음.
- 알려진 설정 오류(키 누락·Azure 필수 설정 누락·잘못된 provider)는 한 번 확인 후 중단.
- 직접 관련된 구절이 없어 `insufficient_evidence`가 발생한 경우 재시도하지 않음.
- 두 번 모두 실패하면 `GenerationError("generation_failed")` 발생. 예외 대신 빈 초안을 반환하지 않음.
- 인용 대조·NeMo 출력 검사에서 실패하면 상위 흐름이 초안을 폐기. 이때 다시 생성하지 않음.
- SDK 자동 재시도는 0회로 유지하여 중복 재시도 방지.
- Supervisor에서 별도 재호출하지 않음. 외부에서도 재시도하면 최대 2회 제한을 초과할 수 있음.

```mermaid
flowchart TD
    A["Supervisor에서 generate_answer 1회 호출"] --> B{"입력 검증"}
    B -->|실패| X["GenerationError · 보류"]
    B -->|통과| C["최초 생성 및 초안 검증"]
    C -->|성공| F["Draft 반환"]
    C -->|재시도 가능한 생성 실패| D["동일 메시지로 1회 재시도"]
    C -->|설정 오류·직접 근거 부족| X
    D -->|성공| F
    D -->|실패| X
    F --> G["check_citations"]
    G -->|통과| H["check_output"]
    G -->|실패| J["초안 폐기 · 보류"]
    H -->|실패| J
    H -->|통과| I["Supervisor에서 최종 답변 구성"]
```

| 사례 | generate_answer 호출 | 생성 시도(`_request` 진입) | 결과 |
|---|---:|---:|---|
| 최초 생성 성공 | 1 | 1 | Draft |
| 최초 실패, 재시도 성공 | 1 | 2 | Draft |
| 두 번 실패 | 1 | 2 | GenerationError |
| 입력 검증 실패 | 1 | 0 | GenerationError |
| 직접 관련 구절 없음 | 1 | 1 | insufficient_evidence |
| 알려진 설정 오류 | 1 | 1 (실제 API 요청 0) | GenerationError |
| 인용 대조·출력 검사 실패 | 추가 호출 0 | 추가 시도 0 | 상위에서 보류 |

- 생성 시도는 검색 회차와 독립. 이 함수에서 검색이나 Guardrails를 호출하지 않음.
- 오류 로그에는 시도 번호만 포함한 고정 실패 문구 기록. 질문, 주장, 근거, 모델 응답 전문, 비밀키는 기록하지 않음.

### 2.1 생성 시도 횟수 및 Langfuse 추적

기존 `Draft`에는 문장 목록만 반환하며 추적 필드를 추가하지 않음.

| 필드/기능 | 출처 | 자료형 | 용도 |
|---|---|---|---|
| `get_generation_attempts()` | 마지막 `generate_answer` 실행에서 `_request`에 진입한 횟수 | int (0~2) | 실제 생성 시도 수 기록 |
| `attempts` | 위 조회 함수의 반환값 | int | Langfuse generate Span의 허용 메타데이터 |

- `get_generation_attempts()`는 같은 실행 컨텍스트에서 생성 직후 조회. 호출 시작 시 0으로 초기화하고 시도할 때마다 증가.
- `ContextVar`로 실행 컨텍스트별 숫자를 보존하여 전역 공유 카운터로 인한 동시 요청 혼선 방지.
- 다른 스레드/태스크의 호출 결과를 조회하는 용도는 아님. SDK 요청 전에 설정 확인에서 실패할 수도 있어 네트워크 호출 건수와 항상 같은 것은 아님.
- 기존 `TraceRecorder`는 attempts의 0~2 값을 이미 지원. 전송 형식과 허용 목록, 로컬 대체 기록 코드는 변경하지 않음.

추적 연동 예시(같은 실행에서 생성 단계만 감싸는 예시, 공식 Supervisor 코드 변경 아님):

```python
from src.generation import generate_answer
from src.generation.answer import get_generation_attempts
from src.trace import TraceRecorder

trace = TraceRecorder()
# 실제 연동 시 해당 질문의 기존 TraceRecorder 사용. 중복 인스턴스 금지.
with trace.step("generate") as event:
    try:
        draft = generate_answer(question, claims, evidence)
    finally:
        event["attempts"] = get_generation_attempts()
# 위 블록은 성공 시 Draft를 반환받고, 최종 실패 시 상위로 예외 전달.
# trace.close(...)는 해당 질문의 전체 실행 종료 지점에서 한 번 호출.
```

- 최초 성공 → attempts=1, 재시도 성공/실패 → attempts=2, 입력 검증 실패 → attempts=0.
- 실제 함수와 기존 TraceRecorder를 함께 실행하는 모의 시험에서 같은 Trace ID로 횟수 저장, 개인정보 비노출, 전송 장애 시 로컬 기록, 추적 장애 시 생성 결과 유지 확인.
- **현재 PR #10의 Supervisor는 attempts=1로 고정하며 Langfuse 연결 자체도 아직 완료되지 않음.** 답변 생성 기능 수정만으로 기존 AgentState의 attempts 값을 바로잡거나 자동 추적을 보장할 수 없음.
- 팀 전체 통합 시 같은 실행 컨텍스트에서 위 조회값을 AgentState 및 추적 이벤트에 연결해야 함. 공식 아키텍처의 두 번째 생성 실패 시 attempts=2 보존 조건 충족을 위해 필요한 후속 연결 사항. 이 변경에서는 수림님 소유 파일 수정 없음.

## 3. 실행 환경

- 저장소 루트의 기존 `.env` 사용. 운영체제 환경변수가 우선.
- `LLM_PROVIDER=openai` 또는 `azure` 지원.
- OpenAI: OPENAI_API_KEY, OPENAI_CHAT_MODEL (기본 gpt-6.1-terra).
- Azure: AZURE_OPENAI_API_KEY, AZURE_OPENAI_ENDPOINT, AZURE_OPENAI_API_VERSION, AZURE_OPENAI_CHAT_DEPLOYMENT.
- 기존 모델·환경변수 형식 유지. 실제 키를 저장소나 로그에 포함하지 않음.
- 임베딩 및 Neo4j 설정은 이 수정 범위에 포함하지 않음.

## 4. 단독 테스트 (외부 API·DB 호출 없음)

저장소 최상위 폴더에서 실행.

```cmd
uv run --no-project python -m unittest discover -s tests -p test_generation.py -v
```

- 정상 결과: **23개 테스트 통과** (기존 17개 유지, 새 동작 6개 추가).
- 기존 기능: 승인 주장만 전송, 근거 누락 차단, 위반 소지·금액 보존, 정상 반환 형식, 제공자와 JSON 응답 검사, GUIDE_004 원문 예시 확인.
- 변경 확인: 최초 성공 시 1회, 최초 실패 후 동일 입력 재시도 성공, 잘못된 초안의 재시도, 두 번 실패 시 중단, 입력 오류 요청 0회, 설정 오류 재시도 금지, 시도 수 초기화·컨텍스트 분리, SDK 요청 상한, 오류 로그 비노출.
- 추가 시험: 실제 GUIDE_004 청크 발췌 및 기존 인용 검사 연결, 번호 목록과 공백 정리, 다른 원문/금액 섞기 차단, 관련 구절 없음 구분, 벡터만 사용한 정형 처분 주장 차단, 그래프 금액·범위·소지·미부과 보존.
- 모델 요청 및 DB 연결 없는 테스트. 실제 GUIDE_004 원문과 최신 팀 인용 검사 코드를 사용하되 LLM 응답은 모의 처리. 실제 검색·모델 품질·Supervisor 전체 실행은 사용자 환경에서 추가 확인.

### Langfuse 회귀 및 연동 시험

```cmd
uv run src/trace/langfuse_trace.py --test
```

- 기존 구현에 포함된 시험: **22개** (기존 20개 + 생성 재시도 연동 2개). 이번 수정에서는 전체 추적 테스트를 다시 실행하지 않음.
- 실제 생성 함수와 TraceRecorder를 연결하되 모델 응답 및 원격 전송은 모의 처리.
- 추가 시험: attempts=0·1·2 기록, 같은 Trace ID 및 로컬 fallback, 민감 정보 비노출, 추적 실패에도 정상 초안 유지.
- 실제 Langfuse 서버 전송과 Supervisor 전체 연동은 아직 검증하지 않음.

## 5. 실제 모델 호출 시험

```cmd
uv run src/generation/answer.py --demo
```

- 기존 팀 원문 GUIDE_004에서 관련 구절을 읽고 수동 승인 예시 Claim을 구성한 뒤 실제 LLM 호출 최초 1회, 생성 실패 시 최대 1회 재시도로 Draft 생성.
- SDK는 자동 재시도하지 않으며 최종 실패하면 종료 코드 1과 고정 안내 문구 출력.
- 실제 DB 검색, 근거 추론·검증, 인용과 NeMo 검사의 통합 실행은 아님.
- 전체 Supervisor의 검사 순서와 AgentState 및 Langfuse 횟수 일치 시험은 팀 통합 후 수행.

## 6. 이번 변경 파일

- `src/generation/answer.py`: 질문에 관련된 원문 구절 선택, 정형 주장 문장화, 원문·ID 보존 검증, 근거 부족 오류 구분.
- `tests/test_generation.py`: 기존 17개 테스트 유지, 새 동작 회귀 방지용 6개 추가.
- `src/generation/README.md`: 구현 방식, 테스트 명령, 검증 범위와 협의 사항 정리.
- `src/agent/`, 검색 코드, Guardrails, Langfuse, UI, 팀 명세는 변경하지 않음.
- GitHub 반영 없이 변경 파일만 전달. 기존 코드·테스트 재사용. 전체 회귀 테스트는 사용자 환경에서 실행.

### 사용자 확인 순서

1. 최신 main에서 답변 생성 전용 브랜치를 별도로 준비하고, ZIP의 세 파일만 해당 경로에 덮어쓰기.
2. 4절의 답변 생성 테스트(23개)를 실행.
3. 전체 회귀 테스트는 사용자 환경에서 실행.
4. Streamlit 실제 연결이 반영된 환경에서 일반 설명 질문, 그래프 사례 비교 질문을 확인. 관련 근거만 제시되는지, 처분·금액·위반 소지 및 출처가 원래 근거와 일치하는지 확인.
5. PR 전 `git diff --stat origin/main`으로 담당 파일 3개만 포함되는지 확인.
