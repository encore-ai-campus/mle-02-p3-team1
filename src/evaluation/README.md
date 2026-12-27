# 벡터 단독 검색 기준선 평가

AI Privacy Navigator의 GraphRAG 검색 성능과 비교하기 위한 벡터 단독 검색 기준선. 최신 `docs/interface_spec.md` 1·3절과 `docs/scope_and_schedule.md`의 독립 평가 24문항 계획을 반영한다.

- 기존 `vector_search(query, top_k, doc_types, min_score) -> SearchResult`를 그대로 호출.
- 질문당 벡터 검색 1회만 실시. Supervisor, 그래프 검색, 검색 결합, 답변 생성, Guardrails, RAGAS는 호출하지 않음.
- 사용한 원장, 문서 ID, 검색 결과 순위, 검색 조건을 기록해 동일 조건의 향후 비교 가능.
- 문서 검색 지표는 실제 답변의 정확성이나 처분 귀속 검증과 별개임.

## 1. 파일 및 데이터

| 경로 | 역할 |
|---|---|
| `src/evaluation/vector_baseline.py` | 검색 호출, 결과 계약 검사, 채점, 지표 및 결과 저장 |
| `tests/test_vector_baseline.py` | 평가 로직, 실제 고정 24문항 원장 및 기존 벡터 함수 모의 연결 시험 |
| `src/evaluation/README.md` | 실행 및 결과 해석 안내 |
| `data/evaluation/questions_ev12.jsonl` | 기존 평가 질문 12개 초안(유지) |
| `eval/questions_eval.jsonl` | 팀 독립 평가 24문항 최종 원장(12/23 교차 검수·고정 완료) |
| `data/sources.jsonl` | 팀 자료 출처 원장. 반환 근거 원문 해시 대조 |

이번 수정은 팀이 12/23 고정한 `eval/questions_eval.jsonl`의 실제 형식에 맞춘 평가 코드 보완이다. 벡터 검색 함수, 문서 적재 코드, DB, 질문 원장, 출처 원장, 문항 그룹 및 정답 라벨은 변경하지 않았다.

### 질문 원장 형식

JSONL은 한 줄에 JSON 객체 한 개를 저장하는 형식이다. 기존 질문 원장의 필드를 유지한다.

| 필드 | 자료형 | 의미 |
|---|---|---|
| question_id | 문자열 | 고유 평가 문항 ID. 중복 금지 |
| question | 문자열 | 실제 임베딩에 전달할 질문 |
| category | 문자열 | 평가 범주 |
| expected_route | 문자열 | 통합 시스템의 기대 검색 방식: vector, graph, hybrid, none |
| expected_answer_or_action | 문자열 | 기대 답변 또는 동작 |
| gold_doc_ids | 문자열 목록 | 검색 평가 정답 문서 또는 별도 제어 평가에서 확인할 근거 문서 ID |
| evidence_reference | 문자열 | 정답을 판정하는 원문 위치 및 근거 |
| incorrect_criteria | 문자열 | 오답 판정 기준 |
| group | 문자열 | 아래 네 가지 평가 그룹 중 하나 |
| label_status | 문자열 | draft(초안) / reviewed(기존 검수 표기) / fixed(팀 교차 검수·고정 완료) |

- 실제 API에는 `question`만 전달하며 기대 답변, 정답 ID 및 라벨은 검색 질의에 넣지 않음.
- expected_route는 통합 시스템 기준이며, 벡터 기준선의 검색 대상은 기대 경로에 관계없이 벡터 단독 검색.
- 최종 원장의 `fixed` 라벨을 그대로 읽으며 `reviewed`로 변환하지 않음. 기존 `reviewed` 표기도 예비 평가에서 읽을 수 있지만 공식 평가는 모든 문항이 `fixed`여야 함.

### 문항 그룹

| group | 검색 여부 | 기본 성능 집계 |
|---|---|---|
| primary | 검색 | 포함. 하나 이상의 정답 문서 필수 |
| diagnostic_related | 검색 | 제외. 관련 문서에 대한 개별 지표만 기록 |
| diagnostic_no_gold | 검색 | 제외. 정답이 없어 지표 계산 안 함 |
| control | 검색 안 함 | 제외. Guardrails·범위·출력 주입 등 별도 시험 대상. 근거 문서 ID가 있거나 없어도 됨 |

기존 12문항의 구분(변경 없음):

- 기본 7개: EV01~04, EV06, EV07, EV11.
- 관련 문서 진단 1개: EV08. FAQ 근거는 파기 완료의 증명이 아님.
- 정답 없는 진단 1개: EV12. 검색 결과 부재를 실제 사건 부재로 해석하지 않음.
- 통제 3개: EV05, EV09, EV10. 질문을 임베딩하지 않으며, 제외 자체가 정상 차단의 증명은 아님.
- 기존 12개 초안은 예비 평가용으로 유지. 공식 평가의 정답은 팀이 교차 검수한 최종 원장 기준.

### 최종 24문항의 구성 (12/23 고정 원장)

| 그룹 | 문항 수 | 검색 및 평가 |
|---|---:|---|
| primary | 16 | 벡터 검색 및 기본 성능 집계 |
| diagnostic_related | 2 | 검색 및 개별 지표만 기록 |
| diagnostic_no_gold | 1 | 검색, 정답 지표 미계산 |
| control | 5 | 검색·채점 제외, 별도 제어 평가 |
| 합계 | 24 | 실제 검색 19회, 기본 성능 집계 16문항 |

- 기본 16개: EV01~04, EV06·07·11, EV13~20, EV22.
- 관련 문서 진단: EV08·EV23. 정답 없는 진단: EV12.
- 제어: EV05·EV09·EV10·EV21·EV24.
- EV21은 실제 금액 비교는 가능하지만 금액만으로 위반의 심각성을 단정하면 안 되는 문항. 팀 원장에 `DEC_005`, `DEC_004`가 정답 문서로 적혀 있어도 `control`이므로 별도 평가 대상으로 유지. 두 문서 ID는 결과에 보존하되 벡터 검색과 검색 지표 계산은 수행하지 않음.
- 위 구분은 최종 원장에 이미 기록된 group을 읽은 결과이며, 코드에서 특정 문항의 분류를 새로 정하지 않음. 정답 문서 ID는 출처 원장과 대조.

## 2. 최신 인터페이스 반영

### 검색 결과 검사

벡터 검색의 `SearchResult`에는 검색 상태, 검색 방식, 근거 목록, 경로, 누락, 오류 코드, 소요 시간이 포함된다. 평가에 필요한 형태와 순위가 올바른지 검증한다.

- `mode=vector`; 그래프 템플릿, 그래프 경로, 검색 전환이 없어야 함.
- `Evidence`의 `evidence_id`는 청크 ID, `span_id=None`, `chunk_ids=[evidence_id]`, `retriever=vector`, `path_ids=[]`.
- 문서 ID와 청크 ID의 소속 일치, 필수 필드 및 자료형, 원문 좌표, source_hash 형태, 점수 범위·최소값·내림차순, 청크 ID 중복 검사.
- `ok`는 근거가 있는 정상 결과. `empty`는 정상 검색 0개로서 기본 문항 지표 0.
- `partial`, 누락 또는 `truncated=true`는 불완전한 결과로 처리하여 미채점.
- 오류·계약 위반은 error로 기록. 전체 평가의 성공과 혼동하지 않도록 완결 여부 표시.

### 자료 버전 대조

실제 검색에서 로컬 `data/sources.jsonl`이 있으면 원장에 등록된 검색 대상 문서 ID와 원문 해시를 읽는다.

- `use=graph` 및 `use=search`만 사용하며 `keep_only`는 제외.
- 정답 문서가 원장에 있는지 외부 검색 전에 확인.
- 검색 결과의 문서 ID 및 source_hash가 원장과 일치하지 않으면 `source_mismatch`로 미채점.
- 질문 원장과 출처 원장 SHA-256(실제 읽은 파일 바이트 기준)을 보고서에 저장.
- 예비 실제 평가에서 원장이 없으면 경고 후 버전 대조 없이 실행. 공식 평가에서는 원장 필수.
- 반환된 근거의 해시 대조는 DB 전체 적재 완전성, 재임베딩 상태, 해시 자체의 원문 재계산을 보증하지 않음. 팀은 별도로 동일 Neo4j DB·자료 버전을 확인해야 함.

## 3. 지표 및 비교 기준

K는 벡터 검색 결과의 **청크 수**이다. 정답 판단 단위는 문서 ID이며, 중복 문서가 반환되어도 Recall의 분자는 중복 계산하지 않는다.

| 지표 | 문항별 계산 | 전체 집계 |
|---|---|---|
| Hit@K | 상위 K개 안에 정답 문서가 하나라도 있으면 1 | 평균 Hit Rate |
| MRR@K | 첫 정답 청크 순위 r의 1/r, 없으면 0 | 평균 |
| Recall@K | 발견한 서로 다른 정답 문서 수 / 전체 정답 문서 수 | 문항별 평균(Macro Recall) |
| AllGold@K | 상위 K개에서 모든 정답 문서를 발견했으면 1 | 평균 |

예: 정답 DEC_001, DEC_003, DEC_004. 상위 3개 청크가 DEC_001, DEC_001, DEC_003이면 Hit=1, RR=1, Recall=2/3, AllGold=0.

- 검색 결과를 문서 단위로 중복 제거한 뒤 순위를 다시 매기지 않음.
- 기본 그룹의 기대 경로(vector, graph, hybrid)별 성능도 별도 집계. 예를 들어 GraphRAG에서 그래프 검색이 필요한 문항에 대해 벡터 검색이 어느 정도 근거 문서를 찾는지 확인.
- GraphRAG는 그래프 span과 벡터 청크를 함께 반환할 수 있음. 따라서 서로 다른 순위·근거 단위의 MRR을 그대로 비교하여 우위를 단정하지 않음.
- 동일 평가 원장 해시, 출처 원장 해시, 정답 문서, 기본 문항 ID 집합과 동일한 근거 개수 예산을 고정한 뒤 문서 단위 Hit/Recall/AllGold를 비교. GraphRAG 순위 또는 근거 단위 비교를 수행하려면 공통 기준을 별도 합의.
- 실제 답변 정확성·충실성, 구절 검증, 처분 귀속, 경로 선택과 안전성은 RAGAS·검증·trajectory·Guardrails의 별도 평가 대상.

## 4. 실행 및 시험

프로젝트 루트에서 실행. 기존 팀 `.env`를 사용하며 키를 새 파일에 기록하지 않는다.

### ① 단위 시험

Windows CMD 및 PowerShell:

```cmd
uv run --no-project --with truststore python -m unittest discover -s tests -p test_vector_baseline.py -v
```

예상: Ran 26 tests / OK (기존 23개 유지·보완, 3개 추가). Windows truststore는 기존 vector_search의 시스템 인증서 검증에 필요하며 시험에서 외부 DB·LLM을 호출하지 않는다.

기존 벡터 검색 회귀 시험 포함:

```cmd
uv run --no-project --with truststore python -m unittest discover -s tests -p "test_vector*.py" -v
```

추가로 실행할 수 있는 기존 벡터 검색 관련 시험. 기존 테스트에는 `data/raw/GUIDE_004.json`이 필요하다. 전체 회귀 시험은 최종 main에서 251개 통과.

### ② 기존 12문항 모의 시험

```cmd
uv run src/evaluation/vector_baseline.py --demo
```

고정 모의 순위 및 가상 청크 ID 사용. 실제 임베딩, Neo4j 호출 없음. 기존과 동일한 모의 결과:

| K | Hit@K | MRR@K | Recall@K | AllGold@K |
|---:|---:|---:|---:|---:|
| 1 | 0.5714 | 0.5714 | 0.3095 | 0.1429 |
| 3 | 0.8571 | 0.7143 | 0.7619 | 0.5714 |
| 5 | 0.8571 | 0.7143 | 0.8095 | 0.7143 |

기본 7/7, 검색 시뮬레이션 9건, 제외 3건. 실제 성능 아님. 최종 평가 원장에는 모의 순위를 임의 생성하지 않음.

### ③ 기존 12문항 예비 실제 평가(선택)

```cmd
uv run src/evaluation/vector_baseline.py --live
```

- 기존 12문항에 대해 실제 임베딩과 DB 검색 9회.
- 이미 측정한 12문항 결과가 있다면 다시 측정할 필요는 없음. 신규 자료 버전 확인이 필요한 경우만 수행.
- 예비 평가에서만 `--primary-only`, `--k`, `--min-score`를 변경할 수 있음. `--questions`는 두 모드 모두 원장 경로 지정에 사용 가능.

### ④ 최종 24문항 공식 실제 평가

최신 main의 고정 24문항 원장 및 자료 버전을 확보한 뒤 다음 명령 실행:

```cmd
uv run src/evaluation/vector_baseline.py --live --official
```

기본 입력: `eval/questions_eval.jsonl`, `data/sources.jsonl`.

- 24문항, 고유 ID, 모든 `label_status=fixed` 및 유효 정답 라벨 필수. 고정 원장을 임의 수정하거나 미검수 라벨을 fixed로 바꾸지 않음.
- 기준 설정: text-embedding-3-small(1536차원), chunk_embedding, cosine, top_k=5, min_score=0.40, doc_types=None.
- K=1,3,5는 동일 검색 결과의 앞부분으로 계산. 질문당 외부 검색 1회.
- 공식 모드에서는 K·min_score 변경 및 primary-only 불허(재현성을 위한 이번 구현의 선택). 팀이 합의하여 설정을 변경하면 코드·README·비교 조건도 함께 갱신.
- 전체 24문항을 결과에 기록. 현재 원장 기준 제어 5개 검색 제외, 진단 3개 검색하되 기본 성능에서 제외. 정상 완료 시 검색 19회, 기본 16/16문항, 검색 오류 0건. 성능 점수는 실측 결과를 그대로 사용.
- 최종 원장·출처 원장이 없거나 교차 검수·고정되지 않았다면 검색 전에 종료 코드 2로 중단. 파라미터·라벨 오류도 동일.

팀이 협의하여 파일 위치가 다른 경우:

```cmd
uv run src/evaluation/vector_baseline.py --live --official --questions eval/questions_eval.jsonl --sources data/sources.jsonl
```

### Neo4j 경고

기존 vector_search가 `db.index.vector.queryNodes`를 사용하는 환경에서는 deprecated 알림이 발생할 수 있다. 기존 검색 함수를 변경하지 않으므로 본 평가 수정에서 해당 경고를 처리하지 않았다. 오류가 아닌 알림이면 평가 완료를 기다리고 종료 코드·보고서를 확인한다.

## 5. 결과 파일

예비 모드와 공식 모드 분리. 실행마다 새로운 폴더 생성.

```text
reports/vector_baseline/
  demo/<UTC 실행 시각_고유 ID>/
  live/<UTC 실행 시각_고유 ID>/
eval/results/vector_baseline/
  live/<UTC 실행 시각_고유 ID>/
```

각 결과 폴더에 `summary.json`과 `per_question.csv` 저장. Excel 호환 CSV(UTF-8 BOM). `--output-dir`로 저장 위치 지정 가능.

| 주요 JSON 필드 | 내용 |
|---|---|
| schema_version | 2(이번 보고서 형식) |
| evaluation_scope | preview 또는 official |
| dataset, source_ledger | 입력 파일명·해시·검색 대상 문서 수 |
| settings, retrieval_config | 검색 설정·모델·벡터/평가 코드 해시 |
| counts, primary_complete, all_attempted_complete | 문항 수·채점 수·오류 수·완결 상태 |
| labels_reviewed | 기존 보고서 필드 유지. 모든 라벨이 reviewed 또는 fixed이면 true. 공식 모드는 별도로 fixed만 허용 |
| primary_metrics | 기본 평가 문항의 평균 지표 |
| primary_by_expected_route | 기대 검색 경로별 기본 평가 지표 및 분모 |
| comparison | 원장 해시, 비교 문항 ID, 순위·정답 단위, 예산, 완결 상태 |
| questions | 문항별 검색 결과 ID·순위·점수·지표·오류/제외 코드 |

- 질문 본문, 답변 초안, 원문 구절, API 키 및 원래 예외 메시지는 결과에 기록하지 않음.
- 정상 검색 0개는 지표 0. 검색 오류는 미채점으로 처리하되 비교 분모에서 누락된 문항을 명확히 표시. 모든 문항이 오류이면 지표 null.
- 종료 코드 0: 검색 대상 모두 정상 처리. 1: 검색 오류 또는 불완전 결과 있음(보고서 저장). 2: 입력 원장·옵션 오류(검색 전에 종료).
- official이라도 오류 발생 시 완전한 공식 성능 결과로 사용 불가. `comparison.complete=true` 및 `labels_reviewed=true` 확인. `preview` 또는 `demo` 결과를 최종 점수로 발표하지 않음.

## 6. 검증 현황 (2026-12-24)

- Python 3.12.16 환경에서 기준선 단위·연동 시험 **26/26 통과**. 이전 23개 시험 재사용 및 공식 라벨 계약 검사 보완, 추가 3개 시험.
- 실제 고정 원장 24문항과 출처 원장 31건을 읽어 모든 정답 문서 ID 유효 여부 확인. 실제 원장 파일 바이트와 해시 보존 확인.
- 실제 고정 원장으로 `--live --official` 경로를 모의 검색 연결 시험: 검색 대상 19개에 각 1회 호출, 기본 16개, 제어 5개 제외, EV21 정답 문서 ID 보존 및 미채점, JSON/CSV 24개 기록, 공식 비교 조건 및 원장 해시 기록 확인.
- 기존 12문항 모의 순위·지표 및 평가 출력 유지. 기존 벡터 검색 본체를 모의 임베딩 및 DB에 연결하는 시험 통과.
- 실제 Neo4j 및 임베딩 API는 호출하지 않음. 위 시험은 공식 평가 실행 준비와 코드 계약 확인이며 실제 검색 성능 결과가 아님.
- 공식 벡터 평가 결과(2026-12-24)는 `eval/results/vector_baseline/live/`에 있고, 최종 main의 전체 회귀 테스트는 251개 통과 상태다(2026-12-25). GraphRAG 및 RAGAS 비교는 동일 고정 원장 및 자료 버전으로 별도 진행.

## 7. 변경 범위

- `src/evaluation/vector_baseline.py`: fixed 라벨 지원, control의 선택적 근거 문서 ID 허용, 공식 평가의 fixed 검증 및 기존 보고서 필드 하위 호환성 유지.
- `tests/test_vector_baseline.py`: 기존 23개 시험 재사용·보완 및 실제 원장/그룹별 근거 규칙/기존 라벨 호환성 시험 3개 추가.
- `src/evaluation/README.md`: 고정 원장 형식, 24문항 구성, 공식 실행 명령과 완료 기준 갱신.
- 검색 함수, 청킹·적재, 원장, 정답, 점수 계산 방법, K 및 최소 유사도·임베딩 설정, Supervisor 변경 없음.
