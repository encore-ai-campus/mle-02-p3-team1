# 답변 생성

- 목적: 검증 단계에서 승인한 주장만 안전하게 배치하여 인용 대조용 초안(Draft)을 생성하는 기능.
- 기준: 최신 `docs/interface_spec.md` 2·6절, `docs/architecture.md` 3.3·6절 (main, e677b043).
- 변경 핵심: **함수 호출당 모델 요청 최대 1회. 생성 실패 후 재시도는 응답 생성 Subgraph에서만 제어.**
- 최종 답변·인용 번호·출력 안전성 판단은 뒤 단계 및 Supervisor에서 처리.

## 1. 함수 인터페이스

```python
from src.generation import GenerationError, generate_answer

# verification은 추론·검증 Subgraph 결과.
# evidence는 현재 승인된 주장에 대응하는 검색 근거 목록.
draft = generate_answer(question, verification["allowed_claims"], evidence)
```

| 이름 | 어디서 가져오는가 | 자료형 | 사용하는 이유 |
|---|---|---|---|
| `question` | 사용자 질문 | str | 승인 주장을 질문에 적합한 순서로 정리 |
| `claims` | VerificationResult의 allowed_claims | list[Claim] | 검증된 supported 주장만 답변에 포함 |
| `evidence` | 검색 결과에서 승인 주장과 연결된 근거 | list[Evidence] | 주장에 지정한 근거 ID와 비어 있지 않은 구절 확인 |
| `draft` (반환) | 승인 주장에 대한 모델 출력의 구조 검사 결과 | Draft | 인용 대조와 출력 검사에 전달 |

- 공통 자료형은 팀의 `src/agent/state.py`를 TYPE_CHECKING에서만 가져오며 별도 정의하지 않음.
- 최신 Claim의 선택 필드 `kind`, `depends_on`이 있어도 동일한 함수·반환 형태 사용. 의존 주장 검증 자체는 앞 단계 담당.
- 모델에는 질문과 승인 주장 ID·문구만 전달. 원문 및 미승인 주장은 전송하지 않음.
- 모델은 원래 주장 텍스트를 바꾸지 않고 순서만 정함. 금액·대상·위반 소지 표현이 바뀌거나, 주장 누락·중복·추가·형식 오류가 발생하면 초안을 반환하지 않음.
- 근거 유효성 및 실제 원문과 주장 사이의 의미 검증은 추론·검증 단계가 담당. 이 함수는 입력 근거 연결과 초안 보존 여부를 검사함.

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

## 2. 최신 재시도 정책

```mermaid
flowchart TD
    A["승인 주장 및 근거"] --> B["generate_answer 최초 호출"]
    B --> C{생성 성공?}
    C -->|실패| D["Subgraph에서 동일 입력 1회 재호출"]
    D --> E{생성 성공?}
    E -->|실패| H["초안 폐기 · system_error"]
    C -->|성공| F["check_citations"]
    E -->|성공| F
    F -->|불일치 또는 오류| J["초안 폐기 · 보류"]
    F -->|통과| G["check_output"]
    G -->|차단 또는 오류| J
    G -->|통과| I["Supervisor에서 출처 번호 및 최종 답변 구성"]
```

| 구분 | 변경 전 | 변경 후 |
|---|---|---|
| generate_answer 호출당 모델 요청 | 최대 2회 | 최대 1회 |
| SDK 자동 재시도 | 0회 | 0회 유지 |
| 전체 생성 시도 | 함수 내부에서 관리 | 응답 생성 Subgraph의 attempts에서 최대 2회 관리 |
| 첫 생성 실패 | 내부에서 자동 재시도 | GenerationError 발생, 호출자가 1회 재호출 |
| 인용·출력 검사 실패 | 생성과 별도 | 초안 폐기 후 보류, 생성 재시도 금지 |

- 입력 형식 오류, 승인 주장 없음, 근거 누락: 모델 호출 전 GenerationError 발생.
- 모델 호출·응답 파싱·초안 검증 실패: `GenerationError("generation_failed")` 발생. 이 함수에서 자동 재시도하지 않음.
- 처음 실패한 경우에만 응답 생성 Subgraph가 같은 question·claims·evidence로 한 번 더 호출. 두 번 실패 시 attempts=2 및 보류 처리.
- attempts는 Subgraph가 호출 횟수를 기록하는 필드이며, 입력 오류 등 실제 API 요청이 없더라도 호출 실패와 상태 기록은 구분할 수 있음.
- 생성 시도 횟수와 검색 회차는 별도. 검색 재실행을 요청하지 않음.
- 인용 불일치 또는 출력 검사 차단·장애 시 새 초안을 생성하지 않음.
- 오류 로그에는 일반적인 실패만 남기며 질문, 근거, 모델 응답 전문, 비밀키는 남기지 않음.

**연동 예시(설명용, 공식 Subgraph 구현 파일 아님)**

```python
draft = None
attempts = 0
for attempts in (1, 2):
    try:
        draft = generate_answer(question, allowed_claims, evidence)
        break
    except GenerationError:
        pass

# draft가 None이면 Subgraph가 system_error로 종료.
# 성공하면 check_citations -> check_output 순서로 검사.
# 검사 실패 시 draft를 폐기하고 생성 재시도를 하지 않음.
```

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

- 정상 결과: **14개 테스트 통과**.
- 기존 기능: 승인 주장만 전송, 근거 누락 차단, 위반 소지·금액 보존, 정상 반환 형식, 제공자와 JSON 응답 검사, GUIDE_004 원문 예시 확인.
- 변경 확인: 실패한 호출당 요청 1회, 잘못된 초안도 내부 재시도 없음, 외부 호출자가 동일 입력으로 두 번째 호출 성공 가능, 두 번 실패 시 최대 2회 요청, 최신 Claim의 선택 필드 호환, CLI 실패 시 재시도 없음, 오류 로그 비노출.
- 외부 요청은 모의 응답 사용. 실제 Subgraph와의 연결 및 API 인증 시험을 대체하지 않음.

## 5. 실제 모델 호출 시험

```cmd
uv run src/generation/answer.py --demo
```

- 기존 팀 원문 GUIDE_004에서 관련 구절을 읽고 수동 승인 예시 Claim을 구성한 뒤 실제 LLM 호출 1회로 Draft 생성.
- SDK도 자동 재시도하지 않으며 실패하면 종료 코드 1과 고정 안내 문구 출력.
- 실제 DB 검색, 근거 추론·검증, 인용과 NeMo 검사의 통합 실행은 아님.
- 전체 응답 생성 Subgraph의 생성 횟수와 검사 순서에 대한 통합 시험은 팀 구현 반영 후 수행.

## 6. 이번 변경 파일

- `src/generation/answer.py`: 자체 재시도 제거 및 실패 계약 정리.
- `tests/test_generation.py`: 최신 생성 횟수 계약 및 호환성 검사.
- `src/generation/README.md`: 최신 호출 방식·재시도 분담·테스트 명령 정리.
