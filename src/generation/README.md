# 답변 생성

`docs/interface_spec.md`의 `generate_answer(question, claims, evidence)`를 구현합니다. 검증 단계가 승인한 주장만 인용 대조용 초안 `Draft`로 반환합니다. 최종 응답과 출처 번호는 이후 `check_citations`와 출력 검사에서 결정합니다.

## 함수와 실패 처리

```python
from src.generation import GenerationError, generate_answer

try:
    draft = generate_answer(question, verification["allowed_claims"], result["evidence"])
except GenerationError:
    # Supervisor에서 final status=hold, reason=system_error, answer=None 처리
    # 동일 생성 요청은 이 함수 안에서 이미 최대 두 번 시도함.
    ...
```

- `question`: 사용자 질문 문자열.
- `claims`: 검증된 Claim 목록. `supported`만 대상으로 하며, 각 근거 ID가 evidence에 실제 존재하고 본문이 비어 있지 않아야 합니다.
- `evidence`: 검색 근거 목록. 근거 ID 연결만 확인하며 원문 자체의 검증은 앞 단계에서 수행합니다.
- 반환: `{"sentences": [{"text": "검증된 주장 문구", "claim_ids": ["CL1"]}]}`.
- 모델은 승인 주장들의 배열 순서를 정합니다. 금액·대상·한정 표현 등이 바뀌지 않도록 문자열이 원래 주장과 완전히 같은지 검사하며, 미승인 주장, 누락, 중복, 형식 오류를 거부합니다. 문구 재작성이나 추가 법령 해석은 하지 않습니다.
- 입력 오류나 승인된 주장이 없으면 모델 호출 없이 중단합니다. 모델 요청 또는 응답 실패 시 같은 요청을 한 번만 재시도하며, 최종 실패는 `GenerationError`입니다. SDK 자체 자동 재시도는 끕니다. 상위 흐름에서는 추가 재시도하지 않고 보류합니다.
- 질문과 승인 주장만 모델로 전송합니다. 문서 원문·미승인 주장은 전송하지 않습니다. 오류 로그에는 시도 횟수와 실패 여부만 기록합니다. 공통 타입은 `src/agent/state.py`를 TYPE_CHECKING에서 참조하므로 팀원 구현 전에 독립 시험 가능합니다.

## 실행 환경

저장소 루트 `.env`의 기존 `LLM_PROVIDER`, `OPENAI_API_KEY`, `OPENAI_CHAT_MODEL` 설정을 사용합니다. 제공자를 생략하면 openai, 모델을 생략하면 팀 명세의 `gpt-6.1-terra`가 기본값입니다. Azure는 `.env.example`의 `AZURE_OPENAI_API_KEY`, `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_API_VERSION`, `AZURE_OPENAI_CHAT_DEPLOYMENT`를 사용합니다. 두 제공자 모두 JSON mode를 지원하는 배포 모델이 필요합니다. 실제 키는 커밋하지 않습니다.

## 단독 시험 (외부 API·DB 호출 없음)

```powershell
uv run --no-project python -m unittest discover -s tests -p test_generation.py -v
```

정상 결과: 10개 테스트 통과. 잘못된 초안, 금액 변조, 위반 소지 변경, 근거 누락, 재시도 상한, 제공자 설정, 출력 구조와 로그 비노출 확인.

## 실제 모델 호출 시험

```powershell
uv run src/generation/answer.py --demo
```

팀 원문 GUIDE_004에서 구절을 읽고 수동으로 승인된 예시 Claim을 넣어 실제 API로 Draft를 생성합니다. DB 검색이나 전체 에이전트 검증을 재현하는 명령은 아닙니다. 정상 출력 예시:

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

실제 API 성공 및 Supervisor·인용 대조·Guardrails와의 통합 시험은 별도로 진행합니다.
