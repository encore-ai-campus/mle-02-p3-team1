# Streamlit 화면

AI Privacy Navigator의 사용자 화면을 구현합니다. 팀의 `docs/interface_spec.md` 1절 `FinalOutput`, `Citation`, `Path`, 6절 종료 규칙 및 안내 문구, 7절 반환 예시를 사용합니다. 화면은 Supervisor가 반환한 최종 결과를 표시하며 검색·추론·검증·가드레일을 직접 실행하지 않습니다.

## 파일 구성

| 파일 | 역할 |
|---|---|
| `src/ui/app.py` | 질문 입력, 결과·출처·그래프 경로·Trace ID 표시 |
| `src/ui/adapter.py` | FinalOutput 구조 검사, 표시 제한 및 실제 Supervisor 연결 |
| `src/ui/demo.py` | 명세 예시 기반 고정 시연 결과 |
| `src/ui/README.md` | 실행·테스트 및 통합 안내 |
| `tests/test_ui.py` | 반환값 검사 및 실제 Streamlit AppTest |

공통 타입은 팀의 `src/agent/state.py`에서 관리합니다. 이 모듈은 타입을 중복 정의하지 않으며, 팀원이 공통 타입 파일을 구현하기 전에도 데모를 실행할 수 있도록 TYPE_CHECKING에서만 가져옵니다.

## 실행 환경 및 실행 방법

저장소 최상위 폴더에서 실행합니다. Streamlit 1.68.0, Python 3.12에서 시험했습니다. 다음 명령은 프로젝트 의존성과 분리된 uv 환경에서 실행하므로 Supervisor나 API 키, Neo4j 연결이 필요하지 않습니다.

```powershell
uv run --no-project --with streamlit==1.68.0 streamlit run src/ui/app.py
```

브라우저에서 `http://localhost:8501`을 엽니다. 종료는 터미널에서 Ctrl+C입니다.

데모에서는 실제 질문의 의미를 분석하지 않습니다. 왼쪽의 시연 유형을 고른 후 임의의 **개인정보가 없는 질문**을 입력하고 **확인하기**를 누르면 해당 유형의 고정 예시를 표시합니다. 데모는 외부 LLM, DB, Langfuse를 호출하지 않습니다. 명세의 원문 예시는 실제 서비스 처리 결과가 아니라 화면 확인용입니다.

| 시연 유형 | 화면 확인 내용 |
|---|---|
| 정상 답변 · 그래프 | 답변, 인용 [1]·[2], 원문 구절, 3홉 경로 및 역방향 관계 |
| 정상 답변 · 벡터 | 답변, 인용 [1], 그래프 경로 없음 |
| 부분 답변 · 검색 전환 | 부분 답변, 제외된 주장, graph→vector, 2회차 |
| 답변 보류 | out_of_scope 안내, 답변 및 증거 원문 숨김 |
| 요청 차단 | input_blocked 안내, 답변 및 증거 원문 숨김 |
| 추가 확인 | ambiguous_target 안내, 답변 및 증거 원문 숨김 |
| 시스템 오류 | system_error 안내, 내부 예외 메시지 미표시 |

## 인터페이스 및 화면 표시

| FinalOutput 필드 | 화면 처리 |
|---|---|
| `status` | answered / partial / clarify / hold / refused |
| `answer` | answered, partial에만 표시. 인용 번호가 실제 citations 번호와 일치해야 함 |
| `message`, `reason` | 명세의 고정 안내 문구와 종료 코드. 사용자 질문을 다시 표시하지 않음 |
| `mode` | vector / graph / hybrid / 검색 없음 |
| `fallback`, `rounds` | 방식 전환 표시, 검색 라운드 0~2 |
| `citations` | 번호, 문서명, 문서·근거 ID, 원문 구절, 페이지, 원문 링크 |
| `paths` | 노드, 관계, 방향, 주경로 홉 수, 검증 관계·속성 확인 |
| `omitted_claims` | partial일 때 제외 수, 허용된 주장 ID 및 제한된 사유 |
| `trace_id` | Langfuse 32자리 16진수 실행 ID. 미반환 시 기록 없음 |
| `verified_claims` | 내부 검증용 데이터이므로 직접 출력하지 않음 |

페이지가 None이면 미확인으로 표시합니다. 링크의 HTTP/HTTPS 형식을 확인한 뒤 클릭할 수 있게 표시합니다. 주경로의 방향은 team Path 타입에서 그대로 가져옵니다. 예:

```text
<DEC_001> —(RAISED)→ <R06> ←(RAISED)— <DEC_004> —(HAS_OUTCOME)→ <DEC_004_M1>
```

이 경로는 주경로 3홉이며, FOR_REQUIREMENT 등 검증 관계는 홉 수에 더하지 않습니다. 데이터가 없는 경로를 화면에서 임의 생성하지 않습니다.

## 안전 처리

- hold, refused, clarify이면 잘못 전달된 답변이나 인용·그래프 경로도 표시하지 않습니다. 상태, 고정 안내 문구, 검색 요약 및 Trace ID만 남깁니다.
- answered/partial에 빈 답변, 빈 인용 또는 잘못된 인용 번호가 있으면 citation_failed 보류 처리합니다. 이는 화면의 방어적 구조 검사이며 원문 근거 검증을 대신하지 않습니다.
- 부분 답변에서 제외된 주장 원문과 내부 자유문장 사유는 표시하지 않습니다.
- 연결/실행 오류는 system_error로 처리하며 예외 메시지 원문을 화면에 출력하지 않습니다.
- 화면은 질문과 응답을 파일이나 Langfuse에 직접 저장하지 않습니다. 최신 화면 결과만 Streamlit 세션에 유지합니다. 실행 모드 변경, 신규 제출, 결과 초기화 시 기존 결과를 지웁니다. 운영에서는 Supervisor·SDK·서버 로그의 개인정보 비수집 정책을 별도로 확인해야 합니다.
- 화면 출력용 결과는 검증이 완료된 최종 응답만 전달받아야 합니다. Draft나 SearchResult를 FinalOutput 대신 넘기지 않습니다.

## 실제 Supervisor 연결 (팀 통합 시)

첨부된 인터페이스 명세는 각 처리 함수와 FinalOutput을 정의하지만 전체 Supervisor의 실제 진입 함수 이름은 명시하지 않습니다. 따라서 임의로 팀원 파일을 수정하거나 그래프를 다시 구현하지 않았습니다.

`AI_PRIVACY_RUNNER` 환경변수에 운영자가 승인한 실제 모듈과 함수 경로를 `module:function` 형식으로 지정합니다. 함수는 질문 문자열 1개를 받아 FinalOutput 딕셔너리를 반환해야 합니다. 아래는 연결 형식의 **예시**로, 함수가 실제로 존재할 때만 적용합니다.

```python
# 팀원과 합의해 제공할 어댑터의 함수 형식
from src.agent.state import FinalOutput

def run_question(question: str) -> FinalOutput:
    # 실제 Supervisor에 question을 전달하고 최종 output을 반환
    ...
```

Windows CMD 예시 (팀원이 해당 함수 경로를 제공한 뒤 적용):

```cmd
set "AI_PRIVACY_RUNNER=src.agent.graph:run_question"
uv run --with streamlit==1.68.0 streamlit run src/ui/app.py
```

실제 함수가 다른 경로라면 환경변수 값을 바꿉니다. 팀 프로젝트 환경에는 Supervisor, LangGraph, Neo4j, LLM, guardrails, dotenv 등 실제 파이프라인의 의존성 및 .env 설정이 준비되어야 합니다. 실제 연결 시험에서는 왼쪽 실행 모드에서 **실제**를 선택합니다. 연결 실패 시 모의 답변으로 자동 대체하지 않고 보류합니다.

Langfuse Trace ID는 Supervisor가 FinalOutput에 넣어 반환해야 합니다. 화면에서 별도 Trace를 생성하지 않습니다. 모의 실행은 Trace ID 기록 없음으로 표시됩니다.

## 테스트

프로젝트 최상위 폴더에서 실행합니다.

```powershell
uv run --no-project --with streamlit==1.68.0 python -m unittest discover -s tests -p test_ui.py -v
```

실제 시험 결과 (2026-12-21, Python 3.12.16 / Streamlit 1.68.0): **15개 통과**.

- 어댑터 7개: 명세 상태, 차단 원문 숨김, 인용 번호 검사, 그래프 방향, 안전한 링크, 연결 오류, 메타데이터 및 Trace ID.
- 실제 Streamlit AppTest 8개: 질문 공백, 그래프·벡터, 부분 답변, 보류·차단·추가 확인·시스템 오류, 초기화, 모의 Supervisor 연결, 모의 Supervisor 예외.
- 로컬 서버 기동 확인: `/_stcore/health` 응답 ok, 메인 페이지 HTTP 200.

AppTest는 실제 Streamlit 실행 엔진에서 위젯 조작과 출력 확인을 수행하지만 실제 브라우저의 시각 렌더링 시험을 대체하지 않습니다. Windows 사용자 환경 화면 및 실제 Supervisor, LLM, 검색 DB, Langfuse 연결을 포함한 통합 시험은 추후 진행합니다.

공식 참고 문서: [Streamlit AppTest](https://docs.streamlit.io/develop/concepts/app-testing/get-started), [입력 폼](https://docs.streamlit.io/develop/concepts/architecture/forms).
