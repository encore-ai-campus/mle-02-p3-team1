# 답변 생성

- 목적: 검증 단계에서 승인한 주장 안에서만 질문과 관련된 답을 정리하여 인용 대조용 초안(Draft)을 생성하는 기능.
- 기준: 팀 `docs/interface_spec.md` 2·6·8절, `docs/architecture.md` 6절, 기존 Supervisor 호출 방식 및 PR #20 답변 가독성 개선 후속 작업.
- 변경 핵심: **벡터는 관련 원문 구절을 조건·예외·부정 표현과 함께 보존하고, 그래프는 검증된 값을 읽기 쉬운 문장으로 표시.** Supervisor는 기존처럼 한 번만 호출하며 생성 실패 시에만 내부 재시도 1회.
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
- 모든 초안 문장은 원래 주장 ID 하나를 유지. 미등록 ID, 정형 주장 중복·누락, 동일 벡터 구절 중복, 금액이나 대상 변경, 원문 밖의 텍스트 및 불완전한 인용 단위를 거부함.

### 1.1 검색 방식별 답변 정리

| 승인 주장 종류 | 처리 방식 | 검증 방법 |
|---|---|---|
| 벡터 일반 설명(`:general`) | LLM이 질문에 직접 관련된 원문 구절 선택. 관련 없는 청크는 생략 가능 | 한 주장에 연결된 실제 청크의 인용 단위 전체 또는 연속 단위 전체인지 공백 정리 후 대조 |
| 그래프 지적·처분·금액·확인 항목 | 검증된 정형 데이터를 코드에서 읽기 쉬운 문장으로 표시. LLM은 순서만 정리 | 원본 ID·요건·처분 종류·부과 여부·금액·범위·위반 소지 표현을 유지 |
| 그 외 일반 승인 주장 | 기존 문구를 그대로 배치 | 이전과 동일한 일치 검사 |

- 그래프 결과는 결정문과 처분별로 묶어 표시. 예: `DEC_004 DEC_004_M1: 과징금 879,000,000원` → **테무 (DEC_004)** 항목 아래 `과징금 금액은 879,000,000원입니다.`로 표시. 미부과·처분 범위·위반 소지 표현과 원래 주장 ID 유지.
- 벡터 구절에는 임의의 글자 수 제한, 특정 문장 종결형 필수 조건, 첫·마지막 문단 일괄 제외를 적용하지 않음. 문장부호가 없는 목록도 전체 인용 단위로 선택 가능.
- 선택 구절 자체가 Draft의 `text`에 들어가며 인용 검사에 그대로 전달됨. 다른 사건 원문이나 금액을 새로 붙여 넣으면 원문 일치 검사에서 거부.
- 위반·처분·금액에 관한 정형 주장이 벡터 근거만 가지는 경우 생성하지 않고 `insufficient_evidence` 발생.
- 직접 관련된 구절을 하나도 선택하지 않고 정형 주장도 없다면 `insufficient_evidence` 발생. 모델을 반복 호출하여 없는 근거를 만들지 않음.
- 새 LLM Judge, 재정렬, 특정 질문 전용 처리, 검색 조건 변경 없음.

### 1.2 인용 구절의 조건·부정 표현 보존 (PR #20 후속 수정)

- 기존 문제: 청크에 실제로 포함된 문자열이어도 조건이나 부정 표현을 제외하면 원래 의미가 바뀔 수 있음.
- `_citation_units`: 전달받은 원문을 문장·문단의 구조에 따라 인용 단위로 구분. PDF의 한 줄 줄바꿈만으로 분리하지 않고, 이어지는 단서·조건 및 연속 목록을 묶는 보수적 규칙 적용.
- LLM: 질문에 직접 관련된 인용 단위 전체 또는 연속된 여러 단위 전체를 선택. 원문을 임의로 고쳐 쓰지 않음.
- `_validate`: 기존 원문·주장 ID 일치 검사에 `_complete_excerpt` 검사를 추가. 조건·부정 표현이 포함된 단위의 일부만 선택하면 `incomplete_excerpt`로 생성 실패 처리.
- 기존 생성 재시도 상한(최초 1회 + 재시도 1회) 유지. 생성 검증 성공 후 기존 `check_citations`, `check_output` 순서 유지.
- 특정 질문·기업 전용 처리나 추가 판정 모델 호출 없음.

아래는 동작 설명용 예시이며 실제 법적 판단을 제시하는 내용은 아님.

| 원문 | 잘못 선택한 구절 | 판정 |
|---|---|---|
| 별도의 동의를 받은 경우에만 개인정보를 이전할 수 있다. | 개인정보를 이전할 수 있다. | 조건 누락으로 거절 |
| 자료를 임의로 사용할 수 있다는 뜻은 아니다. | 자료를 임의로 사용할 수 있다 | 부정 표현 누락으로 거절 |
| 자료의 재사용은 가능하다. 다만, 승인되지 않은 목적으로는 사용할 수 없다. | 자료의 재사용은 가능하다. | 이어지는 예외 누락으로 거절 |

### 1.3 현재 검증의 한계와 팀 연동 사항

- 현재 방식은 원문을 선별하는 **발췌**와 검증된 정형 데이터의 표현 개선임. 자유로운 요약 문장 생성 후 의미 전체를 검증하는 방식은 아님.
- 인용 단위 분리는 문서 구조와 일반적인 연결 표현을 이용한 규칙 기반 검사임. 전달받은 원문 자체가 이미 잘렸거나 조건이 다른 청크에 존재하는 경우, 또는 연결 표현만으로 판별하기 어려운 경우까지 보장하지 않음. 보수적인 묶음으로 인해 안전하지만 일부 발췌가 제한될 수 있음.
- 근거의 질문 관련성, 사건 자체의 선택 및 위반·처분 귀속은 기존 Supervisor·추론·검증 단계가 담당.
- 실제 인용 검사는 선택 구절과 원래 Claim/Evidence 연결을 확인하지만 질문과의 의미적 관계 전체를 검증하지는 않음. 독립적인 의미 검증이 필요하면 팀과 설계 협의 후 진행.
- 최신 명세의 Draft 문장 `kind`는 주 답변과 참고 답변을 구분해야 함. 이 PR의 기존 Supervisor 호출에서는 두 주장 목록을 합쳐 전달할 수 있어 구별 정보가 보존되지 않는 경우가 있음. 현재 생성 코드는 호환 기본값 `kind: "main"`을 반환하며, 참고 주장 구별 정보의 전달은 팀 연동 시 별도 확인 필요. 이번 수정에서 그 계약은 변경하지 않음.
- 생성 함수는 `GenerationError("insufficient_evidence")`를 구별하지만 현재 Supervisor는 생성 예외를 `system_error`로 변환함. 최종 화면에서 근거 부족으로 분류하려면 담당자와 오류 전달 계약 협의 필요.
- 결정문 제목이 사건명을 구분하지 못하는 경우가 있어 사건명 추측 대신 기존 문서 ID를 유지함.


정상 반환 예시:

```json
{
  "sentences": [
    {
      "text": "안내서에는 개인정보를 국외에서 조회하는 경우도 국외 이전에 포함된다고 명시되어 있습니다.",
      "claim_ids": ["CL1"],
      "kind": "main"
    }
  ]
}
```

## 2. 재시도 정책과 Supervisor 연결

- 기존 함수 계약 변경 없음: `generate_answer(question, claims, evidence) -> Draft`.
- Supervisor(PR #10)는 이 함수를 한 번만 호출하는 방식 유지.
- 최초 생성 실패 시에만 함수 내부에서 동일한 모델 요청을 한 번 더 실행. 최대 2회 시도. 인용 단위 절단이 생성 자체의 검증에서 발견된 경우도 이 상한 적용.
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
- 실제 Supervisor의 Langfuse 연결은 별도 작업 범위임. 최신 main의 연동 작업과 이 PR을 함께 적용한 상태에서 실제 attempts 기록 여부 및 값 일치를 확인해야 함. 이번 변경에서는 추적 코드와 Supervisor를 수정하거나 해당 연동 시험을 재실행하지 않음.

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
uv run --no-project --with-requirements requirements.txt python -m unittest discover -s tests -p test_generation.py -v
```

- 2026-12-24 사용자 실행 결과: **30개 테스트 모두 통과** (`Ran 30 tests`, `OK`). 직전 가독성 개선 테스트 25개에 인용 보존 시험 5개 추가.
- 기존 기능: 승인 주장만 전송, 근거 누락 차단, 위반 소지·금액 보존, 정상 반환 형식, 제공자와 JSON 응답 검사, GUIDE_004 원문 예시 확인.
- 변경 확인: 최초 성공 시 1회, 최초 실패 후 동일 입력 재시도 성공, 잘못된 초안의 재시도, 두 번 실패 시 중단, 입력 오류 요청 0회, 설정 오류 재시도 금지, 시도 수 초기화·컨텍스트 분리, SDK 요청 상한, 오류 로그 비노출.
- 추가 시험: 실제 GUIDE_004 청크 발췌 및 기존 인용 검사 연결, 번호 목록과 공백 정리, 다른 원문/금액 섞기 차단, 관련 구절 없음 구분, 벡터만 사용한 정형 처분 주장 차단, 그래프 금액·범위·소지·미부과 보존.
- 모델 요청 및 DB 연결 없는 테스트. 실제 GUIDE_004 원문과 기존 팀 인용 검사 코드를 사용하되 LLM 응답은 모의 처리.

| 추가 테스트 | 확인 내용 |
|---|---|
| `test_vector_preserves_conditions_before_and_after_statement` | 문장 앞뒤 조건 및 PDF 줄바꿈 뒤 조건 누락 검출 |
| `test_vector_preserves_negation` | 부정 표현·금지 목록의 일부 인용 거절 |
| `test_vector_preserves_exception_in_following_sentence` | 뒤 문장에 이어진 예외 표현의 누락 거절 |
| `test_vector_preserves_conditions_of_numbered_list` | 조건이 붙은 번호 목록의 일부 선택 거절 |
| `test_vector_retries_clipped_excerpt_then_retains_complete_citation` | 처음에 잘린 인용을 거절하고 동일 요청 재시도 후 완전한 인용과 기존 인용 검사 통과 |

- 기존 GUIDE_004 발췌 테스트도 문장 전체 선택으로 보완. 번호 목록 테스트는 문단 경계를 명확하게 표시한 원문으로 조정.
- 이 결과는 인용 보존 규칙과 기존 생성·인용 검증의 단독 시험 결과이며, 실제 검색의 결과 품질이나 모든 문맥에서의 의미 보존을 보장하는 것은 아님.

### Langfuse 회귀 및 연동 시험

```cmd
uv run src/trace/langfuse_trace.py --test
```

- 기존 구현에 포함된 시험: **22개** (기존 20개 + 생성 재시도 연동 2개). 이번 수정에서는 전체 추적 테스트를 다시 실행하지 않음.
- 실제 생성 함수와 TraceRecorder를 연결하되 모델 응답 및 원격 전송은 모의 처리.
- 추가 시험: attempts=0·1·2 기록, 같은 Trace ID 및 로컬 fallback, 민감 정보 비노출, 추적 실패에도 정상 초안 유지.
- 이번 PR 후속 수정에서 실제 Langfuse 서버 전송과 최신 main 통합 추적 결과는 별도로 재검증하지 않음.

## 5. 실제 모델 호출 시험

```cmd
uv run src/generation/answer.py --demo
```

- 기존 팀 원문 GUIDE_004에서 관련 구절을 읽고 수동 승인 예시 Claim을 구성한 뒤 실제 LLM 호출 최초 1회, 생성 실패 시 최대 1회 재시도로 Draft 생성.
- SDK는 자동 재시도하지 않으며 최종 실패하면 종료 코드 1과 고정 안내 문구 출력.
- 실제 DB 검색, 근거 추론·검증, 인용과 NeMo 검사의 통합 실행은 아님.
- 전체 Supervisor의 검사 순서와 AgentState 및 Langfuse 횟수 일치 시험은 팀 통합 후 수행.

### 5.1 실제 Supervisor 시연 결과 (2026-12-24)

- 실행 브랜치: `fix/answer-readability` (기준 커밋 `b932faf` 및 로컬 `answer.py`·`test_generation.py` 후속 변경 적용 상태).
- 사용자 환경에서 기존 Supervisor의 `run(question)`을 호출하여 실제 검색·답변 생성 확인.

| 시연 질문 | 실제 처리 결과 | 확인 내용 |
|---|---|---|
| 상담 기록을 해외 AI로 요약하려면 무엇을 확인하나? | `status=hold`, `reason=system_error`, `answer=None` | 추가 진단에서 생성 단계의 `_validate GenerationError insufficient_evidence` 확인. LLM이 직접 인용할 구절을 선택하지 않은 결과이며 이번 인용 단위 절단 오류(`incomplete_excerpt`)가 발생한 것은 아님. |
| 딥시크와 같이 국외이전을 지적받은 다른 사례의 처분은? | `status=answered`, `reason=null` | 네 사례를 이름·문서 ID별로 그룹화하여 표시. 틱톡 미부과, 테무·알리의 과징금 및 DEC_017 경고 표현 유지. |

두 번째 질문의 실제 응답에서 확인된 값:

| 문서 ID | 국외이전 관련 처분 표시 |
|---|---|
| DEC_003 (틱톡) | 과징금 미부과 (국외이전 미부과) |
| DEC_004 (테무) | 과징금 879,000,000원 (국외이전 미공개) |
| DEC_005 (알리) | 과징금 1,978,000,000원 (국외이전 별도 동의 누락) |
| DEC_017 | 경고 (비금전) |

- 위 값은 프로젝트 적재 데이터에 대한 시연 결과이며, 이번 실행에서는 답변 본문을 확인함. 문장별 출처 목록 전체를 다시 출력하여 대조하지는 않았음.
- **미완료 사항:** 1번 일반 질문은 정상 응답까지 확인되지 않음. 앞선 별도 검색 진단에서 검수된 점검 항목의 근거가 DB에 존재하지만 해당 근거와 겹치는 청크가 당시 검색 상위 20개에 포함되지 않았음을 확인. 이번 시연에서 LLM이 선택한 구절이 없다는 점은 확인했으나, 이번 실행의 검색 근거 전체를 다시 대조한 것은 아님.
- 팀 협의 사항: 검색·검증 단계의 근거 관련성 개선, 생성 함수의 `insufficient_evidence`를 최종 결과에서도 근거 부족으로 구분하는 처리. 해당 담당 코드는 변경하지 않음.
- 검색 및 보류 처리가 보완된 통합 환경에서 일반 질문 재확인 필요.

## 6. 이번 변경 파일

- `src/generation/answer.py`: 원문 인용 단위 분리 및 완전한 인용 구절 검사 추가. 기존 가독성 개선, 정형 주장 검증, ID 및 재시도 정책 유지.
- `tests/test_generation.py`: 직전 25개 테스트 유지·보완 및 신규 5개 추가(총 30개).
- `src/generation/README.md`: 변경 내용과 사용자 실행 결과, 실제 시연에서 확인된 한계 정리.
- `src/agent/`, 검색 코드, Guardrails, Langfuse, UI, 팀 명세는 변경하지 않음.
- 전체 회귀 테스트와 최신 main 통합 시험은 이번 후속 수정에 대해 재실행하지 않음.

### 사용자 확인 순서

1. 기존 PR #20의 `fix/answer-readability` 브랜치에서 답변 생성 관련 변경만 유지.
2. 4절의 단위 테스트 30개 및 5.1절 실제 시연 결과 확인(사용자 실행 완료, 일반 질문 보류 사항은 별도 협의).
3. PR 추가 커밋 전 `git diff --stat`, `git diff --cached --stat`으로 담당 파일 범위 확인. 최신 main과의 차이는 PR 기준 커밋 범위도 함께 확인.
4. 최신 main과 통합 후 전체 회귀 테스트, 일반 질문 및 문장별 출처 재확인.
