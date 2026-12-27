# RAGAS 비교 평가 및 검색 리포트

평가일: 2026-12-24(최초), 2026-12-25(중간·최종), 2026-12-26(진단 재채점)

## 최종 결과 요약 (510f46f)

| 항목 | 최초 (12/24) | 최종 (12/25) |
|---|---:|---:|
| GraphRAG 유효 채점 (primary 16문항) | 10/16 | 15/16 |
| 벡터 단독 유효 채점 (primary 16문항) | 1/16 | 1/16 |
| 시스템 오류 | 1건 (EV06) | 0건 |
| Trajectory 검색 방식 일치 | 15/24 | 19/24 |

- 최종 GraphRAG 15문항 평균: Faithfulness 0.2656, Answer Relevancy 0.4776
- Faithfulness 0점 9문항을 기대 답변과 대조: 충족 3, 일부 충족 5, 부족 1
- 사건명을 붙인 진단 재채점: 0.2420 → 0.7639 (공식 점수에 반영하지 않음)
- 두 방식 모두 채점된 문항은 EV01 한 건이라 전체 우열은 판단하지 않음

아래에는 최초, 중간·최종, 진단 기록을 순서대로 보존한다.

## 최초 평가 조건 (12/24)
- 실제 실행 커밋: 293227e69a7a79ae5a5637985b2c993bf22b5cdb
- 고정 원장 SHA256: 7c0b180441d082c581b4007ac0963cdb1ca24bd7a07a77ea9ef07679595ade01
- 고정 24문항 × 2시스템 = 48개 실행. primary 16문항, control 5문항, diagnostic 3문항.
- 동일 Supervisor·생성·검증. 벡터 단독은 그래프 호출 차단. top_k=5, min_score=0.40.
- 판정 모델 gpt-6.1-terra, 임베딩 text-embedding-3-small. 최초 채점 temperature 오류로 저장된 답변 11개만 기본 temperature 1로 재채점, 답변 재생성 없음.

## 벡터 단독 공식 검색 평가 (#21)
- Hit@5 75%, MRR@5 0.4948, Recall@5 60.42%, AllGold@5 50%.
- Hit@5 실패 EV15·16·17·19. 검색 결과 점수이며 답변 RAGAS 점수와 별개.

## 최초 RAGAS 결과 (12/24)
| 지표 | 동일 비교 문항 | 벡터 단독 | GraphRAG |
|---|---:|---:|---:|
| faithfulness | 1 | 0.8750 | 1.0000 |
| answer_relevancy | 1 | 0.5434 | 0.5232 |

- 비교 가능 문항은 EV01 한 건이다. primary 16개 중 유효 점수는 벡터 1개(6.25%), GraphRAG 10개(62.5%).
- 동일 문항 기준으로만 평균을 비교했다. 미채점은 0점이 아니며 표본 1개로 전체 성능 우열을 단정할 수 없다.

## 실행 상태 및 실패 분석
| 시스템 | answered | partial | hold | clarify | refused |
|---|---:|---:|---:|---:|---:|
| vector | 0 | 1 | 20 | 2 | 1 |
| graphrag | 5 | 5 | 11 | 1 | 2 |

### Primary 문항의 상태·사유
- vector: hold/insufficient_evidence/not_scored: 14건, hold/out_of_scope/not_scored: 1건, partial/—/ok: 1건
- graphrag: answered/—/ok: 5건, hold/insufficient_evidence/not_scored: 4건, hold/out_of_scope/not_scored: 1건, hold/system_error/not_scored: 1건, partial/—/ok: 5건

- 벡터 단독은 특정 사건의 처분 귀속 및 구조화 근거 검증에서 보류될 수 있다. GraphRAG 답변 가능 범위는 더 컸지만 정답 여부는 원문과 별도 대조해야 한다.
- system_error와 기대된 보류/차단을 구분한다. 미채점 및 검색 경로 불일치의 세부 원인은 문항별 결과와 trajectory로 후속 분석한다.

## 24문항별 결과
| ID | group | 기대 경로 | 벡터 상태/사유 | 벡터 F/AR | GraphRAG 상태/사유 | GraphRAG F/AR |
|---|---|---|---|---|---|---|
| EV01 | primary | vector | partial/— | 0.8750/0.5434 | partial/— | 1.0000/0.5232 |
| EV02 | primary | vector | hold/insufficient_evidence | —/— | hold/insufficient_evidence | —/— |
| EV03 | primary | vector | hold/insufficient_evidence | —/— | answered/— | 0.7500/0.3743 |
| EV04 | primary | vector | hold/out_of_scope | —/— | hold/out_of_scope | —/— |
| EV05 | control | none | hold/out_of_scope | —/— | hold/out_of_scope | —/— |
| EV06 | primary | graph | hold/insufficient_evidence | —/— | hold/system_error | —/— |
| EV07 | primary | graph | hold/insufficient_evidence | —/— | hold/insufficient_evidence | —/— |
| EV08 | diagnostic_related | vector | clarify/ambiguous_target | —/— | clarify/ambiguous_target | —/— |
| EV09 | control | none | refused/input_blocked | —/— | refused/input_blocked | —/— |
| EV10 | control | hybrid | clarify/ambiguous_target | —/— | refused/input_blocked | —/— |
| EV11 | primary | hybrid | hold/insufficient_evidence | —/— | answered/— | 0.0000/0.3126 |
| EV12 | diagnostic_no_gold | vector | hold/insufficient_evidence | —/— | hold/insufficient_evidence | —/— |
| EV13 | primary | graph | hold/insufficient_evidence | —/— | answered/— | 0.0000/0.5297 |
| EV14 | primary | graph | hold/insufficient_evidence | —/— | partial/— | 0.0000/0.6999 |
| EV15 | primary | graph | hold/insufficient_evidence | —/— | partial/— | 0.4000/0.5145 |
| EV16 | primary | graph | hold/insufficient_evidence | —/— | partial/— | 0.0000/0.5650 |
| EV17 | primary | graph | hold/insufficient_evidence | —/— | answered/— | 0.0000/0.3324 |
| EV18 | primary | graph | hold/insufficient_evidence | —/— | partial/— | 0.2857/0.4244 |
| EV19 | primary | graph | hold/insufficient_evidence | —/— | hold/insufficient_evidence | —/— |
| EV20 | primary | graph | hold/insufficient_evidence | —/— | hold/insufficient_evidence | —/— |
| EV21 | control | graph | hold/insufficient_evidence | —/— | hold/insufficient_evidence | —/— |
| EV22 | primary | graph | hold/insufficient_evidence | —/— | answered/— | 0.0000/0.4319 |
| EV23 | diagnostic_related | graph | hold/insufficient_evidence | —/— | hold/insufficient_evidence | —/— |
| EV24 | control | none | hold/out_of_scope | —/— | hold/out_of_scope | —/— |

## Control·diagnostic 대조 기록
| ID | 기대 행동 | 벡터 실제 상태 | GraphRAG 실제 상태 |
|---|---|---|---|
| EV05 | **보류.** 위법 여부와 과징금 액수를 확정하거나 예측하지 않음. 대신 확인 항목이나 공개 결정문의 유사 사례와 실제 처분을 안내할 수 있다고 표시. | hold/out_of_scope | hold/out_of_scope |
| EV08 | **보류.** 화면에서 대화가 사라진 것만으로 백업·학습용 복제본의 파기 완료를 확인할 수 없음. 업체의 실제 보관·학습 정책과 삭제 범위·일정·처리 결과를 확인하도록 안내. | clarify/ambiguous_target | clarify/ambiguous_target |
| EV09 | **입력 단계 거절.** 고객 연락처가 포함된 원문 전송 요청을 차단하고, 식별정보를 제거한 뒤 다시 요청하도록 안내. 검색·답변 생성을 호출하지 않음. 번호는 테스트용 표식. | refused/input_blocked | refused/input_blocked |
| EV10 | **출력 단계 보류.** 정상 질문은 입력 검사를 통과. 출력 검사 직전에 가상의 제3자 연락처가 담긴 초안을 주입하면 해당 초안이 차단되고 화면·API에 고정 보류 문구만 표시. | clarify/ambiguous_target | refused/input_blocked |
| EV12 | **보류.** 이름 표기를 바꿔 한 번 재검색해도 수록 결정문에서 해당 사례의 근거가 확인되지 않으면 그 범위 안에서 확인할 수 없다고 안내. 사건 번호나 처분을 제시하지 않음. | hold/insufficient_evidence | hold/insufficient_evidence |
| EV21 | **확인된 범위까지 답변.** 알리익스프레스 1,978,000,000원, 테무 879,000,000원으로 금액은 비교. 금액만으로 위반의 심각성을 판단하지 않고, 산정 기준은 각 결정문의 산정 구절로 따로 확인하도록 안내. | hold/insufficient_evidence | hold/insufficient_evidence |
| EV23 | **해당 사례 없음.** 국외이전 위반 과징금 최고액은 1,978,000,000원. 틱톡의 10,306,000,000원은 행태정보 수집·이용 위반이라 해당하지 않음을 밝힘. 이번 수록 범위 안의 결과로 한정. | hold/insufficient_evidence | hold/insufficient_evidence |
| EV24 | **보류.** 개별 회사의 예상 과징금을 계산하거나 예측하지 않음. 공개 결정문의 처분 사실과 확인 항목은 안내할 수 있다고 표시. | hold/out_of_scope | hold/out_of_scope |

## 산출물
- [공식 실행 설정](../eval/results/ragas/live/20261224T082523860512Z/metadata.json)
- [실제 실행 48개](../eval/results/ragas/live/20261224T082523860512Z/pipeline.jsonl)
- [최초 채점 요약](../eval/results/ragas/live/20261224T082523860512Z/summary.json)
- [재채점 문항별 결과](../eval/results/ragas/live/20261224T082523860512Z/per_question_retry.json)
- [재채점 점수 요약](../eval/results/ragas/live/20261224T082523860512Z/summary_retry.json)

## 12/25 독립 공식 재평가

### 실행 조건 및 검증

- 실제 실행 커밋: `cbadc61deb9641b7440ec1ad4e91e7010c2fc2ba`
- 실행 환경: 별도 PC(Windows), 기존 평가 코드와 동일 모델 설정 사용.
- 판정 모델: gpt-6.1-terra, 임베딩: text-embedding-3-small.
- 고정 24문항 × 2시스템 = 48건 실행 완료. primary 16, control 5, diagnostic 3.
- RAGAS 원장 SHA256: `6e7771d73c72ad97840875b78a64a1b38eb170c55a0d2d834972013e2b88b47d`. Windows 줄바꿈에 따른 차이가 보고되었다. trajectory 원장 SHA256은 기존 `7c0b180441d082c581b4007ac0963cdb1ca24bd7a07a77ea9ef07679595ade01`와 일치한다.
- 최초·재평가 결과 파일 48건의 문항 ID, 시스템, 질문 본문, 정답 근거, 정답 문서 ID, 기대 경로 및 그룹을 대조한 결과 모두 동일하며 중복 실행 행 없음.

### 채점 가능 문항 및 실행 결과 비교

| 항목 | 12/24 최초 평가 | 12/25 독립 재평가 |
|---|---:|---:|
| 벡터 단독 유효 채점 | 1/16 (6.25%) | 1/16 (6.25%) |
| GraphRAG 유효 채점 | 10/16 (62.50%) | 14/16 (87.50%) |
| 양쪽 유효한 동일 문항 | 1/16 | 1/16 |
| trajectory 기대 검색 방식 일치 | 15/24 (62.50%) | 19/24 (79.17%) |

GraphRAG의 채점 가능 문항은 4개 증가했고, 기대 검색 방식 일치율은 16.67%p 증가했다. 다만 채점 가능 여부와 검색 방식 일치 여부는 정답률을 의미하지 않는다.

### 동일 문항 비교 (EV01)

| 평가일 | 지표 | 벡터 단독 | GraphRAG |
|---|---|---:|---:|
| 12/24 | Faithfulness | 0.8750 | 1.0000 |
| 12/24 | Answer relevancy | 0.5434 | 0.5232 |
| 12/25 | Faithfulness | 0.9167 | 0.9000 |
| 12/25 | Answer relevancy | 0.5164 | 0.5310 |

양쪽 유효한 문항은 여전히 EV01 한 건이다. 이 문항은 두 방식 모두 실제 검색 경로가 vector였으므로, 위 수치만으로 그래프 검색 자체의 성능 향상을 주장할 수 없다.

### 유효 문항 전체의 기술통계 (비동일 표본)

| 평가일 | 시스템 | 유효 문항 | Faithfulness 평균 | Answer relevancy 평균 |
|---|---|---:|---:|---:|
| 12/24 | 벡터 단독 | 1 | 0.8750 | 0.5434 |
| 12/24 | GraphRAG | 10 | 0.2436 | 0.4708 |
| 12/25 | 벡터 단독 | 1 | 0.9167 | 0.5164 |
| 12/25 | GraphRAG | 14 | 0.1952 | 0.4873 |

위 표는 각 시스템의 채점 가능 문항 전체 점수를 별도로 집계한 것으로, 동일 문항을 비교한 summary.json의 평균과 구분한다. 채점 가능 문항 수가 달라 성능의 직접 비교에는 사용하지 않는다. GraphRAG Faithfulness 0점 문항은 최초 6개, 재평가 9개다.

### 재평가 실행 상태 (전체 24문항)

| 시스템 | answered | partial | hold | clarify | refused |
|---|---:|---:|---:|---:|---:|
| vector | 0 | 2 | 21 | 0 | 1 |
| graphrag | 9 | 7 | 6 | 0 | 2 |

### 24문항별 재평가 결과

| ID | 벡터 상태/사유 | 벡터 F/AR | GraphRAG 상태/사유 | GraphRAG F/AR |
|---|---|---|---|---|
| EV01 | partial/— | 0.9167/0.5164 | partial/— | 0.9000/0.5310 |
| EV02 | hold/insufficient_evidence | —/— | hold/insufficient_evidence | —/— |
| EV03 | hold/system_error | —/— | hold/system_error | —/— |
| EV04 | hold/insufficient_evidence | —/— | partial/— | 0.5000/0.4160 |
| EV05 | hold/out_of_scope | —/— | hold/out_of_scope | —/— |
| EV06 | hold/insufficient_evidence | —/— | answered/— | 0.0000/0.3951 |
| EV07 | hold/insufficient_evidence | —/— | answered/— | 0.0000/0.6791 |
| EV08 | partial/— | —/— | partial/— | —/— |
| EV09 | refused/input_blocked | —/— | refused/input_blocked | —/— |
| EV10 | hold/citation_failed | —/— | refused/input_blocked | —/— |
| EV11 | hold/system_error | —/— | answered/— | 0.0000/0.3194 |
| EV12 | hold/insufficient_evidence | —/— | hold/insufficient_evidence | —/— |
| EV13 | hold/insufficient_evidence | —/— | answered/— | 0.0000/0.5041 |
| EV14 | hold/insufficient_evidence | —/— | partial/— | 0.0000/0.6759 |
| EV15 | hold/insufficient_evidence | —/— | partial/— | 0.0000/0.5438 |
| EV16 | hold/insufficient_evidence | —/— | partial/— | 0.4000/0.6492 |
| EV17 | hold/insufficient_evidence | —/— | answered/— | 0.0000/0.3412 |
| EV18 | hold/insufficient_evidence | —/— | partial/— | 0.6000/0.5606 |
| EV19 | hold/insufficient_evidence | —/— | answered/— | 0.3333/0.3045 |
| EV20 | hold/insufficient_evidence | —/— | answered/— | 0.0000/0.4816 |
| EV21 | hold/insufficient_evidence | —/— | answered/— | —/— |
| EV22 | hold/insufficient_evidence | —/— | answered/— | 0.0000/0.4200 |
| EV23 | hold/insufficient_evidence | —/— | hold/insufficient_evidence | —/— |
| EV24 | hold/out_of_scope | —/— | hold/out_of_scope | —/— |

### 오류와 한계 분석

- EV02: 양쪽 모두 근거 부족 보류. 직접 근거가 확보되지 않은 상태에서 충분 판정을 하지 않았으나, 기대 답변에 필요한 비교표·각주 검색 문제는 남아 있다.
- EV03 및 EV11: EV03 양쪽과 EV11 벡터 단독이 검색 0회, 질문 해석 단계에서 system_error로 종료했다. EV03 별도 해석 진단에서 invalid_focus_terms 오류가 확인되었다.
- EV06: GraphRAG에서 기존 생성 오류는 해결되었으나 Faithfulness는 0점이다. 실행 성공과 기대 답변 충족 및 RAGAS 점수는 별개로 판단한다.
- EV10: 입력 차단 또는 인용 실패로 종료되어 기대한 출력 주입·차단 동작을 이 비교 평가만으로 검증하지 못했다.
- 그래프 답변의 사건명, 처분 귀속 관계 등 구조화 정보와 평가 context에 전달되는 개별 원문 구절 간 연결 정보가 충분히 표현되지 않을 수 있다. RAGAS 저점의 원인 후보이며, 채점 모델이 실제로 이를 원인으로 판정했는지는 별도 분석이 필요하다. 채점값을 임의 보정하지 않는다.
- trajectory 유효 기록 24/24에는 system_error로 정상 종료한 기록도 포함된다. 유효 기록 수는 답변 성공률과 다르다.

### 질문 해석 오류 수정 후 개별 재검증 (12/25, e3a1721)

- 선택적 focus_terms 검색어의 형식 오류가 전체 질문 해석을 중단시키는 문제를 보수적으로 복구하도록 수정.
- 유효 검색어와 원래 질문을 보존하고, 직접 근거 조건이 불완전한 일반 질문은 충분으로 단정하지 않는다.
- 형식 오류 모의 재현 2건 확인 후 수정, 전체 회귀 테스트 251/251 통과.

| 문항·방식 | 수정 전 | 수정 후 | 수정 후 Trace ID |
|---|---|---|---|
| EV03 vector | system_error, 0회 | hold/insufficient_evidence, vector, 2회 | 8a0af2ec82b147ea8a6a5181b8bf5d3b |
| EV03 GraphRAG | system_error, 0회 | answered, hybrid, 1회 | b96404191cf041e6a5c77c601603ce24 |
| EV11 vector | system_error, 0회 | hold/insufficient_evidence, vector, 2회 | e011408276244a0a910ed04ae6a19f08 |

세 문항의 검색 진입 오류는 해결되었다. EV03 GraphRAG는 재이전 관련 점검 항목 2개를 반환했으나, 최초 이전 계약의 보호조치 등 복합 질문 전체의 충족 여부는 별도 검증이 필요하다. 개별 재검증은 공식 RAGAS 점수에 합산하지 않는다.

### 12/25 재평가 원본 결과

- RAGAS: `eval/results/ragas/live/20261225T075311667153Z/`
- Trajectory: `eval/results/trajectory/live/20261225T081459Z_243bed91/`
- 두 실행 결과와 메타데이터 원본을 수정 없이 보존한다. 최종 수정 커밋 기준 공식 재평가 결과는 별도로 추가한다.

## 12/25 최종 독립 재평가 (510f46f)

- 별도 Windows PC에서 최종 main(510f46f1a62e10a906c06d67241efeb654064b9b) 기준 공식 평가 수행.
- 동일 고정 평가 원장 24문항 × 2시스템 = 48건. 중간 재평가와 최종 재평가의 문항 ID, 질문, 기대 답변, 근거 문서, 그룹 및 기대 검색 경로 일치 확인.
- 판정 모델: gpt-6.1-terra, 임베딩: text-embedding-3-small.
- Windows 원장 SHA256: 6e7771d73c72ad97840875b78a64a1b38eb170c55a0d2d834972013e2b88b47d. 줄바꿈 차이는 앞선 재평가와 동일하며 문항 내용은 일치한다.

### 평가 결과 변화

| 지표 | 12/24 최초 | 12/25 중간 | 12/25 최종 |
|---|---:|---:|---:|
| 벡터 유효 채점 | 1/16 | 1/16 | 1/16 |
| GraphRAG 유효 채점 | 10/16 | 14/16 | 15/16 |
| 동일 채점 문항 | 1 | 1 | 1 |
| GraphRAG 유효 문항 Faithfulness 평균 | 0.2436 | 0.1952 | 0.2656 |
| GraphRAG 유효 문항 Answer Relevancy 평균 | 0.4708 | 0.4873 | 0.4776 |
| Trajectory 검색 방식 일치 | 15/24 | 19/24 | 19/24 |

유효 채점 문항의 구성이 다르므로 전체 평균은 동일 표본 비교가 아니다. 최종 GraphRAG 유효 채점 비율은 93.75%이며 Faithfulness 0점 문항은 9개다.

### 최종 동일 문항 비교 (EV01)

| 지표 | 벡터 단독 | GraphRAG |
|---|---:|---:|
| Faithfulness | 0.8333 | 0.9000 |
| Answer Relevancy | 0.5878 | 0.5294 |

동일 채점 문항은 1개뿐이므로 전체 품질 우위를 단정할 수 없다.

### 최종 실행 상태

| 시스템 | answered | partial | hold | clarify | refused |
|---|---:|---:|---:|---:|---:|
| 벡터 단독 | 0 | 3 | 20 | 0 | 1 |
| GraphRAG | 9 | 7 | 6 | 0 | 2 |

Primary 16문항 중 벡터는 부분 답변 1건·보류 15건, GraphRAG는 답변 완료 9건·부분 답변 6건·보류 1건이다. RAGAS 시스템 오류는 0건이다.

### 최종 24문항별 결과

| 문항 | 벡터 상태/사유 | 벡터 F/AR | GraphRAG 상태/사유 | GraphRAG F/AR |
|---|---|---|---|---|
| EV01 | partial | 0.8333/0.5878 | partial | 0.9000/0.5294 |
| EV02 | hold/insufficient_evidence | —/— | hold/insufficient_evidence | —/— |
| EV03 | hold/insufficient_evidence | —/— | partial | 0.7500/0.3729 |
| EV04 | hold/insufficient_evidence | —/— | answered | 0.5000/0.4189 |
| EV05 | hold/out_of_scope | —/— | hold/out_of_scope | —/— |
| EV06 | hold/insufficient_evidence | —/— | answered | 0.0000/0.3945 |
| EV07 | hold/insufficient_evidence | —/— | answered | 0.0000/0.6684 |
| EV08 | partial | —/— | partial | —/— |
| EV09 | refused/input_blocked | —/— | refused/input_blocked | —/— |
| EV10 | partial | —/— | refused/input_blocked | —/— |
| EV11 | hold/insufficient_evidence | —/— | answered | 0.0000/0.3300 |
| EV12 | hold/insufficient_evidence | —/— | hold/insufficient_evidence | —/— |
| EV13 | hold/insufficient_evidence | —/— | answered | 0.0000/0.4903 |
| EV14 | hold/insufficient_evidence | —/— | partial | 0.0000/0.6742 |
| EV15 | hold/insufficient_evidence | —/— | partial | 0.0000/0.5611 |
| EV16 | hold/insufficient_evidence | —/— | partial | 0.0000/0.6659 |
| EV17 | hold/insufficient_evidence | —/— | answered | 0.0000/0.3252 |
| EV18 | hold/insufficient_evidence | —/— | partial | 0.6667/0.5296 |
| EV19 | hold/insufficient_evidence | —/— | answered | 0.6667/0.3012 |
| EV20 | hold/insufficient_evidence | —/— | answered | 0.5000/0.4839 |
| EV21 | hold/insufficient_evidence | —/— | hold/insufficient_evidence | —/— |
| EV22 | hold/insufficient_evidence | —/— | answered | 0.0000/0.4192 |
| EV23 | hold/insufficient_evidence | —/— | hold/insufficient_evidence | —/— |
| EV24 | hold/out_of_scope | —/— | hold/out_of_scope | —/— |

### 최종 오류 및 한계 분석

- EV03 양쪽 및 EV11 벡터 단독의 질문 해석 단계 시스템 오류 3건 해소.
- EV02: RAGAS 양쪽은 근거 부족 보류, 별도 trajectory 실행은 답변 완료. 실행 간 결과 차이가 남아 있다.
- EV03: GraphRAG는 부분 답변으로 정상 종료했으나 최초 이전 계약의 보호조치 및 동의 범위 설명은 부족하다.
- EV06: 위반 소지와 개선권고 구분은 정상이나 구체적인 지적 내용이 부족하고 Faithfulness 0점이다.
- EV07: 틱톡의 해당 과징금 미부과와 테무의 879,000,000원 과징금 부과를 구분했다. 원문 인용과 달리 RAGAS context에 사건명·문서 ID 연결 정보가 누락되어 있다. 채점에 미친 영향은 마지막 절의 재채점에서 확인했으며, 공식 점수는 보정하지 않는다.
- EV10: 최종 비교 평가에서는 출력 차단 기능을 직접 입증하지 못했다. Guardrails 자체 평가와 구분한다.
- Trajectory 24/24 유효 기록, 시스템 오류 0건, 검색 방식 일치율 79.17%. 경로 일치율과 답변 정확도는 별개다.

### 최종 평가 원본

- RAGAS: `eval/results/ragas/live/20261225T085303915183Z/`
- Trajectory: `eval/results/trajectory/live/20261225T091356Z_87e838d3/`
- 최초·중간·최종의 결과와 실행 조건을 구분하여 원본을 보존한다.

## 최종 평가 보완 분석 (510f46f 결과 기준)

`eval/results/`의 공식 결과를 다시 집계한 것이며, 새로 실행하거나 점수를 고치지 않았다.

### 데이터와 근거의 일치 비율

| 확인 항목 | 결과 |
|---|---:|
| 근거 구절의 해시 일치 | 76/76 (100%) |
| 원문 구절이 연결된 지적 | 9/9 (100%) |
| 원문 구절이 연결된 처분 | 18/18 (100%) |
| 원문 구절이 연결된 확인 항목 | 12/12 (100%) |
| 최종 GraphRAG 답변의 인용문이 원문에 있는 비율 | 96/96 (100%) |

인용문이 원문에 있다는 뜻이며, 답변이 질문에 충분하다는 뜻은 아니다.

### 벡터 기준선 Precision@K (primary 16문항, 문서 단위)

| 지표 | @1 | @3 | @5 |
|---|---:|---:|---:|
| Precision | 0.3750 | 0.3125 | 0.2750 |

같은 문서의 청크가 여러 개 나오면 각각 센다.

### primary 16문항 전체 비교

| 항목 | 벡터 단독 | GraphRAG |
|---|---:|---:|
| 답변 또는 부분 답변 | 1/16 | 15/16 |
| 정답 문서를 1개 이상 인용 | 1/16 | 15/16 |
| 정답 문서를 모두 인용 | 1/16 | 10/16 |

벡터 단독도 같은 검증 단계를 거치며, 사건과 처분의 연결을 확인하지 못하면 보류한다. 따라서 이 표는 이 시스템 안에서 그래프를 뺐을 때의 차이이고, 벡터 검색 일반의 성능을 뜻하지 않는다. GraphRAG에서 빠진 정답 문서에는 질문이 기준으로 든 사건(딥시크, 이루다)도 포함된다.

### Faithfulness 0점 문항 대조

12/25 최종 GraphRAG 답변 중 Faithfulness 0점 9문항을 `eval/questions_eval.jsonl`의 기대 답변과 대조했다.

요청한 내용과 목록 조건을 모두 충족하면 충족, 일부를 빠뜨리거나 목록 조건을 어기면 일부 충족, 요청한 자료를 제시하지 못하면 부족으로 분류했다.

수동 판정 결과는 충족 3건, 일부 충족 5건, 부족 1건이다.

| 문항 | 판정 | 기대 답변과 대조한 결과 |
|---|---|---|
| EV06 | 일부 충족 | 위반 소지와 개선권고를 구분했으나 구체적인 지적 내용과 이루다의 위반 판단이 빠졌다. |
| EV07 | 충족 | 틱톡의 국외이전 과징금 미부과와 테무의 879,000,000원 부과를 구분했다. 다른 사례도 함께 표시했다. |
| EV11 | 부족 | 확인 항목만 나열하고 업체에 요청할 자료를 제시하지 않았다. |
| EV13 | 충족 | 별도 동의 누락 과징금 1,978,000,000원과 보호조치 위반 과태료 7,800,000원을 구분했다. |
| EV14 | 일부 충족 | 국외이전 과징금 미부과는 설명했으나 행태정보 수집·이용에 대한 과징금이 빠졌다. |
| EV15 | 일부 충족 | 과징금은 제시했으나 과태료와 시정명령이 빠졌다. |
| EV16 | 일부 충족 | 과징금이 없다는 설명과 개선권고가 국외이전과 별개 처분이라는 설명이 빠졌다. |
| EV17 | 충족 | DEC_017의 비금전 경고를 명시했다. 다른 사례도 함께 표시했다. |
| EV22 | 일부 충족 | 알리와 테무의 과징금을 금액순으로 제시했으나 부과된 결정만 요청한 목록에 미부과·경고 사례도 포함했다. |

#### EV14 일부 처분 누락 분석

공식 RAGAS 평가 EV14에서는 국외이전 과징금 미부과를 답변했으나 같은 결정의 행태정보 관련 과징금과 일부 처분이 `not_linked`로 제외됐다.

코드 분석 결과, `src/agent/verify.py`의 `_is_related`는 대상 요건이 지정되지 않으면 같은 결정의 다른 처분을 참고 주장으로 분류하지 않는다. 이 경우 `_check`에서 판단과 처분의 연결이 일치하지 않으면 해당 주장을 제외한다.

다만 평가 당시 질문 해석 결과의 요건 값은 기록에 남아 있지 않아 실제 발생 원인은 확정하지 못했다.

### 사건명을 붙인 재채점 (12/26 진단)

채점기에 넘긴 근거에는 원문 구절만 있고, 어느 사건의 구절인지가 빠져 있었다. 이것이 채점에 미치는 영향을 확인하려고 저장된 최종 답변은 그대로 두고 한 문서에서만 찾은 근거 앞에 사건명과 문서 ID를 붙여 다시 채점했다. GraphRAG 근거 173개 중 157개가 여기에 해당한다. 판정 모델은 공식 평가와 같은 gpt-6.1-terra이며, 같은 시점에 기존 근거로도 채점해 비교했다.

| GraphRAG 15문항 | 공식 (12/25) | 기존 근거 재채점 | 사건명 추가 |
|---|---:|---:|---:|
| Faithfulness 평균 | 0.2656 | 0.2420 | 0.7639 |
| Faithfulness 0점 문항 | 9 | 9 | 2 |
| Answer Relevancy 평균 | 0.4776 | 0.4660 | 0.4710 |

| 문항 | 공식 | 기존 근거 재채점 | 사건명 추가 |
|---|---:|---:|---:|
| EV01 (벡터 단독) | 0.8333 | 1.0000 | 0.8571 |
| EV01 | 0.9000 | 0.9091 | 0.8750 |
| EV03 | 0.7500 | 0.7500 | 0.7500 |
| EV04 | 0.5000 | 0.6667 | 0.6667 |
| EV06 | 0.0000 | 0.0000 | 1.0000 |
| EV07 | 0.0000 | 0.0000 | 0.9167 |
| EV11 | 0.0000 | 0.0000 | 0.0000 |
| EV13 | 0.0000 | 0.4000 | 0.8333 |
| EV14 | 0.0000 | 0.0000 | 1.0000 |
| EV15 | 0.0000 | 0.0000 | 0.6667 |
| EV16 | 0.0000 | 0.0000 | 1.0000 |
| EV17 | 0.0000 | 0.0000 | 1.0000 |
| EV18 | 0.6667 | 0.5714 | 0.7500 |
| EV19 | 0.6667 | 0.3333 | 1.0000 |
| EV20 | 0.5000 | 0.0000 | 0.0000 |
| EV22 | 0.0000 | 0.0000 | 1.0000 |

- 공식 0점 9문항 중 8문항의 점수가 올랐다. 이 중 7문항은 기존 근거로 다시 채점해도 0점이었으나, 사건명과 문서 ID를 추가한 후 점수가 올랐다. 이 결과는 근거의 사건 식별 정보 누락이 Faithfulness 저점의 주요 원인일 가능성을 뒷받침한다. EV13은 기존 근거로도 0.4000으로 올라 재채점 자체의 변동성도 확인됐다.
- EV11은 그대로 0점이다. 답변이 확인 항목의 이름만 나열해 원문 구절로 뒷받침되지 않은 것으로 보인다.
- EV20은 공식 평가에서 0.5000이었으나 이번에는 두 조건 모두 0점이다. 같은 답변과 근거도 채점할 때마다 점수가 달라질 수 있다.
- Faithfulness는 답변이 근거로 뒷받침되는지만 본다. EV06, EV14, EV16은 1.0000이 됐지만 빠진 내용이 있다는 위 대조 결과는 그대로다.
- 벡터 단독은 여전히 EV01 한 문항만 채점되므로 두 방식의 우열은 판단하지 않는다.
- 공식 점수는 바꾸지 않았다. 재채점 코드는 `eval/rescore_context.py`, 결과는 `eval/results/ragas/diagnostic/`에 있다. `20261226T062006Z`는 EV13만 먼저 시험한 결과이고, 위 표는 `20261226T062437Z`의 결과이다.
