# Trajectory 실행 경로 기록·평가

## 1. 무엇을 확인하나요?

- Supervisor가 질문을 받은 뒤 **어떤 분기를 거쳐 종료했는지** 기록하는 도구
- 예: 최초 검색 → 검증 → 보완 검색 → 재검증 → 답변 생성 → 종료
- 검색 결과를 다시 계산하거나 Supervisor의 판단을 변경하지 않음
- 최종 24문항 원장의 기대 검색 방식과 실제 최종 검색 방식을 대조함
- 검색 방식이 다르다고 해서 무조건 답변이 틀린 것은 아님. 답변의 정답 여부, 처분 귀속·금액 정확성, RAGAS는 별도 평가 대상임

## 2. 최신 팀 명세와 담당 범위

- 기준: `docs/interface_spec.md` 1절·6절·8절, `docs/architecture.md` 3.5절·8절·9절·10절, `eval/questions_eval.jsonl` (2026-12-24 확인)
- Supervisor가 반환하는 `PublicResult`에서 `output`과 `trajectory`만 수신
- 분기 기록은 명세대로 다음 네 항목만 사용

| 항목 | 뜻 | 예시 |
|---|---|---|
| rule | 적용된 분기 규칙 번호 | S03 |
| target | 다음 실행 단계 | search |
| reason | 그 결정을 내린 사유 코드 | initial |
| round | 해당 시점까지 완료한 검색 횟수 | 0 |

- target: search, assessment, response, __end__
- rule: S01~S13, 검색 회차: 0~2
- 예시(명세 8절): S03 → S04 → S12 → S04 → S10 → S13, 완료 검색 회차 0 → 1 → 1 → 2 → 2 → 2
- 입력 검사가 차단하고 Supervisor에 들어가지 않은 경우에는 refused / input_blocked / 0회에서 빈 trajectory 허용
- 출력의 trace_id는 요청에 발급한 ID와 일치해야 함. Langfuse 서버 저장 여부를 보증하지 않음
- 질문·답변·원문·검색어·생성 초안·외부 예외 전문을 리포트에 저장하지 않음
- 사유 코드는 명세의 상태와 오류 코드 및 확인된 분기 코드의 안전 목록으로 검사함. 아직 합의되지 않은 새 코드는 그대로 기록하지 않고 unrecognized_reason_code로 표시하며 담당자 확인 후 목록 갱신
- Supervisor 규칙 자체의 정확성까지 자동 판정하지 않음. 규칙 순서와 의미, 질문별 예상 보류·차단·답변 여부는 원장 및 설계와 대조하여 수동 검토

## 3. 실행 방법

저장소 루트(README.md와 requirements.txt가 있는 폴더)에서 실행.

### 3.1 단위 시험 (DB·LLM 사용 없음)

```cmd
uv run --no-project python -m unittest discover -s tests -p test_trajectory_eval.py -v
```

현재 제공본: 13개 단위 시험 통과.

### 3.2 모의 시험 (DB·LLM 사용 없음)

```cmd
uv run --no-project python src/evaluation/trajectory/evaluate.py --demo
```

- 합성 입력 4개: 최초 검색, 보완 검색, 입력 차단, 검색 방식 불일치
- 예상: 유효 기록 4/4, 방식 일치 3/4
- 일부러 넣은 방식 불일치가 계산에 반영되는지 확인하는 예시임. 실제 시스템 성능이 아님
- 결과: `reports/trajectory/demo/<실행 ID>/`

### 3.3 실제 Supervisor 연결 확인 (먼저 한 문항)

현재 확인한 main에서는 `src/agent/graph.py`에 기존 `build_supervisor()`만 있고 명세 1절의 `build_graph(svc)` 공개 호출이 아직 없음. 또한 기존 trajectory에 stage·query 등이 섞여 있으며 target이 빠져 있음. **판단 규칙을 고치거나 레거시 기록을 S01~S13으로 추정하여 변환하지 않음.** 담당자의 연결 수정 후 아래 명령 실행.

```cmd
uv run --no-project --with-requirements requirements.txt python src/evaluation/trajectory/evaluate.py --live --question-id EV01
```

- `build_graph`와 Services 생성 방식 사용. `src.agent.graph.default_services()`가 있으면 이를 호출하고, 없으면 기본 서비스가 내장된 `build_graph()`를 사용함.
- 인자가 필요한 별도 서비스 생성 함수가 있다면 담당자가 알려 준 실제 `module:callable`을 `--services-factory` 옵션으로 지정
- 실행 준비 실패 시 평가 질문을 호출하지 않고 종료(종료 코드 2)
- 실제 한 문항에서 형식 불일치나 실행 오류 발생 시 중단(종료 코드 1), 오류 코드를 확인하고 담당자에게 공유
- 결과: `reports/trajectory/live/<실행 ID>/`

### 3.4 공식 24문항 기록 (한 문항 확인 완료 후)

```cmd
uv run --no-project --with-requirements requirements.txt python src/evaluation/trajectory/evaluate.py --live --official
```

- `eval/questions_eval.jsonl`: 팀 고정 원장 24문항 (primary 16, control 5, diagnostic 3)
- 2026-12-24 확인한 고정 원장의 SHA-256과 고정 라벨·ID를 확인함. Windows 줄바꿈 및 BOM 차이만 정규화하여 비교
- 팀이 공식 원장을 다시 고정한다면 확인된 원장과 해시로 갱신 필요
- 질문당 Supervisor 한 번 호출. 모델·검색 설정·회차 판단은 기존 Supervisor와 동일
- 실행 중 계약 오류가 발생하면 남은 문항은 not_run으로 기록하고 공식 결과로 확정하지 않음
- 정상적으로 반환된 검색 방식 불일치는 오류로 간주하지 않고 있는 그대로 기록, 다음 문항 진행
- 결과: `eval/results/trajectory/live/<실행 ID>/`
- 모의 실행·한 문항 예비 실행·미완료 공식 실행을 공식 평가 성능으로 사용하지 않음

## 4. 결과 파일을 보는 방법

| 파일 | 내용 |
|---|---|
| summary.json | 전체 집계, 문항별 상태와 안전한 분기 기록 |
| per_question.csv | 문항별 기대/실제 방식, 상태, 사유, 회차, Trace ID, 규칙 순서 |

| 주요 값 | 의미 |
|---|---|
| record_status | ok = 유효 기록, invalid = 형식 불일치, error = 호출 오류, not_run = 미실행 |
| route_match | 기대 검색 방식과 최종 mode 일치 여부. 오류·미실행은 null |
| status / reason | 최종 답변 상태·종료 사유. 성공 여부를 따로 확인 |
| rounds | 완료한 검색 횟수 |
| fallback | 그래프에서 벡터로 전환한 사실 (해당 시) |
| trace_id | Langfuse 조회와 연결할 수 있는 요청 실행 ID |
| trajectory | rule·target·reason·round 목록 |
| scope | demo / preview / official / official_incomplete |

- 방식 일치율 = 방식이 일치한 유효 문항 수 / 유효 문항 수. 유효 문항이 없으면 null
- primary, control, diagnostic_related, diagnostic_no_gold별 집계
- 검색을 하지 않았다면 mode=null을 기대 방식 none과 비교
- 기대 방식은 원장의 expected_route, 실제 방식은 **최종 output.mode**. 전환 전 최초 방식은 이 기록만으로 확인 불가
- EV10·EV21처럼 control 문항도 실제 검색 필요 여부가 다르므로 원장의 기대 방식을 그대로 사용
- 방식 일치율은 검색 방식 확인용 지표이며 답변 정확도나 RAGAS 점수가 아님
- 실제 평가 후에는 불일치 문항의 기대 답변/보류 사유를 원장과 대조하고, 필요한 경우 Trace ID로 확인

## 5. 협의 필요 사항

- Supervisor에서 `build_graph(svc)`로 실제 실행할 수 있는 공개 호출 및 서비스 생성 함수 확인
- `PublicResult.trajectory`를 네 필드로 반환하고 완료된 검색 횟수와 종료 분기 기록
- 입력 검사 차단 이외에 Supervisor 호출 전 검사 장애로 빈 기록이 나오는 경우의 처리 문서 확인
- 분기별 사유 코드 목록 확정. 코드 내용이 없는 레거시 기록은 자동으로 재해석하지 않음

기존 Supervisor, Langfuse 실제 연결, 검색·답변 판단, 원장, Streamlit 기능 변경 없음. 최종 실데이터 평가와 리포트 확정은 Supervisor의 최신 계약 적용 후 진행.
