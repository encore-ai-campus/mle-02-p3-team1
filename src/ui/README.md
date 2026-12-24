# Streamlit 화면

AI Privacy Navigator의 사용자 화면. 최신 `docs/interface_spec.md`를 기준으로 Supervisor가 반환한 최종 답변과 출처, 검색 경로, 실행 이력을 표시한다. 화면이 검색·추론·검증·가드레일을 별도로 실행하지 않는다.

- 기준: 2026-12-24 PR #17 병합 후 main의 인터페이스 명세 및 실제 Supervisor 코드
- 현재 구현: 단일 질문 처리. 복수 질문의 최대 3개 하위 질문 분리 실행은 앞으로의 확장 명세이며 아직 구현 대상이 아님.

## 1. 파일 구성

| 파일 | 역할 |
|---|---|
| `app.py` (저장소 루트) | 팀 README에 맞춘 Streamlit 실행 진입점 |
| `src/ui/app.py` | 질문 입력, 추가 확인 질문 처리, 답변과 출처·경로·실행 이력 표시 |
| `src/ui/adapter.py` | Request 구성, PublicResult 구조 검사, 화면 출력 제한 및 Supervisor 연결 |
| `src/ui/demo.py` | 명세 예시 기반 8개 모의 응답 |
| `src/ui/README.md` | 실행·테스트 및 통합 안내 |
| `tests/test_ui.py` | 어댑터 단위 테스트와 Streamlit AppTest |

공통 타입은 팀의 `src/agent/state.py`에서 관리한다. UI는 타입을 중복 정의하지 않으며, 공식 Supervisor 구현 전에도 데모를 실행할 수 있도록 타입 주석에 한해 참조한다.

## 2. 데모 실행 (Windows CMD)

저장소 최상위 폴더에서 실행.

```cmd
uv run --no-project --with streamlit==1.68.0 streamlit run app.py
```

- 브라우저 주소: http://localhost:8501
- 종료: 터미널에서 Ctrl+C
- 기존 실행 명령인 `uv run --no-project --with streamlit==1.68.0 streamlit run src/ui/app.py`도 사용 가능.
- 데모는 Neo4j, LLM, Langfuse, API 키 없이 실행 가능.

왼쪽 시연 유형을 선택하고, 개인정보가 없는 임의의 질문을 입력한 뒤 **확인하기** 선택. 입력 질문을 실제 분석하는 것이 아니라 선택한 유형의 고정 데이터를 표시한다.

| 시연 유형 | 확인 내용 |
|---|---|
| 정상 답변 · 그래프 | 전체 답변, 인용 [1]·[2], 원문, 3홉 경로, 모의 분기 이력 |
| 정상 답변 · 벡터 | 전체 답변, 인용 [1], 그래프 경로 없음, 모의 분기 이력 |
| 부분 답변 · 검색 전환 | 확인된 범위의 답변, 제외된 주장 수, graph→vector, 2회차 |
| 답변 보류 | out_of_scope 안내, 답변·출처 숨김 |
| 요청 차단 | input_blocked 안내, 답변·출처 숨김 |
| 추가 확인 | ambiguous_target 안내, 답변·출처 숨김 |
| 복수 질문 · 범위 선택 | multiple_intents 안내, 한 질문 선택 요청 |
| 시스템 오류 | system_error 안내, 내부 예외 전문 숨김 |

모의 데이터는 실제 서비스 처리 결과가 아니며 Langfuse 기록이 생성되지 않는다. 전체 답변의 모의 분기 이력은 Decision 형식의 화면 확인용 예시다.

## 3. 최신 인터페이스 연결

### 입력: Request

질문 입력창에서 받은 문자열을 다음 형식의 딕셔너리로 변환한다.

```python
{
    "question": "해외에서 개인정보를 조회해도 국외이전인가?",
    "question_id": None,
    "trace_id": "abababababababababababababababab"
}
```

- question: 사용자가 입력한 질문(문자열).
- question_id: 일반 사용자 질문이므로 None. 평가 문항 식별자는 별도 평가 모듈의 역할.
- trace_id: 각 실행에 새로 만든 UUID의 32자리 16진수 문자열. UI가 실행 ID를 준비하며 실제 추적 전송은 Supervisor와 trace 모듈의 역할.

### 출력: PublicResult

Supervisor가 반환하는 딕셔너리의 두 필드.

| 필드 | 역할 |
|---|---|
| output (FinalOutput) | 최종 답변, 출처, 상태 등 사용자에게 표시할 결과 |
| trajectory (list[Decision]) | Supervisor 분기 규칙, 다음 단계, 사유 코드, 완료된 검색 회차 |

현재 main의 `run(question)`은 FinalOutput만 반환한다. UI는 실제 `build_supervisor().invoke()`의 결과에서 output과 공개 가능한 trajectory만 꺼낸다. 외부 지정 runner는 기존 PublicResult 계약을 그대로 요구한다. 자동으로 데모 답변으로 대체하지 않는다.

| FinalOutput 필드 | 화면 처리 |
|---|---|
| status | answered / partial / clarify / hold / refused |
| answer | answered, partial에만 표시. 복사할 수 있는 코드 블록으로 표시. 현재 Supervisor의 번호 없는 답변은 두 검사 통과를 확인한 경우에만 전체 출처 목록과 안내를 별도로 표시 |
| message, reason | 명세의 고정 안내 문구와 종료 코드 |
| mode | vector / graph / hybrid / 검색 없음 |
| fallback, rounds | 방식 전환 표시, 현재 단일 질문의 검색 라운드 0~2 |
| citations | 번호, 문서명, 문서·근거 ID, 원문 구절, 페이지, HTTP(S) 원문 링크 |
| paths | 경로 ID, 노드, 관계 방향, 주경로 홉 수, 허용된 검증 관계 및 속성 확인 코드 |
| omitted_claims | partial 및 근거 부족·충돌로 보류된 경우 제외 수, 주장 ID, 사유, 대조 근거 ID. 공개 결과의 누락 text는 보존하되 검증되지 않은 자유문장은 화면에 표시하지 않음 |
| trace_id | 동일 요청의 유효한 실행 ID만 표시. 미반환 시 기록 없음 |
| verified_claims, related_claims | 화면에서 독립적으로 주장이나 참고 답변을 재작성하지 않음. Supervisor의 최종 답변을 그대로 표시 |

그래프 경로 예시:

```text
<DEC_001> —(RAISED)→ <R06> ←(RAISED)— <DEC_004> —(HAS_OUTCOME)→ <DEC_004_M1>
```

주경로 3홉. FOR_REQUIREMENT는 귀속 확인 관계이므로 주경로 홉 수에 더하지 않는다. 경로가 없으면 임의 생성하지 않는다.

실행 추적 영역에서는 trajectory의 허용된 필드 네 가지만 표로 표시한다. 규칙 S01~S13, 대상 search/assessment/response/__end__, 완료 회차 0~2. 알려지지 않은 사유 코드는 unknown으로 표시한다. 추후 정해지는 사유 코드는 허용 목록을 팀과 함께 갱신한다.

## 4. 추가 확인 질문 (실제 모드)

1. Supervisor가 clarify 상태(ambiguous_target 또는 multiple_intents 등)를 반환.
2. 화면에 확인 요청과 안내를 표시하고 원래 질문만 세션에 일시 보존.
3. 사용자가 추가 답변을 입력하면 기존 질문에 '\n\n추가 확인: ' 뒤에 새 답변을 붙여 Request 생성.
4. 새로운 trace_id로 Supervisor를 별도 호출. 이전 검색 결과, 대체 질의, 검증 결과, 회차, 분기 이력은 전달하지 않음.
5. clarify가 아니면 보존한 질문 삭제. 다른 질문을 시작하려면 **결과 초기화** 선택.

입력과 합친 질문의 최대 길이는 UI에서 2,000자로 제한한다. 복수 질문은 현재 범위 선택 요청으로 처리하며 자동 분리하지 않는다. 데모의 추가 확인은 고정 예시이며 실제 연속 요청 처리는 모의 runner를 연결한 테스트에서 확인한다.

## 5. 실제 Supervisor 연결 (Windows CMD)

저장소 루트에서 실행한다. 팀의 `.env`와 DB·API 설정을 먼저 준비한다.

```cmd
set "AI_PRIVACY_RUNNER="
uv run --no-project --with-requirements requirements.txt streamlit run app.py
```

1. 왼쪽 실행 모드에서 **실제** 선택. 데모와 실제 결과를 구분함.
2. 질문 입력 후 확인하기 선택.
3. UI가 Request를 만들고 현재 main의 `src.agent.graph.build_supervisor()`를 호출.
4. 실제 Supervisor의 검증·생성·출력 검사 종료 후 공개 결과 표시. 검색이나 답변을 UI에서 다시 수행하지 않음.
5. Trace ID는 복사 가능. Langfuse 저장 여부는 별도 조회 필요.

기존 main의 `run()`은 FinalOutput만 돌려주므로 같은 Supervisor의 `build_supervisor().invoke()`를 사용한다. 사용자 입력은 Request의 세 필드로 제한하고 내부 상태의 빈 초기값은 기존 run()과 동일하게 구성한다. 수림님 담당 코드나 판단 규칙은 수정하지 않는다.

### 현재 코드와 최신 명세의 차이

| 구분 | 현재 UI 처리 |
|---|---|
| 문장별 인용 번호 | 현재 Supervisor가 문장 번호를 붙이지 않음. 실제 cite_check와 output_guard가 모두 통과한 답변만 그대로 표시하고, 출처 목록은 분리하여 안내. 없는 번호 임의 생성 금지 |
| trajectory | 현재 Supervisor의 일부 기록은 target이 없음. 완전한 Decision 형식의 공개 기록만 표시. 임의 해석·생성 금지 |
| Trace ID | Request의 UUID가 Supervisor에서 동일하게 반환될 때만 표시. Langfuse 실제 연결은 별도 팀 작업 |
| 누락 항목 | 부분 답변 및 근거 부족·충돌 보류의 공개 omitted_claims 유지. 검증되지 않은 문구는 화면 미표시 |

이는 현재 main과의 호환 연결이다. 공식 `build_graph(svc)` 및 PublicResult 반환 방식 확정 후에는 기존 외부 runner 설정을 이용한다. 예를 들어 팀에서 지정한 실제 함수 경로가 있다면:

```cmd
set "AI_PRIVACY_RUNNER=실제모듈경로:실제함수명"
uv run --no-project --with-requirements requirements.txt streamlit run app.py
```

명시적으로 지정한 runner는 Request → PublicResult 계약과 인용 번호 일치 검사를 그대로 적용한다. 연결 오류를 데모 응답으로 숨기지 않는다. 기존 Supervisor의 문장별 번호·분기 누락을 UI가 재구성하지 않으므로 정식 통합 전 팀 확인이 필요하다.

## 6. 안전 및 공개 범위

- 보류·차단·확인 질문 상태에서는 답변, 인용, 경로를 화면에 표시하지 않음. 근거 부족·충돌 보류에서는 공개 누락 ID·사유만 안내.
- 일반 runner와 데모에서는 답변의 인용 번호와 citations 번호가 일치해야 함. 현재 Supervisor 기본 연결은 실제 인용 및 출력 검사에 모두 통과한 번호 없는 답변만 예외적으로 전체 출처와 분리 표시. 잘못된 번호는 보류. 이 구조 검사는 실제 근거·주장 검증을 대체하지 않음.
- 공개 필드 이외의 내부 상태, 생성 초안, 검색어, 예외 전문 및 검증되지 않은 자유문장 사유 미표시.
- UI 자체는 질문과 응답을 파일 또는 Langfuse에 기록하지 않음. 실제 답변 완료·부분 답변의 질문만 결과 위에 표시. 차단·보류·오류 질문은 결과 화면에 재표시하지 않음. 추가 확인 질문만 다음 입력을 위해 일시 보존.
- 신규 실행, 확인 완료, 실행 모드 변경 및 초기화 시 기존 상태 정리. 운영 시 Supervisor와 SDK의 별도 로그 정책 확인 필요.

## 7. 테스트

저장소 루트에서 실행.

```cmd
uv run --no-project --with-requirements requirements.txt python -m unittest discover -s tests -p test_ui.py -v
```

Python 3.12.16 / Streamlit 1.68.0에서 검증: UI 관련 27개 테스트(기존 22개 + 신규 5개) 통과. 실제 main Supervisor 그래프를 외부 서비스 모의 처리하여 실행한 통합 시험 포함. 전체 회귀 테스트는 사용자가 직접 실행.

- 어댑터 단위 테스트: Request 세 필드, 고유 ID, PublicResult 구조, 인용·경로 검사, 분기 기록 필드 제한, 예외·잘못된 ID 처리.
- 실제 Streamlit AppTest: 8개 시연 유형의 결과 표시, 빈 입력, 검색 전환, 출처, 초기화, 모의 Supervisor 정상·오류 응답, 추가 확인 이후 독립 실행, 초기화·모드 변경에 따른 이전 질문 삭제.
- AppTest는 실제 Streamlit 실행 엔진을 사용하나 브라우저의 시각적 렌더링이나 실제 Neo4j/LLM/Langfuse 통합 시험을 대체하지 않음.

Neo4j·OpenAI·NeMo·Langfuse에 실제 접속하는 종단 간 시연은 사용자 로컬 환경에서 수행한다. 일정표의 시연 질문 5개를 사용한다. 문장별 인용 번호 및 Decision 형식은 팀이 후속 반영한 뒤 다시 확인한다.
