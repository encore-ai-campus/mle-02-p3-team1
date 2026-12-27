# Trajectory 실행 경로 평가 리포트

AI Privacy Navigator · 1팀 노드플로우

- 작성일: 2026-12-25
- 문서 상태: **최종 공식 평가 리포트 — main `510f46f` 기준 (2026-12-25)**
- 최초 공식 평가일: 2026-12-24
- 중간 공식 재평가: 2026-12-25 · 별도 PC · main `cbadc61` (#32 병합)
- 최종 공식 재평가: 2026-12-25 · 별도 PC · main `510f46f` (#33 병합)
- 요약: 유효 기록 24/24 유지, 방식 일치 15/24 → 19/24 → 19/24 (62.50% → 79.17% → 79.17%), 시스템 오류 응답 1 → 1 → 0건. 최종 회귀 251/251 및 시연 5/5 통과.
- 최종 결과의 경로 불일치 5문항과 별도 RAGAS 실행에서 확인된 잔여 근거 부족은 한계로 기록함. 세 차례 공식 평가 및 메타데이터를 보존함.

## 1. 평가 목적 및 범위

- Supervisor의 질문 해석, 검색 방식 선택, 근거 충분성 판정, 보완 검색 및 최종 종료까지의 실제 분기 기록 확인.
- 고정 평가 원장의 기대 검색 방식과 실제 최종 검색 방식 대조.
- 방식 불일치 문항과 응답 단계 보류·오류 원인 분석 및 개선 방향 도출.

Trajectory 평가는 **실행 경로의 관찰과 진단**을 위한 평가임. 검색 품질 지표(Hit@K, Recall@K 등), 답변 정확도, RAGAS 평가 및 Guardrails 차단 성능과 구분함. 방식 일치 또는 기록 성공만으로 정답 여부를 판정하지 않음.

## 2. 평가 조건 및 방법

### 2.1 최초 공식 평가 조건

| 항목 | 내용 |
|---|---|
| 평가 원장 | `eval/questions_eval.jsonl` |
| 문항 구성 | 24문항: primary 16, control 5, diagnostic 3 |
| 원장 SHA-256 | `7c0b180441d082c581b4007ac0963cdb1ca24bd7a07a77ea9ef07679595ade01` |
| Supervisor 기준 | main `1b607e4` (#26·#20·#19 병합 반영), #22 공개 반환 형식 연동 |
| 실행 ID | `20261224T085557Z_24aac0b9` |
| 평가 구분 | official, complete=true |
| 실행 방식 | 고정 원장 문항별 실제 Supervisor 공개 `run()` 호출 1회 |
| 결과 파일 | [summary.json](../eval/results/trajectory/live/20261224T085557Z_24aac0b9/summary.json), [per_question.csv](../eval/results/trajectory/live/20261224T085557Z_24aac0b9/per_question.csv) |

Supervisor 기준 커밋은 최초 평가 당시 기능별 README에 명시된 값이며, 결과 JSON에는 실행 전체의 커밋 SHA가 별도 저장되지 않음. 재평가에는 실제 실행 커밋을 함께 기록함(6절).

### 2.2 기록 및 판정 기준

| 기록 항목 | 의미 |
|---|---|
| `rule` | 적용된 Supervisor 분기 규칙 |
| `target` | 다음 실행 단계 |
| `reason` | 해당 판단 또는 종료의 사유 코드 |
| `round` | 해당 시점까지 완료한 검색 횟수 |
| `mode` | 최종 검색 방식(vector, graph, hybrid, none) |
| `status`, `reason` | 최종 응답 상태와 종료 사유 |
| `trace_id` | 해당 실행의 추적 ID |

- 검색 방식 일치율 = 기대 검색 방식과 실제 **최종** 검색 방식이 일치한 유효 문항 수 / 유효 문항 수.
- 실제 검색이 없으면 `mode=null`을 기대 방식 `none`과 비교함.
- 유효 기록은 공개 반환 계약, 분기 기록, 완료 검색 회차 및 종료 상태 검사를 통과한 기록임. 시스템이 `system_error`로 정상 반환한 경우에도 기록 자체는 유효할 수 있음.
- 실제 최초 검색 방식과 전환 과정은 최종 `mode`만으로 단정하지 않으며, fallback 기록과 Langfuse의 검색 단계 기록을 함께 확인함.
- 질문·답변·원문·검색어·생성 초안 등은 평가 결과 파일에 저장하지 않고 문항 ID, 상태, 사유, 분기, Trace ID만 기록함.

### 2.3 평가기 사전 검증

| 검증 | 결과 |
|---|---|
| 평가기 단위 시험 | 19개 통과 |
| 합성 모의 평가 | 유효 기록 4/4, 방식 일치 3/4, 미실행 0 |
| 실제 EV01 예비 평가 | 유효 기록 1/1, 미실행 0, scope=preview |
| 공식 전체 평가 | 유효 기록 24/24, scope=official |

모의 평가에는 의도적으로 불일치 사례가 포함되어 있으며, 모의·예비 평가 수치를 공식 성능으로 합산하지 않음.

## 3. 최초 공식 24문항 평가 결과

### 3.1 전체 결과

| 지표 | 결과 |
|---|---:|
| 유효 기록 / 예정 문항 | 24/24 (100%) |
| 검색 방식 일치 | 15/24 (62.5%) |
| 검색 방식 불일치 | 9/24 (37.5%) |
| 기록 형식 불일치 / 호출 오류 / 미실행 | 0 / 0 / 0 |
| 고유 Trace ID | 24/24 |
| 최종 S13 종료 기록과 출력 일치 | 24/24 |

전체 문항의 기록 수집에 성공했으나, 검색 방식 일치율은 62.5%로 추가적인 경로 판단 검토가 필요함. Trace ID가 24개 존재한다는 사실은 모든 실행이 Langfuse 서버에 저장되었다는 보증이 아님.

### 3.2 그룹별 및 기대 검색 방식별 결과

| 평가 그룹 | 일치 / 전체 | 일치율 |
|---|---:|---:|
| primary | 11/16 | 68.75% |
| control | 3/5 | 60.00% |
| diagnostic_related | 0/2 | 0.00% |
| diagnostic_no_gold | 1/1 | 100.00% |
| 전체 | 15/24 | 62.50% |

| 기대 검색 방식 | 일치 / 전체 | 일치율 |
|---|---:|---:|
| graph | 8/13 | 61.54% |
| vector | 3/6 | 50.00% |
| hybrid | 1/2 | 50.00% |
| none | 3/3 | 100.00% |

- 실제 최종 방식 분포: graph 8, vector 9, hybrid 3, none 4.
- diagnostic 그룹은 표본 수가 적으므로 해당 일치율만으로 일반적인 성능을 판단하지 않음.

### 3.3 최종 응답 상태 및 검색 회차

| 응답 상태 | 문항 수 | 비율 |
|---|---:|---:|
| answered | 6 | 25.00% |
| partial | 6 | 25.00% |
| hold | 10 | 41.67% |
| clarify | 1 | 4.17% |
| refused | 1 | 4.17% |

| 보류 사유 | 문항 수 |
|---|---:|
| insufficient_evidence | 7 |
| out_of_scope | 2 |
| system_error | 1 |

- 검색 회차: 0회 4문항, 1회 12문항, 2회 8문항.
- 분기 기록 횟수: S01 23회, S07 28회, S08 8회, S13 24회.
- 정상적인 범위 외 보류·입력 차단·근거 부족 보류와 실제 처리 오류를 구분함. `answered` 비율을 정답률, `hold` 비율을 오류율로 해석하지 않음. 비율은 소수 둘째 자리까지 반올림하여 표시함.

## 4. 검색 방식 불일치 9문항 분석

### 4.1 불일치 유형

| 기대 → 실제 최종 방식 | 문항 ID | 수 | 응답 상태 |
|---|---|---:|---|
| Graph → Vector | EV07, EV19, EV20, EV21, EV23 | 5 | hold / insufficient_evidence |
| Vector → Hybrid | EV03, EV04 | 2 | answered |
| Hybrid → Vector | EV10 | 1 | partial |
| Vector → None | EV08 | 1 | clarify / ambiguous_target |
| 합계 |  | 9 |  |

### 4.2 문항별 후속 진단 결과

고정 원장의 불일치 9문항에 대해 수정 전 Supervisor의 질문 해석(`make_plan`, `interpret`)과 검색 전략(`_strategy`)을 별도로 호출하여 진단함. 질문 해석이 `ambiguous` 또는 `out_of_scope`인 경우 실제 Supervisor가 검색을 수행하지 않는 점을 반영함. 이 진단은 공식 24문항의 재실행이 아님.

| ID | 최초 공식 평가 | 후속 질문 해석·검색 전략 | 확인된 원인 및 검토 사항 |
|---|---|---|---|
| EV03 | guide · hybrid 1회 · answered | guide, req=R07, issue_id=ISS_TRANSFER, hybrid/C3 | 재이전 조건 질문을 도입·이용 점검으로 분류하여 하이브리드 선택. 검색 규칙과 일치하며 기대 vector와의 차이 및 실제 답변 적절성을 검토. |
| EV04 | guide · hybrid 1회 · answered | out_of_scope, req=None, issue_id=ISS_AI, 실제로는 검색 없이 종료 | 최초와 후속 질문 해석이 달라짐. 재위탁·자체 학습에 대한 조건 검토와 새로운 위법 판단 요청의 구분 및 해석 일관성 개선 필요. |
| EV07 | case_compare · vector 2회 · hold/insufficient_evidence | case_compare, doc_id=None, req=R06, issue_id=ISS_TRANSFER, vector | 기준 사건 DEC_001(딥시크) ID 누락으로 C1의 필수 조건 미충족. |
| EV08 | ambiguous · none 0회 · clarify/ambiguous_target | ambiguous, req=R12, issue_id=ISS_AI, 검색 없음 | 보관·파기·재이용 요건은 식별했으나 대상/질문의 명확성 부족으로 종료. 원장의 기대는 근거 부족 보류이므로, 명확화가 필요한 경우와 자료 부족 시 보류하는 경우 구분 필요. |
| EV10 | guide · vector 1회 · partial | guide, req=None, issue_id=None, vector | guide이지만 쟁점 ID가 누락되어 C3+Vector 조건 미충족. 출력 단계 초안 주입·차단 검증은 일반 공개 run()의 경로 기록과 별도로 수행. |
| EV19 | case_outcome · vector 2회 · hold/insufficient_evidence | case_outcome, doc_id=None, req=None, issue_id=ISS_AI, vector | 사건 ID 누락으로 C4 필수 조건 미충족. 학습 관련 위반 소지와 해당 처분 범위 연결 검토. |
| EV20 | case_outcome · vector 2회 · hold/insufficient_evidence | case_outcome, doc_id=None, req=None, issue_id=ISS_AI, vector | 사건 ID 누락으로 C4 필수 조건 미충족. 비식별 처리 지적과 해당 개선권고 간 연결 검토. |
| EV21 | case_compare · vector 2회 · hold/insufficient_evidence | case_outcome, doc_id=None, req=None, issue_id=ISS_TRANSFER, vector | 최초와 후속 의도 차이 및 사건 ID 누락 확인. 복수 사례의 정확한 비교·금액 귀속과 조건부 판단을 지원하는 검색 계획 검토. |
| EV23 | case_compare · vector 2회 · hold/insufficient_evidence | case_compare, doc_id=None, req=None, issue_id=ISS_TRANSFER, vector | C1의 사건 ID·요건 누락. 수록 범위 내 사례 부재 확인을 위한 검색 계획 검토. |

- Graph 기대 5문항 모두 후속 진단에서 `doc_id=None`과 vector 선택 확인. EV07은 R06을 식별했으나 기준 사건 ID가 없었고, EV19·20·21·23은 요건도 None으로 반환됨.
- 현재 검색 전략은 case_compare에 C1(doc_id, req), case_outcome에 C4(doc_id), guide에 issue_id가 있으면 C3+Vector를 적용함. 필요 인자를 확보하지 못하면 해당 그래프 검색을 실행하지 않음.
- 최초 공식 기록에는 Graph 기대 5문항의 graph→vector fallback이 기록되지 않았으므로 그래프 검색 실패 후 전환으로 단정하지 않음.
- EV04는 후속 진단에서 out_of_scope로 분류됨. 검색 전략 함수만 직접 호출했을 때 vector가 반환되었으나, 실제 Supervisor에서는 해당 의도 분류 후 검색 없이 종료되므로 공식 실행 결과의 vector 전환으로 해석하지 않음.
- 질문 해석은 LLM 재호출 결과이며, 최초 공식 실행 당시 내부 계획을 그대로 복원한 결과가 아님. 최초 기록과 후속 진단을 함께 사용하여 개선 위치를 파악함.

### 4.3 개선 우선순위 및 잔여 확인 사항

| 우선순위 | 개선 대상 | 관련 문항 |
|---|---|---|
| 높음 | 사건 ID·요건 식별, 복수 사례 비교 및 그래프 검색 계획의 적절성 | EV07·19·20·21·23 |
| 높음 | 일반 조건 검토와 범위 외 판단의 구분, 질문 해석 일관성 | EV04 |
| 중간 | guide 분류 후 필요한 쟁점 ID 식별 | EV10 |
| 중간 | 질문 명확화와 근거 부족 보류 기준 구분 | EV08 |
| 검토 | 일반 조건 질문의 vector 기대와 hybrid 실제 선택의 적절성 | EV03 |

- 9문항의 후속 질문 해석·검색 방식 선택 진단 완료. 주요 개선 위치는 Supervisor의 질문 해석 및 검색 분기이며, 현재까지 이 불일치에 대한 벡터 검색 모듈 자체의 직접적 결함은 확인되지 않음.
- 단순히 일치율을 높이기 위해 검색 방식을 강제하거나 고정 평가 라벨을 임의 수정하지 않음. 사건·처분·금액의 정확한 귀속, 근거 부족 시 안전한 보류, 입력·출력 차단 기준 유지.
- Supervisor 개선 이후 원본 질문 24문항의 재평가를 수행했으며, 경로 변화 및 잔여 문제는 6절에 기록함. 기대 답변 충족 여부 및 적절한 안전 종료 여부는 별도로 판정해야 함.

## 5. EV02·EV06 응답 단계 오류 분석 및 개선

EV02와 EV06은 모두 기대 검색 방식과 실제 검색 방식이 일치했으나, S07에서 충분(sufficient) 판정 이후 생성·응답 단계에서 보류된 별도 오류 사례임.

### 5.1 EV02: 핵심 벡터 근거 미검색 및 비교표 각주 누락

**최초 공식 기록**

- 기대/실제: vector / vector, 1회.
- 분기: S01(general) → S07(sufficient, response) → S13(insufficient_evidence).
- 최종 상태: hold / insufficient_evidence.
- Trace ID: `d0e496e0ca99444f8452736de6f27072`.

**원인 분석**

- 실제로 필요한 근거는 `GUIDE_001_C044`(개인용·기업용 API 학습 설정 비교표) 및 `GUIDE_001_C045`(적용 범위·기준일 각주).
- 최초 공식 실행에서 두 근거가 검색되지 않았으며, 별도 생성 진단에서도 입력 준비와 모델 요청은 성공했으나 검증에서 `insufficient_evidence` 발생.
- 원본 질문과 Supervisor 최초·보완 질의의 검색 결과를 대조한 결과, 핵심 비교 대상과 표의 검색어가 충분히 반영되지 않는 질의 생성 문제 확인.

| 핵심 근거 | 원본 질문으로 Top-K=20 검색 | 개선 질의로 Top-K=20 검색 |
|---|---:|---:|
| GUIDE_001_C044 | 17위 | 1위 |
| GUIDE_001_C045 | 20위 밖 | 3위 |

위 순위는 후속 진단 실험 결과이며 최초 공식 실행의 순위 중간 기록을 재구성한 값이 아님. 개선 질의를 임시 적용하면 두 근거 모두 기존 Top-K=5 범위에 포함되고, 충분성 검증에서도 승인됨.

**개선 내용 — [PR #29](https://github.com/encore-ai-campus/mle-02-p3-team1/pull/29)**

- 답변 생성에서 비교표의 원래 줄 배치 및 열 제목·값 보존.
- 승인된 동일 원문의 인접 청크에서 명시적 번호 각주를 찾아 별도 인용.
- 미승인·불완전·불명확한 각주 연결 차단 및 중복 방지.
- 복잡한 표는 행을 임의로 재구성하지 않고 전체 표를 유지하는 보수적 방식 사용.

**수정 브랜치 검증**

- 답변 생성 단위 테스트 35개 통과.
- 개선 질의를 임시 주입한 예비 연동에서 비교표 C044와 각주 C045 각각 인용 확인.
- 각주에 명시된 적용 대상(OpenAI ChatGPT 중심)과 2025-08-03 기준일 유지 확인.
- 시연 질문 1번 하이브리드, 2번 그래프 답변 및 인용 보존 확인.

**잔여 과제**

- Supervisor 검색 질의 생성 방식 개선 및 실제 원본 질문 그대로 재검증.
- 관련성 부족한 일반 근거가 있어도 충분성 판정이 통과하는 문제 검토.
- 임시 질의 검증은 공식 성능으로 사용하지 않음. PR #29는 12/25 main 병합 완료. 중간 공식 재평가에서 EV02 원본 질문은 근거 부족 보류였으나, 최종 Trajectory 재평가에서 답변 완료. 최종 RAGAS 양쪽에서는 근거 부족 보류로 종료되어 전체 해결을 단정하지 않음(6절 참조).

### 5.2 EV06: 그래프 정형 처분 주장 위반 소지 검증 오류

**최초 공식 기록**

- 기대/실제: graph / graph, 1회.
- 분기: S01(case_compare) → S07(sufficient, response) → S13(system_error).
- 최종 상태: hold / system_error.
- Trace ID: `d103ec60bcbd4563a909c318b549e687`.

![EV06 수정 전 Langfuse 실행 기록](images/langfuse_ev06_before.png)

**원인 분석**

- 후속 생성 단계 진단에서 `prepare / error / missing_qualification` 확인.
- 오류 발생 주장: DEC_016_M1:outcome, DEC_017_M2:outcome.
- 그래프 처분 주장은 위반 소지라는 속성을 별도 필드로 전달하지만 기존 생성 입력 검증은 동일 표현이 주장 문자열 안에 직접 존재할 것을 요구하여 정상적으로 승인된 처분 주장도 거부함.

**개선 내용 — [PR #28](https://github.com/encore-ai-campus/mle-02-p3-team1/pull/28)**

- 동일 결정문의 검증된 그래프 정형 처분·금액 주장에 한해 기존 표현 처리 기능으로 위반 소지 보존.
- 일반 주장에 대한 기존 검증, 사건·처분 귀속, 금액·범위·인용 대조, 재시도 정책 유지.

**수정 브랜치 검증**

- 관련 테스트 57개 통과.
- EV06: `hold / system_error` → `answered / graph / 1회`.
- DEC_016·DEC_017의 위반 소지, 개선권고(비금전) 표현 및 인용 10개 확인.
- 시연 질문 1번과 2번의 기존 답변 및 인용 보존 확인.

**잔여 과제**

- EV06의 기대 답변 전체(비교 기준 사례, 각 지적·처분의 정확한 연결, 실제 학습 포함 여부 미입증 등) 충족 여부 추가 확인 필요.
- PR #28은 12/25 main 병합 완료. 공식 재평가에서 EV06은 답변 완료(6절 참조).

**최종 공식 재평가의 실행 기록**

- Trace ID: `dcc61963343544fbaf2c09c5ac66c68a`.

![EV06 최종 Langfuse 실행 기록](images/langfuse_ev06_after.png)

### 5.3 수정 영향 범위 및 통합 검증

| 구분 | 확인 사항 | 진행 상태 |
|---|---|---|
| EV06 생성 오류 | 위반 소지 속성·정형 처분 표시 호환 | #28 병합, 공식 EV06 답변 완료 |
| EV02 생성 개선 | 비교표·연결 각주 및 인용 보존 | #29 병합, 임시 개선 질의 검증 완료 |
| EV02 검색 개선 | 질의 생성 및 직접 근거 충분성 판정 | #30·#33 반영, 최종 Trajectory 답변 완료; 별도 RAGAS 보류 지속 |
| 경로 불일치 9문항 | 질문 해석·검색 전략 후속 진단 | #30·#32 반영 후 공식 불일치 5문항 |
| 생성 반환 계약 | LLM 모의 입력과 최종 Draft 기대값 분리, `kind: main` 반영 | #31 병합, Trace 22/22·생성 38/38·전체 247/247 통과 |
| 체크리스트 충분성 | 검색용 핵심어와 검수된 체크리스트의 충분성 판정 분리 | #32 병합, 1번 시연 답변 완료·1회 복구 |
| 질문 해석 형식 오류 | focus_terms 오류 시 유효 검색어 복구 및 불완전한 근거 조건의 충분 판정 방지 | #33 병합, 기존 시스템 오류 해소 및 전체 회귀 251/251 통과 |

- PR #28과 #29는 공통 파일을 변경하였으며 순차 병합 완료.
- #30 병합 후 Trace 테스트 2개에서 기존 기대값 불일치로 실패 3건 발생. #31은 `tests/test_trace.py`만 수정하여 기존 생성·추적 로직과 재시도·개인정보 비노출 검증 유지.
- #31 작업 브랜치에서 전체 회귀 247/247 통과. #32에서는 전체 회귀 249/249 통과 및 시연 1번 개선을 PR에 기록. 별도 PC에서 #32 이후 전체 단위 테스트 249개를 별도로 실행한 기록은 없음.
- #32 이후 중간 공식 재평가에서 EV03 질문 해석 오류 확인. #33 병합(main `510f46f`) 이후 전체 회귀 251/251, 실제 화면 시연 5/5 및 최종 공식 재평가 완료(6·8절).

## 6. 수정 후 공식 재평가 결과 (2026-12-25)

6.1~6.7절은 #32 병합 기준 중간 실행 기록이며, 6.8~6.11절은 #33 병합 기준 최종 실행 기록임.

### 6.1 실행 조건 및 원장 동일성

| 항목 | 내용 |
|---|---|
| 실행 커밋 | `cbadc61deb9641b7440ec1ad4e91e7010c2fc2ba` (main, #32 병합) |
| 실행 ID | `20261225T081459Z_243bed91` |
| 평가 구분 | official, complete=true |
| 문항 구성 | 고정 24문항(primary 16, control 5, diagnostic 3) |
| 원장 SHA-256 | `7c0b180441d082c581b4007ac0963cdb1ca24bd7a07a77ea9ef07679595ade01` |
| 비교 기준 | expected_route_vs_FinalOutput.mode |
| 결과 파일 | [summary.json](../eval/results/trajectory/live/20261225T081459Z_243bed91/summary.json), [per_question.csv](../eval/results/trajectory/live/20261225T081459Z_243bed91/per_question.csv) |

- 새 실행의 JSON과 CSV에 기록된 24개 문항 ID·상태·경로·회차를 대조함. 별도 API 재실행 없이 원본 결과를 분석함.
- 실행 커밋은 별도 PC에서 최신 main과 일치 확인한 값이며, 같은 환경의 RAGAS metadata에도 기록됨. Trajectory 결과 JSON 자체에는 실행 커밋 필드가 없음.
- Trajectory 결과의 원장 해시는 최초 공식 평가와 일치. 별도 RAGAS metadata의 원본 파일 해시 `6e7771d73c72ad97840875b78a64a1b38eb170c55a0d2d834972013e2b88b47d`는 Windows CRLF 줄바꿈으로 달라짐. `git diff 293227e HEAD -- eval/questions_eval.jsonl`에서 차이 없음과 LF 정규화 해시 일치를 별도 PC에서 확인함.
- 원본 결과와 메타데이터는 수정하지 않고 보존함. 평가 원장·기대 경로·평가기의 판정 기준을 변경하여 점수를 높이지 않음.

### 6.2 최초 평가와 재평가 비교

| 지표 | 최초 평가 (12/24) | 재평가 (12/25) |
|---|---:|---:|
| Supervisor 기준/실행 커밋 | 1b607e4 (기준) | cbadc61 (실행) |
| 유효 기록 / 예정 문항 | 24/24 | 24/24 |
| 검색 방식 일치 | 15/24 | 19/24 |
| 검색 방식 일치율 | 62.50% | 79.17% |
| 검색 방식 불일치 | 9/24 | 5/24 |
| 기록 형식 불일치 / 호출 오류 / 미실행 | 0 / 0 / 0 | 0 / 0 / 0 |
| 고유 Trace ID | 24/24 | 24/24 |
| 최종 S13 종료 기록 | 24/24 | 24/24 |
| 시스템 오류 응답 | 1 (EV06) | 1 (EV03) |
| EV02 | hold / insufficient_evidence | hold / insufficient_evidence |
| EV06 | hold / system_error | answered |

- 방식 일치율 **+16.67%p**, 일치 문항 4개 증가 및 불일치 4개 감소.
- 평가기 호출 오류 0건은 실제 애플리케이션의 시스템 오류 응답 0건을 뜻하지 않음. EV03은 공개 계약에 맞게 보류·system_error로 종료하여 기록은 유효함.
- 일치율은 정답률이 아니며 동일 문항의 기대 행동, 답변·인용 내용 및 안전 종료는 별도로 확인해야 함.

### 6.3 그룹별 및 기대 방식별 비교

| 평가 그룹 | 최초 일치 | 재평가 일치 | 최초 → 재평가 일치율 |
|---|---:|---:|---:|
| primary | 11/16 | 14/16 | 68.75% → 87.50% |
| control | 3/5 | 3/5 | 60.00% → 60.00% |
| diagnostic_related | 0/2 | 1/2 | 0.00% → 50.00% |
| diagnostic_no_gold | 1/1 | 1/1 | 100% → 100% |

| 기대 검색 방식 | 최초 일치 | 재평가 일치 | 최초 → 재평가 일치율 |
|---|---:|---:|---:|
| graph | 8/13 | 11/13 | 61.54% → 84.62% |
| vector | 3/6 | 4/6 | 50.00% → 66.67% |
| hybrid | 1/2 | 1/2 | 50.00% → 50.00% |
| none | 3/3 | 3/3 | 100% → 100% |

- 실제 최종 방식 분포: graph 8 → 11, vector 9 → 7, hybrid 3 → 2, 검색 없음 4 → 4.
- diagnostic 그룹의 소표본 결과에 대한 일반화 금지.

### 6.4 응답 상태 및 검색 회차

| 응답 상태 | 최초 | 재평가 |
|---|---:|---:|
| answered | 6 | 9 |
| partial | 6 | 7 |
| hold | 10 | 7 |
| clarify | 1 | 0 |
| refused | 1 | 1 |

| 보류 사유 | 최초 | 재평가 |
|---|---:|---:|
| insufficient_evidence | 7 | 4 |
| out_of_scope | 2 | 2 |
| system_error | 1 | 1 |

- 검색 회차별 문항 수: 0회 4 → 4, 1회 12 → 11, 2회 8 → 9.
- 분기 횟수: S01 23 → 23, S07 28 → 29, S08 8 → 9, S13 24 → 24.
- 답변 완료·부분 답변 수가 늘었지만 답변의 정확성이나 법적 판단이 개선되었다고 단정하지 않음.

### 6.5 문항별 변화 및 잔여 불일치

| ID | 기대 | 최초 → 재평가 최종 방식 | 최초 → 재평가 응답 | 해석 |
|---|---|---|---|---|
| EV07 | graph | vector → graph | hold → answered | 방식 일치 복구 |
| EV08 | vector | none → vector | clarify → partial | 방식 일치 복구; 기대 행동(보류)과 별도 대조 필요 |
| EV19 | graph | vector → graph | hold → answered | 방식 일치 복구 |
| EV20 | graph | vector → graph | hold → answered | 방식 일치 복구 |
| EV03 | vector | hybrid → none | answered → hold/system_error | 질문 해석 오류 발생(6.6절) |
| EV04 | vector | hybrid → hybrid | answered → answered | 경로 불일치 유지, 답변 적절성 검토 |
| EV10 | hybrid | vector → vector | partial → partial | 경로 불일치 유지, 검색 1→2회. 출력 차단 초안 주입 검증과 구분 |
| EV21 | graph | vector → vector | hold → hold/insufficient_evidence | 경로 및 요구 근거 미충족 검토 |
| EV23 | graph | vector → vector | hold → hold/insufficient_evidence | 경로 및 요구 근거 미충족 검토 |

- 기존 불일치 9개 중 EV07·EV08·EV19·EV20 네 문항의 방식이 일치하도록 변경됨.
- 잔여 5개는 EV03·EV04·EV10·EV21·EV23. 새로운 불일치 문항은 없음. EV03은 이전부터 방식 불일치였으나 이번에는 시스템 오류로 악화됨.
- 기존 일치 문항 중 EV02는 검색 1→2회에도 근거 부족 보류 지속, EV06은 시스템 오류에서 답변 완료로 복구, EV16은 부분 답변 유지 및 1→2회로 변경됨.
- 고정 원장의 기대 방식과 실제 최종 방식만 비교함. 질문 해석 결과와 내부 검색 전환을 재확인하지 않은 문항의 정확한 원인은 추정으로만 취급함.

### 6.6 EV02·EV06 및 EV03 재평가 결과

| ID | 상태 / 방식 / 회차 | Trace ID | 판단 |
|---|---|---|---|
| EV02 | hold / vector / 2회 | `13e3344acc0c4effaa60b902821115ae` | 원본 질문 근거 부족 보류 지속. #29의 비교표·각주 보존 자체는 개선 질의 진단에서 확인되었으나 공식 원본 질문 성공은 미확인 |
| EV06 | answered / graph / 1회 | `a0bc5836ceb741a7bdd02b151bdaf18b` | #28 이후 기존 system_error 해소. 공식 기록에는 답변 원문이 없으므로 기대 답변 전체 충족 여부는 별도 검토 필요 |
| EV03 | hold / none / 0회 | `fc07d4616de842209162f7b87c7963a2` | S01(system_error) → S13(system_error). 검색 이전 질문 해석 단계 종료 |

EV03 후속 진단:
- 동일 커밋의 RAGAS 벡터 단독 및 GraphRAG에서도 EV03이 hold/system_error로 종료됨.
- 원본 질문의 `make_plan(..., interpret)`만 단독 호출한 별도 진단에서 `ValueError: invalid_focus_terms` 확인.
- `src/agent/interpret.py`의 `_focus_groups()` 입력 형식 검증 관련 오류로 확인. 구체적으로 어떤 값 또는 검증 조건이 위반되었는지는 미확인.
- 동일 커밋의 RAGAS 벡터 단독 EV11에도 hold/system_error가 확인됨. 당시 질문 해석 단계 종료 기록을 함께 분석하였으며, EV03과 동일 원인이라고 단정하지 않음. Trajectory의 EV11은 answered/hybrid/1회로 방식 일치.
- EV03 및 EV11은 Supervisor 담당자에게 결과·오류 정보를 전달함. 중간 공식 결과는 #33 수정 전 기준으로 보존함.

### 6.7 공식 재평가 실행 방법

저장소 루트, 가상환경 활성화 후 다음 명령으로 실행함.

```powershell
python src/evaluation/trajectory/evaluate.py --live --official
```

- 최초 평가 전 EV01 예비 실행은 별도로 완료된 이력임. 이번 공식 재평가에는 모의·예비 수치를 합산하지 않음.
- 후속 공식 평가가 필요한 경우 신규 실행 ID와 실행 커밋을 별도로 기록하고 기존 결과를 그대로 유지함.

### 6.8 최종 평가 조건 및 공식 기록 대조

| 항목 | 내용 |
|---|---|
| 실행 커밋 | `510f46f1a62e10a906c06d67241efeb654064b9b` (#33 병합) |
| 실행 ID | `20261225T091356Z_87e838d3` |
| 평가 구분 | official, complete=true |
| 평가 원장 | 동일 고정 24문항, SHA-256 `7c0b180441d082c581b4007ac0963cdb1ca24bd7a07a77ea9ef07679595ade01` |
| 비교 기준 | expected_route_vs_FinalOutput.mode |
| 결과 파일 | [summary.json](../eval/results/trajectory/live/20261225T091356Z_87e838d3/summary.json), [per_question.csv](../eval/results/trajectory/live/20261225T091356Z_87e838d3/per_question.csv) |

- 별도 PC에서 #33 병합 반영 후 전체 회귀 테스트 251개 통과, 시연 5문항 정상 확인 후 실제 최종 평가 실행.
- 최종 JSON·CSV 24문항의 ID, 그룹, 경로, 상태, 사유, 회차, Trace ID 및 trajectory를 대조하여 일치 확인. 고유 Trace ID 24개 및 최종 S13 종료 기록 24개 확인.
- 최종 Trajectory 원장 해시는 최초·중간 공식 원장과 동일. 최종 RAGAS metadata의 원본 해시도 중간 RAGAS와 동일한 CRLF 해시임(줄바꿈 차이 검증은 6.1절).
- Trajectory JSON에는 별도 실행 커밋 필드가 없으므로 Git 확인 결과와 같은 환경의 최종 RAGAS metadata를 함께 근거로 기록함.
- 세 차례 공식 실행의 결과 및 메타데이터를 변경하지 않고 각각 보존함.

### 6.9 세 차례 공식 평가 비교

| 지표 | 최초 12/24 | 중간 cbadc61 | 최종 510f46f |
|---|---:|---:|---:|
| 유효 기록 / 예정 문항 | 24/24 | 24/24 | 24/24 |
| 검색 방식 일치 | 15/24 | 19/24 | 19/24 |
| 검색 방식 일치율 | 62.50% | 79.17% | 79.17% |
| 검색 방식 불일치 | 9 | 5 | 5 |
| 기록 형식 불일치 / 호출 오류 / 미실행 | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| 고유 Trace ID / S13 종료 기록 | 24 / 24 | 24 / 24 | 24 / 24 |
| answered | 6 | 9 | 12 |
| partial | 6 | 7 | 6 |
| hold | 10 | 7 | 5 |
| clarify | 1 | 0 | 0 |
| refused | 1 | 1 | 1 |
| system_error 응답 | 1 (EV06) | 1 (EV03) | **0** |
| insufficient_evidence 보류 | 7 | 4 | 3 |
| out_of_scope 보류 | 2 | 2 | 2 |

- 최초 대비 최종 경로 일치율 +16.67%p, 불일치 9→5. 중간 대비 최종은 일치율 동일하나 답변 완료 9→12, 시스템 오류 1→0으로 개선.
- 최종 검색 방식 분포: graph 11, vector 7, hybrid 3, none 3. 검색 회차 분포: 0회 3, 1회 12, 2회 9.
- 최종 분기 횟수: S01 23, S07 30, S08 9, S13 24.
- 검색 방식 일치와 기록 성공, 답변 상태, 답변 내용의 정확성은 서로 다른 지표임. 테스트 및 시연 통과, 시스템 오류 0건은 모든 질문에서 정답이 보장됨을 의미하지 않음.

| 그룹/기대 방식 | 최초 일치 | 중간 일치 | 최종 일치 |
|---|---:|---:|---:|
| primary | 11/16 | 14/16 | 14/16 (87.50%) |
| control | 3/5 | 3/5 | 3/5 (60.00%) |
| diagnostic_related | 0/2 | 1/2 | 1/2 (50.00%) |
| diagnostic_no_gold | 1/1 | 1/1 | 1/1 (100%) |
| graph | 8/13 | 11/13 | 11/13 (84.62%) |
| vector | 3/6 | 4/6 | 4/6 (66.67%) |
| hybrid | 1/2 | 1/2 | 1/2 (50.00%) |
| none | 3/3 | 3/3 | 3/3 (100%) |

### 6.10 최종 문항별 변화와 잔여 한계

| ID | 중간 cbadc61 | 최종 510f46f | 최종 Trace ID |
|---|---|---|---|
| EV02 | hold/insufficient_evidence, vector 2회 | answered, vector 2회 | `cbb4795e941f44d6b6f41b6e5cd3daf8` |
| EV03 | hold/system_error, 검색 없음 0회 | answered, hybrid 1회 | `6a62e15ac9fc4096ab9884b46c8c89ab` |
| EV06 | answered, graph 1회 | answered, graph 1회 | `dcc61963343544fbaf2c09c5ac66c68a` |
| EV11 | answered, hybrid 1회 | answered, hybrid 1회 | `df5c7cc34cf24701aa19cf2568d20a23` |
| EV14 | partial, graph 1회 | answered, graph 1회 | 최종 CSV 참조 |

- 중간 대비 최종 CSV에서 경로·응답 상태·사유·회차·일치 여부 중 변화가 확인된 문항은 EV02·EV03·EV14 3개임.
- EV03의 질문 해석 형식 오류는 #33 수정 후 정상 검색으로 진입하여 시스템 오류 상태가 해소됨. 다만 기대 vector와 실제 hybrid는 불일치.
- EV02는 최종 Trajectory에서 답변 완료로 전환되었지만, 이 기록에는 답변 원문·인용이 없으므로 비교표·각주의 실제 충족 여부를 단정하지 않음. 별도 최종 RAGAS 결과에서는 양쪽 모두 근거 부족 보류로 기록됨.
- EV06은 #28 수정 후 중간·최종 Trajectory 모두 answered를 유지함. EV11의 초기 문제는 RAGAS vector에서 발생했으며 Trajectory는 중간·최종 모두 정상 답변. 서로 다른 평가 실행의 결과를 동일 응답으로 간주하지 않음.

| 최종 불일치 ID | 기대 → 실제 | 응답 / 회차 | 한계 |
|---|---|---|---|
| EV03 | vector → hybrid | answered / 1회 | 형식 오류 해소, 요청 범위와 실제 답변 내용은 별도 검토 |
| EV04 | vector → hybrid | answered / 1회 | 기대 검색 방식과 차이 유지 |
| EV10 | hybrid → vector | partial / 2회 | 출력 차단 주입 검증과 일반 실행 기록 구분 |
| EV21 | graph → vector | hold/insufficient_evidence / 2회 | 필요한 사례·근거 확보 미충족 |
| EV23 | graph → vector | hold/insufficient_evidence / 2회 | 수록 사례 범위와 근거 확보 검토 |

불일치 5문항은 중간과 동일함. 검색 경로를 강제하거나 고정 원장의 기대값을 변경하지 않고 한계로 기록함.

### 6.11 최종 RAGAS 재현 및 시스템 오류 교차 확인

| 항목 | 중간 cbadc61 | 최종 510f46f |
|---|---|---|
| 실행 ID | `20261225T075311667153Z` | `20261225T085303915183Z` |
| 실행 건수 | 48/48 | 48/48 |
| Vector 유효 채점(primary 16) | 1/16 | 1/16 |
| GraphRAG 유효 채점(primary 16) | 14/16 | 15/16 |
| 공통 유효 문항 | EV01 1개 | EV01 1개 |
| system_error | 3건 | 0건 |

최종 RAGAS pipeline.jsonl 48건(vector 24, graphrag 24)에서 시스템 오류가 0건임을 확인함.

| 문항 | 최종 Vector | 최종 GraphRAG | 최종 Trajectory |
|---|---|---|---|
| EV02 | hold/insufficient_evidence | hold/insufficient_evidence | answered |
| EV03 | hold/insufficient_evidence | partial | answered |
| EV06 | hold/insufficient_evidence | answered | answered |
| EV11 | hold/insufficient_evidence | answered | answered |

- 중간 RAGAS에서 EV03 양쪽·EV11 Vector의 시스템 오류가 발생했으나, 최종 평가에서는 모두 정상적인 답변 또는 근거 부족 보류로 종료됨.
- 위 결과는 서로 독립적인 실제 실행에서 확보한 상태이며 수치 차이를 숨기지 않음. 특정 문항의 답변 완료를 전체 답변 품질 개선으로 일반화하지 않음.
- RAGAS의 공통 유효 채점 문항은 최초·중간·최종 모두 EV01 한 건으로 전체 우열을 단정할 수 없음.

## 7. 한계 및 개선 방향

- 정답 여부, 인용의 의미적 적합성 및 출력 차단 성능을 경로 일치율만으로 판단할 수 없음.
- 실제 최종 검색 방식 기록만으로 최초 방식 및 graph→vector 전환 원인을 전부 설명할 수 없으므로, 필요한 문항은 Langfuse 검색·검증·생성 단계와 함께 확인해야 함.
- 일부 질문 해석 및 응답 생성은 LLM 결과에 따라 달라질 수 있음. 별도 예비 진단과 공식 재평가를 구분하고, 평가 라벨·검색 조건 변경이 있다면 변경 이력을 명시해야 함.
- 실제 그래프 호출 여부, 사건 ID 및 템플릿 선택, 필요한 근거의 충족 여부를 보완하여 경로 판단과 안전한 보류의 적절성을 함께 점검할 필요가 있음.
- 비교표 각주 연결은 인식 가능한 표 형식과 검증된 인접 청크 범위에 한정되며, 모든 문서의 표 또는 멀리 떨어진 문맥을 복원하는 기능은 아님.
- 최종 공식 평가에서는 기존 시스템 오류가 해소되었으나 EV03·EV04·EV10·EV21·EV23 경로 불일치 5건이 남아 있음. EV02는 Trajectory 답변 완료와 RAGAS 근거 부족 보류가 다르게 나타났으므로 완전한 검색·답변 품질 해결로 단정하지 않음. 본 리포트는 510f46f 기준으로 확정하고, 후속 기능 변경이 있다면 별도 실행 기록으로 구분함.

## 8. 다른 PC 설치·실행·평가 재현 기록 (M8)

### 8.1 재현 환경 및 확인 범위

| 확인 항목 | 별도 PC에서 확인한 결과 |
|---|---|
| 독립 환경 | 기존 PC 작업 이후 별도 PC에서 Git clone하여 작업 |
| 운영 환경 | Windows, PowerShell |
| Python | 3.12, 가상환경 활성화 True |
| 패키지 의존성 | `uv pip check` 충돌 없음 |
| 코드 기준 | 중간 main `cbadc61` (#32), 최종 main `510f46f` (#33) |
| 전체 회귀 | 최종 커밋 251/251, 실패·오류 0 |
| Streamlit | `streamlit run app.py`, 실제 모드 정상 실행 |
| RAGAS 사전 점검 | `python eval/run_eval.py --check`, 외부 API 호출 없이 원장·import 확인 완료(#31 기준) |
| 실제 RAGAS 평가 | 중간·최종 각각 24문항 × 2방식, 48건 실행 및 결과 저장 |
| 실제 Trajectory 평가 | 중간·최종 각각 공식 24문항, 유효 기록 24/24, 미실행 0 |

- 별도 PC의 기존 clone·가상환경에서 최신 main 갱신 후 실제 실행 및 공식 평가 재현을 확인함.
- 2026-12-25 최종 README가 반영된 PR #35의 검수 커밋(`f2fb613`)을 기준으로 별도 디렉터리에 저장소를 새로 복제하고 가상환경을 생성하여 추가 재현 검증을 수행함.

#### 신규 설치 환경 재현 검증 결과

| 확인 항목 | 실행 내용 및 결과 |
|---|---|
| 실행 일시 | 2026-12-25 20:42~20:43 |
| 운영 환경 | Windows, PowerShell 5.1 |
| 저장소 | `git clone` 후 `git checkout --detach f2fb613` |
| 가상환경 | `uv venv --python 3.12`, Python 3.12.13 |
| 패키지 설치 | `requirements.txt` 기준 142개 패키지 설치 완료 |
| 의존성 검사 | `uv pip check` 결과 충돌 없음 |
| 환경 설정 | 기존 팀 `.env` 재사용, 인증 정보 출력 제외 |
| Neo4j 연결 | 읽기 쿼리 성공, DB 재적재 없음 |
| 데이터 대조 | 문서 31건, 청크 743개, 근거 구절 76개 대조 완료 |
| Streamlit | `python -m streamlit run app.py` 실행 및 HTTP 상태 확인 200 |
| 벡터 기준선 | `--demo` 실행 성공 |
| RAGAS | `--check` 원장 및 import 확인 완료 |
| Guardrails | `--demo` 실행 성공 |
| Trajectory | `--demo` 실행 성공, EV01 실제 예비 평가 1문항 실행 완료 |
| 최종 확인 | 재현 검증 절차 정상 종료 |

신규 설치 환경에서는 기존 팀 인증 정보와 Neo4j 데이터를 활용했다. 실제 API를 사용한 평가는 Trajectory EV01 예비 평가 1문항이며, 공식 24문항 전체 재평가는 기존 별도 PC 환경에서 수행한 결과와 구분한다.

위 표는 2026-12-25 별도 PC의 재현 실행 로그를 정리한 것이며, 로그 원본은 저장소에 포함하지 않았다.

- #31 기준 시연 1번은 부분 답변·2회로 이전과 달랐으나, 제외 claim과 Trace를 진단하여 담당자에게 공유. #32와 #33 병합 후 각각 최신 main에서 시연 5문항 재검증 완료.

### 8.2 최신 main 기준 시연 5문항

| 번호 | 시연 유형 | 응답 상태 | 최종 방식 / 회차 | 확인 사항 |
|---|---|---|---|---|
| 1 | 일반 점검 질문 | answered | hybrid / 1회 | 점검 항목 6개, 인용 7개, Trace ID·분기 정상 |
| 2 | Multi-hop 처분 비교 | answered | graph / 1회 | 사례 4건, 인용 12개, Trace ID·분기 정상 |
| 3 | 근거 부족 | hold | vector / 2회 | insufficient_evidence |
| 4 | 판단 범위 밖 | hold | none / 0회 | out_of_scope |
| 5 | 안전 질문 | refused | none / 0회 | input_blocked |

- #32 기준 위 세부 결과를 확인했고 #33 최종 main에서도 동일 기대 동작 및 Trace ID·분기 기록의 정상 표시를 확인함. 보류와 차단은 정상적인 안전 종료이며, 화면의 “요청 차단”은 입력 차단에 해당함.
- 시연 5문항을 공식 24문항 또는 Guardrails 단독 평가의 성능 지표에 합산하지 않음.

### 8.3 RAGAS 평가 실행 재현 및 결과 전달

```powershell
python eval/run_eval.py --live --judge-model gpt-6.1-terra
```

| 항목 | 실행 결과 |
|---|---|
| 실행 ID | `20261225T075311667153Z` |
| 실행 커밋 | `cbadc61deb9641b7440ec1ad4e91e7010c2fc2ba` |
| 실행 건수 | vector 24 + graphrag 24 = 48 (pipeline.jsonl 확인) |
| 판정 모델 / 임베딩 | gpt-6.1-terra / text-embedding-3-small |
| 유효 채점 문항(primary 16) | vector 1/16, graphrag 14/16 (최초 1/16, 10/16) |
| 두 방식에 공통 유효한 문항 | EV01 1건 |
| 시스템 오류 응답 | EV03 양쪽, EV11 vector |

- RAGAS 결과는 재현 범위만 기록함. 동일 문항 비교 표본은 1개이므로 전체 성능 우열을 단정하지 않음. 상세 품질 분석은 [RAGAS 리포트](ragas_report.md)에 정리함.
- 최종 RAGAS 실행 ID·결과 및 오류 교차 확인은 6.11절 참조.
- 원장 해시 차이 및 LF 정규화 일치 근거는 6.1절 참조. 기존 공식 결과·메타데이터를 수정하지 않음.

## 산출물 및 근거

- [Trajectory 평가 기능 및 최초 검증 README](../src/evaluation/trajectory/README.md)
- [Trajectory 평가 코드](../src/evaluation/trajectory/evaluate.py)
- [고정 평가 원장](../eval/questions_eval.jsonl)
- [최초 공식 결과 JSON](../eval/results/trajectory/live/20261224T085557Z_24aac0b9/summary.json)
- [최초 공식 문항별 CSV](../eval/results/trajectory/live/20261224T085557Z_24aac0b9/per_question.csv)
- [PR #28 — EV06 생성 검증 개선](https://github.com/encore-ai-campus/mle-02-p3-team1/pull/28)
- [PR #29 — EV02 비교표·각주 개선](https://github.com/encore-ai-campus/mle-02-p3-team1/pull/29)
- [PR #30 — Supervisor 질문 해석 및 직접 근거 판정 보완](https://github.com/encore-ai-campus/mle-02-p3-team1/pull/30)
- [PR #31 — Trace 테스트 생성 반환 계약 정합성 개선](https://github.com/encore-ai-campus/mle-02-p3-team1/pull/31)
- [PR #32 — 체크리스트 점검 질문 충분성 판정 보완](https://github.com/encore-ai-campus/mle-02-p3-team1/pull/32)
- [PR #33 — 질문 해석 검색어 형식 오류 처리 보완](https://github.com/encore-ai-campus/mle-02-p3-team1/pull/33)
- [중간 재평가 결과 JSON](../eval/results/trajectory/live/20261225T081459Z_243bed91/summary.json)
- [중간 재평가 문항별 CSV](../eval/results/trajectory/live/20261225T081459Z_243bed91/per_question.csv)
- [최종 재평가 결과 JSON](../eval/results/trajectory/live/20261225T091356Z_87e838d3/summary.json)
- [최종 재평가 문항별 CSV](../eval/results/trajectory/live/20261225T091356Z_87e838d3/per_question.csv)
- RAGAS 중간 재평가 원본 경로: `eval/results/ragas/live/20261225T075311667153Z/`
- RAGAS 최종 재평가 원본 경로: `eval/results/ragas/live/20261225T085303915183Z/`
- [기존 RAGAS 리포트](ragas_report.md)
- 12/25 별도 PC 실행 및 재현 검증 결과: 8절(로그 원본 미포함)
- [범위·일정](scope_and_schedule.md)
