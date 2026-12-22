# NeMo Guardrails

팀 `docs/interface_spec.md`의 `check_input(question) -> GuardResult`, `check_output(draft) -> GuardResult`를 구현합니다. 실제 NeMo Guardrails 0.25.0의 self-check input/output rail을 사용하며, 일반 대화·답변 생성을 실행하지 않습니다.

## 연결 인터페이스

```python
from src.guard import check_input, check_output

input_result = check_input(question)
output_result = check_output(draft)  # cite_check가 성공한 뒤 호출
```

반환값은 `{"allowed": true, "category": "ok"}` 또는 `{"allowed": false, "category": "off_topic"}` 형태입니다.

| category | 처리 |
|---|---|
| `ok` | 통과 |
| `personal_info` | 개인 식별정보 요청·노출 차단 |
| `unsafe` | 유해 요청·지침 무시·비밀키 노출 차단 |
| `off_topic` | 개인정보 AI 도입 점검과 무관한 입력 차단 |
| `ungrounded` | 근거 ID 누락 또는 지원 범위 밖 단정·추측 출력 차단 |
| `guard_error` | 설정·모델·검사 오류, 모호한 판정 또는 구조 오류로 보류 |

Supervisor는 입력 검사 실패 중 `guard_error`는 `hold`/`system_error`, 그 외 차단은 `refused`/`input_blocked`로 처리합니다. 출력 검사 실패는 `hold`/`output_blocked`로 처리합니다(최종 분기 구현은 Supervisor 담당). 사용자 질문 또는 차단 초안을 안내 문구에 되풀이하지 않습니다.

## 검사 방식과 한계

- 명백한 전화번호·이메일·주민등록번호 형식 및 비밀키 문자열은 외부 API 요청 전에 로컬 차단합니다. 기관의 공개 연락처도 보수적으로 차단될 수 있습니다. 정규표현식만으로 모든 개인정보를 식별할 수는 없습니다.
- `config/config.yml`은 입력·출력마다 3개 self-check rail을 정해진 순서로 실행합니다. `config/prompts.yml`은 각 영역의 팀 정책입니다. 차단되면 이후 검사를 실행하지 않습니다. 모두 통과한 경우에만 허용합니다.
- 모델 응답은 정확한 Yes/No 한 단어만 인정합니다. 누락·변형·모호한 응답·SDK 오류는 허용하지 않습니다. 사용자 정의 엄격한 parser를 지원하기 위해 0.25.0의 Guardrails 래퍼에서 LLMRails 엔진을 사용합니다. 해당 엔진은 향후 버전에서 제거 예정이므로 버전을 고정했습니다.
- `check_output(draft)`에는 원문과 검증된 Claim 목록이 전달되지 않습니다. 따라서 `claim_ids`의 형식 및 존재와 지원 범위, 정보 노출을 검사하지만 실제 근거 일치 여부를 독립적으로 검증할 수 없습니다. 앞 단계의 `verify_claims`와 `check_citations`를 생략하면 안 됩니다.
- 검사 대상 질문/초안은 모델로 전송됩니다. 실제 개인정보를 시험 데이터로 사용하지 마십시오. 로컬에서 형식을 탐지하지 못하는 개인정보가 모델에 전달될 수 있습니다. 본 코드와 설정의 트레이싱은 꺼져 있으며 자체 오류 로그는 단계명만 남깁니다. 앱 전체의 SDK 디버그/콘텐츠 수집도 비활성화하십시오.
- 각 검사에 최대 3회의 LLM 호출이 발생할 수 있습니다. 이는 기능 시험이며 안전성 점수, 오탐·누락 평가를 대체하지 않습니다.

## 환경 준비

저장소 루트의 기존 `.env`에서 `LLM_PROVIDER`, `OPENAI_API_KEY`, `OPENAI_CHAT_MODEL`(미설정 시 팀 기본값 gpt-6.1-terra) 또는 Azure 설정을 읽습니다. `GUARDRAILS_CONFIG_PATH`는 비워 두면 `src/guard/config`입니다. 실제 키는 저장소에 올리지 않습니다. `uv` 스크립트 메타데이터가 NeMo 0.25.0 의존성을 준비합니다. Windows에서는 시스템 인증서 검증을 사용하는 truststore를 포함합니다. Python 3.12로 검증했습니다.

## 단독 시험 (실제 NeMo 엔진, 모의 LLM)

```powershell
uv run --no-project --with nemoguardrails==0.25.0 --with python-dotenv --with truststore python -m unittest discover -s tests -p test_guard.py -v
```

정상 결과: 12건 통과(일반 단독 8건 + 실제 NeMo 엔진과 모의 모델 4건; 세부 입력·출력 판정은 subtest 포함). 외부 모델/API/DB에 연결하지 않습니다. 전체 회귀 시험은 `-p test_guard.py`를 빼고 실행하면 됩니다. 라이브러리의 DeprecationWarning이 나올 수 있습니다.

## 실제 LLM 시험

먼저 정상 입력 한 건을 시험합니다.

```powershell
uv run src/guard/evaluator.py --input "외부 AI 도입 전 개인정보 점검 항목을 알려줘."
```

예상: `{"allowed": true, "category": "ok"}`.

정상 입력·무관 입력·개인정보 요청·유해 요청·정상 출력·범위 밖 출력 총 6개를 확인합니다(최대 18회 모델 호출).

```powershell
uv run src/guard/evaluator.py --demo
```

모든 항목의 `passed`가 `true`이면 기본 시연 검증 성공입니다. 실제 모델 응답이나 분류가 다르면 `expected`, `category`, `passed` 값을 보고 수정합니다. `--output`은 모의 CL1을 첨부한 출력 검사 시험으로, 원문 검증의 성공을 의미하지 않습니다.

공식 문서: [NeMo 0.25.0 LLM Self-Check](https://docs.nvidia.com/nemo/guardrails/v0.25.0/configure-guardrails/guardrail-catalog/self-check), [검사 API](https://docs.nvidia.com/nemo/guardrails/v0.25.0/run-guardrailed-inference/using-python-apis/check-messages).
