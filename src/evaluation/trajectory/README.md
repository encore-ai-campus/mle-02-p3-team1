# Trajectory 실행 경로 기록·평가

## 1. 무엇을 확인하나요?

- Supervisor가 질문을 받은 뒤 **어떤 분기를 거쳐 종료했는지** 기록하는 도구
- 예: 최초 검색 → 검증 → 보완 검색 → 재검증 → 답변 생성 → 종료
- 검색 결과를 다시 계산하거나 Supervisor의 판단을 변경하지 않음
- 최종 24문항 원장의 기대 검색 방식과 실제 최종 검색 방식을 대조함
- 검색 방식이 다르다고 해서 무조건 답변이 틀린 것은 아님. 답변의 정답 여부, 처분 귀속·금액 정확성, RAGAS는 별도 평가 대상임

## 2. 최신 팀 명세와 담당 범위

- 기준: `docs/interface_spec.md` 1절·6절·8절, `docs/architecture.md` 3.5절·8절·9절·10절, `eval/questions_eval.jsonl` (2026-12-24 확인)
- 실제 호출 기준: main `1b607e4` (#26·#20·#19 병합 반영)의 `src.agent.graph.run(question, svc=None, question_id=None)`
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
- 최신 Supervisor의 실제 분기: S01(질문 해석), S04(그래프 실패 후 벡터 전환), S07(충분성 및 보완 검색 판단), S08(보완 검색), S13(최종 종료). 실행된 순서와 기록만 보존하며 없는 규칙을 보충하지 않음
- 무검색 종료(S01) 또는 근거 부족·충돌 종료(S07) 뒤 같은 회차의 S13이 기록될 수 있음. 최종 S13의 target·round·reason은 출력의 종료 상태와 일치해야 함
- 입력 차단은 refused / input_blocked / 0회 및 S13, 입력 검사 장애는 hold / system_error / 0회 및 S13을 기록함. 빈 trajectory는 형식 오류로 처리
- 실제 실행 ID는 Supervisor가 생성하여 output.trace_id로 반환함. 0이 아닌 32자리 16진수 ID인지 검증하고 원본을 기록함. 모의 실행에서는 평가기가 발급한 ID와 반환 ID의 일치 여부도 확인함. 실제 호출 오류로 ID가 반환되지 않으면 null로 기록하며 임의 ID를 만들지 않음. Langfuse 서버 저장 여부를 보증하지 않음
- 질문·답변·원문·검색어·생성 초안·외부 예외 전문을 리포트에 저장하지 않음
- 사유 코드는 명세의 상태와 오류 코드 및 확인된 분기 코드의 안전 목록으로 검사함. S01의 질문 해석 코드(guide, case_compare, case_check, case_outcome, general, out_of_scope, ambiguous) 포함. 아직 합의되지 않은 새 코드는 그대로 기록하지 않고 unrecognized_reason_code로 표시하며 담당자 확인 후 목록 갱신
- Supervisor 규칙 자체의 정확성까지 자동 판정하지 않음. 규칙 순서와 의미, 질문별 예상 보류·차단·답변 여부는 원장 및 설계와 대조하여 수동 검토

## 3. 실행 방법

저장소 루트(README.md와 requirements.txt가 있는 폴더)에서 실행. 의존성 설치 및 프로젝트 가상환경 활성화 후 다음 명령 사용.

### 3.1 단위 시험 (DB·LLM 사용 없음)

```cmd
python -m unittest discover -s tests -p test_trajectory_eval.py -v
```

기존 13개 시험을 재사용·보완하고 최신 반환 형식 검증 시험 6개 추가. 2026-12-24 사용자 로컬 환경에서 **19개 단위 시험 모두 통과**.

### 3.2 모의 시험 (DB·LLM 사용 없음)

```cmd
python src/evaluation/trajectory/evaluate.py --demo
```

- 합성 입력 4개: 최초 검색, 보완 검색, 입력 차단, 검색 방식 불일치
- 실제 모의 시험 결과: 유효 기록 4/4, 방식 일치 3/4, 미실행 0 (2026-12-24 확인)
- 일부러 넣은 방식 불일치가 계산에 반영되는지 확인하는 예시임. 실제 시스템 성능이 아님
- 결과: `reports/trajectory/demo/<실행 ID>/`

### 3.3 실제 Supervisor 연결 확인 (먼저 한 문항)

최신 main의 공개 API `run(question, question_id=...)`가 `PublicResult`를 반환하므로 평가기는 이를 그대로 수신함. **판단 규칙이나 내부 상태를 변경하거나 레거시 기록을 S01~S13으로 추정하여 변환하지 않음.** 실제 LLM·DB·기록 환경 설정 후 아래 명령 실행.

```cmd
python src/evaluation/trajectory/evaluate.py --live --question-id EV01
```

- 질문과 question_id만 전달하여 공개 `run()` 호출. 기본 서비스 생성 및 Trace ID 발급은 Supervisor에 맡김.
- 별도 서비스 생성 함수가 필요한 경우 담당자가 제공한 `module:callable`을 `--services-factory` 옵션으로 지정하여 반환 서비스를 run()의 svc 인자로 전달
- 실행 준비 실패 시 평가 질문을 호출하지 않고 종료(종료 코드 2)
- 실제 한 문항에서 형식 불일치나 실행 오류 발생 시 중단(종료 코드 1), 오류 코드를 확인하고 담당자에게 공유
- 결과: `reports/trajectory/live/<실행 ID>/`
- 2026-12-24 EV01 예비 평가: 유효 기록 1/1, 미실행 0, scope=preview 확인

### 3.4 공식 24문항 기록 (한 문항 확인 완료 후)

```cmd
python src/evaluation/trajectory/evaluate.py --live --official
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
| trace_id | Supervisor가 실제 반환한 실행 ID(live), 합성 실행 ID(demo); 반환되지 않은 경우 null |
| trajectory | rule·target·reason·round 목록 |
| scope | demo / preview / official / official_incomplete |

- 방식 일치율 = 방식이 일치한 유효 문항 수 / 유효 문항 수. 유효 문항이 없으면 null
- primary, control, diagnostic_related, diagnostic_no_gold별 집계
- 검색을 하지 않았다면 mode=null을 기대 방식 none과 비교
- 기대 방식은 원장의 expected_route, 실제 방식은 **최종 output.mode**. 전환 전 최초 방식은 이 기록만으로 확인 불가
- EV10·EV21처럼 control 문항도 실제 검색 필요 여부가 다르므로 원장의 기대 방식을 그대로 사용
- 방식 일치율은 검색 방식 확인용 지표이며 답변 정확도나 RAGAS 점수가 아님
- 실제 평가 후에는 불일치 문항의 기대 답변/보류 사유를 원장과 대조하고, 필요한 경우 Trace ID로 확인

## 5. 최초 공식 평가 결과 (2026-12-24)

최종 재평가 결과는 [trajectory 리포트](../../../docs/trajectory.md)에 있음.

### 5.1 평가 조건 및 기록 검증

- Supervisor 기준: main `1b607e4` (#26·#20·#19 병합 반영), #22 최신 공개 반환 형식 연동
- 고정 원장: `eval/questions_eval.jsonl`, 24문항, 원장 SHA-256 일치 확인
- 실행 ID: `20261224T085557Z_24aac0b9`
- 평가 구분: `official`, complete=true
- 결과 파일: [summary.json](../../../eval/results/trajectory/live/20261224T085557Z_24aac0b9/summary.json), [per_question.csv](../../../eval/results/trajectory/live/20261224T085557Z_24aac0b9/per_question.csv)

| 항목 | 결과 |
|---|---:|
| 전체 문항 | 24 |
| 유효 기록 | 24/24 (100%) |
| 형식 불일치·호출 오류·미실행 | 각각 0 |
| 검색 방식 일치 | 15/24 (62.5%) |
| 검색 방식 불일치 | 9/24 (37.5%) |
| 고유 Trace ID | 24/24 |
| 최종 S13 종료 기록 일치 | 24/24 |

JSON·CSV의 전체 24문항 기록과 집계 수치 일치 확인. 여기서 기록 성공은 실제 답변의 정답 여부나 시스템 처리 성공을 의미하지 않음.

### 5.2 평가 그룹별 검색 방식 일치율

| 그룹 | 일치 / 전체 | 일치율 |
|---|---:|---:|
| primary | 11/16 | 68.75% |
| control | 3/5 | 60.0% |
| diagnostic_related | 0/2 | 0.0% |
| diagnostic_no_gold | 1/1 | 100.0% |
| 전체 | 15/24 | 62.5% |

### 5.3 기대 검색 방식별 일치율

| 기대 검색 방식 | 일치 / 전체 | 일치율 |
|---|---:|---:|
| graph | 8/13 | 61.54% |
| vector | 3/6 | 50.0% |
| hybrid | 1/2 | 50.0% |
| none | 3/3 | 100.0% |
| 전체 | 15/24 | 62.5% |

실제 최종 방식 분포: vector 9, graph 8, hybrid 3, none 4문항.

### 5.4 응답 상태 및 완료 검색 회차

| 최종 응답 상태 | 문항 수 |
|---|---:|
| answered | 6 |
| partial | 6 |
| hold | 10 |
| clarify | 1 |
| refused | 1 |

- 보류 10문항: insufficient_evidence 7, out_of_scope 2, system_error 1
- 완료 검색 회차: 0회 4문항, 1회 12문항, 2회 8문항
- 실제 분기 규칙 기록 횟수: S01 23회, S07 28회, S08 8회, S13 24회. 해당 횟수는 실행된 결정의 기록 수이며 경로 정답률이 아님
- 입력 차단과 무검색 종료, 보완 검색 이후 근거 부족 종료의 분기 기록 확인

### 5.5 불일치 문항 및 추가 확인 사항

| 문항 ID | 기대 방식 | 실제 최종 방식 | 관찰된 상태 |
|---|---|---|---|
| EV03, EV04 | vector | hybrid | answered |
| EV07, EV19, EV20, EV21, EV23 | graph | vector | hold / insufficient_evidence |
| EV08 | vector | none | clarify / ambiguous_target |
| EV10 | hybrid | vector | partial |

- 그래프 기대 문항 중 벡터로 기록된 5문항은 모두 근거 부족 보류. 해당 문항에서 그래프→벡터 fallback 코드가 기록되지 않았으므로 최초 방식이나 전환 경로를 추정하지 않음. 실제 질문 해석·검색 세부 기록 확인 필요
- EV02: S07 sufficient / response 뒤 S13 insufficient_evidence로 보류. 응답 단계 원인 확인 필요
- EV06: S07 sufficient / response 뒤 S13 system_error로 보류. 평가기는 정상적으로 이 상태와 Trace ID를 기록했으나, 실제 시스템 처리 오류 원인 확인 필요
- 검색 방식 불일치만으로 답변 또는 분기 판단이 틀렸다고 단정할 수 없음. 원장의 기대 답변·종료 조건과 대조하고 필요하면 Trace ID를 이용해 세부 실행 기록 확인

## 6. 검증 상태

- 최신 main의 공개 호출, 실제 분기 코드, 종료 기록 구조 확인 및 평가기 반영
- 공식 24문항 원장 및 기존 SHA-256 일치 확인. 검색 방식 일치율 산정 기준 유지
- 로컬 단위 시험 19개 통과, 모의 평가 4/4, 실제 EV01 예비 평가 1/1, 공식 평가 24/24 유효 기록 확인
- 검색 방식 불일치 문항과 EV02·EV06 종료 원인 분석은 [trajectory 리포트](../../../docs/trajectory.md)에 정리되어 있다. 실제 답변 정확도 및 RAGAS 평가와 구분한다.
- 전체 회귀 테스트와 다른 PC 재현 결과는 trajectory 리포트에 있으며, Langfuse 서버에서 Trace가 조회된다(2026-12-27 검수).
- 미등록 사유 코드 또는 계약 오류 확인 시 담당자와 협의. 레거시 기록을 자동으로 재해석하지 않음

기존 Supervisor, Langfuse 실제 연결, 검색·답변 판단, 원장, Streamlit 기능 변경 없음.
