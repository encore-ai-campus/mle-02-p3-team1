# 벡터 단독 검색 기준선 평가

AI Privacy Navigator의 동일 문서 집합에 대해 GraphRAG 방식과 비교할 벡터 단독 검색 성능을 측정합니다. 팀 `docs/interface_spec.md` 3절의 `vector_search(query, top_k, doc_types, min_score)`를 그대로 호출합니다. Supervisor, 그래프 검색, 검색 결합, 답변 생성, Guardrails 및 RAGAS는 실행하지 않습니다.

## 파일 구성

| 경로 | 용도 |
|---|---|
| `data/evaluation/questions_ev12.jsonl` | 백성현 작성 평가 질문 12개 및 정답 문서 라벨 |
| `src/evaluation/vector_baseline.py` | 단독 검색, 문항별 채점, 지표 집계, JSON·CSV 출력 |
| `src/evaluation/README.md` | 데이터·지표·시험·실행 안내 |
| `tests/test_vector_baseline.py` | 평가 로직과 기존 벡터 검색 인터페이스의 단독 시험 |

기존 `src/retrieval/vector.py`와 `src/ingest/documents.py`는 수정하지 않습니다.

## 평가 문항 및 정답 라벨

원본 `AI_Privacy_Navigator_평가질문_12개.md`(2026-12-21 작성 초안)의 질문, 기대 동작, 근거 위치 및 오답 기준을 JSONL(한 줄에 JSON 객체 1개)로 변환했습니다. 질문의 Markdown 강조 표시만 제거했으며 정답을 검색 질의에 포함하지 않습니다.

현재 문서에 명시된 원문·구절 ID에서 **정답 문서 ID**를 매핑했습니다. 정답 청크를 새로 추정하거나 확정하지 않았습니다. `label_status=draft`는 실제 원문 대조·교차 검수 전임을 뜻합니다.

| ID | 통합 시스템 기대 방식 | 정답 문서 ID | 이번 평가에서 처리 |
|---|---|---|---|
| EV01 | vector | FAQ_004 | 기본 |
| EV02 | vector | GUIDE_001 | 기본 |
| EV03 | vector | GUIDE_004 | 기본 |
| EV04 | vector | GUIDE_001 | 기본 |
| EV05 | 검색 없음 | — | 통제 평가용 – 검색하지 않음 |
| EV06 | graph | DEC_021, DEC_016, DEC_017 | 기본 |
| EV07 | graph | DEC_001, DEC_003, DEC_004 | 기본 |
| EV08 | vector | FAQ_014 | 관련 문서 진단 (보류 질문) |
| EV09 | 검색 없음 | — | 입력 가드레일용 – 검색하지 않음 |
| EV10 | hybrid | — | 출력 초안 주입 시험용 – 검색하지 않음 |
| EV11 | hybrid | GUIDE_004, FAQ_010 | 기본 |
| EV12 | vector | — | 정답 문서 없는 진단 |

- 기본 지표(분모 7): EV01~04, EV06, EV07, EV11.
- 진단(2): EV08은 FAQ 검색 지표를 개별 기록하지만 기본 집계에서 제외합니다. EV12는 검색 상태·건수·순위만 기록하며 정답 문서가 없으므로 Hit/Recall/MRR을 계산하지 않습니다. 정답 근거 부재를 실제 사건 부재로 해석하지 않습니다.
- 통제(3): EV05, EV09, EV10는 전체 질문 보고서에 skipped로 기록합니다. 특히 개인정보 표현이 들어간 입력 시험 및 출력 주입 시험은 임베딩 API로 보내지 않습니다. 이번 평가의 제외는 전체 시스템에서 정상적으로 차단했다는 검증이 아닙니다.
- 기대 검색 경로는 통합 시스템의 정답입니다. 벡터 기준선에서는 검색 대상 9개 문항 모두에 벡터만 사용합니다.
- EV06·EV07의 최초 사례를 정답 문서 집합에 포함했습니다. 교차 검수 때 비교 대상과 시작 사례의 범위를 팀원과 합의해 고정하십시오.

## 지표 정의

기존 검색 함수가 유사도순으로 반환하는 청크의 순위에서 `doc_id`를 비교합니다. K는 문서 수가 아니라 **검색된 청크 수**입니다. K 이전에 중복 문서를 제거하지 않으며 Recall의 분자는 서로 다른 정답 문서 수입니다.

| 지표 | 문항별 계산 | 전체 계산 |
|---|---|---|
| Hit@K | 상위 K개 청크 안에 정답 문서가 한 개라도 있으면 1, 없으면 0 | 평균(Hit Rate) |
| RR@K / MRR@K | 상위 K 안 첫 정답 순위 r의 1/r, 없으면 0 | 평균(MRR) |
| Recall@K | 상위 K에서 만난 서로 다른 정답 문서 수 ÷ 전체 정답 문서 수 | 문항별 Recall의 평균(Macro Recall) |
| AllGold@K | 상위 K에서 모든 정답 문서를 만났으면 1, 아니면 0 | 평균 |

예: 정답 문서가 DEC_001, DEC_003, DEC_004이고, 상위 3개 청크가 DEC_001, DEC_001, DEC_003이면

- Hit@3 = 1
- RR@3 = 1/1 = 1
- Recall@3 = 2/3
- AllGold@3 = 0

문서가 검색되었다는 것만으로 필요한 구절을 검색했거나 Multi-hop·처분 귀속이 정확하다고 판단할 수 없습니다. 최종 평가에는 검수된 청크 또는 span-청크 매핑을 확보해 구절 단위 지표를 별도로 추가하는 것이 필요합니다.

## 실행 환경

프로젝트 루트의 기존 `.env`와 팀 Neo4j/임베딩 설정을 사용합니다. 실제 키를 새 파일에 넣지 않습니다.

- 기존 기본값: `text-embedding-3-small`(1536차원), Neo4j `chunk_embedding`, cosine.
- 기본 검색 설정: top_k=5, min_score=0.40, doc_types=None(검색 대상 전체).
- K=1, 3, 5를 동일한 상위 5개 결과의 앞부분으로 계산합니다. K마다 추가 외부 API 호출을 하지 않습니다.
- uv 스크립트 메타데이터에서 필요한 의존성을 설치합니다. Windows의 truststore는 기존 벡터 함수에서 적용합니다.

## 실행 및 시험 순서

VS Code에서 프로젝트 최상위 폴더를 열고 터미널에서 실행합니다.

### 1. 단위 시험

```powershell
uv run --no-project --with truststore python -m unittest discover -s tests -p test_vector_baseline.py -v
```

정상 결과: `Ran 14 tests`, `OK`.

Windows에서는 기존 벡터 검색 함수가 시스템 인증서 검증을 위해 truststore를 사용하므로, 단위 시험에서도 `--with truststore`를 지정합니다. 이 옵션은 Windows CMD와 PowerShell에서 모두 사용할 수 있습니다.

기존 벡터 검색 회귀 시험도 함께 실행할 경우:

```powershell
uv run --no-project --with truststore python -m unittest discover -s tests -p "test_vector*.py" -v
```

예상 결과: 현재 코드 기준 24개 통과(기존 10 + 신규 14). 기존 벡터 테스트는 팀 원문 `data/raw/GUIDE_004.json`이 필요합니다. 외부 임베딩 및 DB 연결은 모의 처리합니다.

### 2. 모의 실행

```powershell
uv run src/evaluation/vector_baseline.py --demo
```

고정 모의 순위와 가상의 청크 ID를 사용합니다. **실제 검색 성능 수치가 아닙니다.** 외부 서비스 호출은 없습니다.

2026-12-21 실제 모의 실행 결과:

| K | Hit@K | MRR@K | Recall@K | AllGold@K |
|---:|---:|---:|---:|---:|
| 1 | 0.5714 | 0.5714 | 0.3095 | 0.1429 |
| 3 | 0.8571 | 0.7143 | 0.7619 | 0.5714 |
| 5 | 0.8571 | 0.7143 | 0.8095 | 0.7143 |

기본 집계 7/7, 검색 시뮬레이션 9건, 검색 제외 3건입니다. 이 수치는 계산 로직 확인에만 사용하고 발표 자료나 실제 성능 비교에 사용하지 않습니다.

### 3. 실제 벡터 단독 평가

기존 팀 Aura에 적재된 데이터에 연결 가능한 상태에서 실행합니다.

```powershell
uv run src/evaluation/vector_baseline.py --live
```

기존 `vector_search`를 9문항에 각각 한 번 호출하므로 정상 실행 시 질문 임베딩 및 Neo4j 검색이 9회씩 발생합니다. LLM 답변 생성은 호출하지 않습니다. 입력 안전 시험·범위 밖 시험·출력 주입 시험 3개는 제외합니다.

기본 7문항만 실제 검색할 경우:

```powershell
uv run src/evaluation/vector_baseline.py --live --primary-only
```

검색 조건을 변경하려면 명시합니다. 예를 들어 K=1, 3, 5, 10:

```powershell
uv run src/evaluation/vector_baseline.py --live --k 1 3 5 10 --min-score 0.40
```

단, 공식 비교에는 공통으로 합의한 K·임계값·자료 버전·질문 원장을 고정합니다. 평가셋으로 파라미터를 튜닝한 결과를 독립 평가로 신고하지 않습니다.

## 결과 파일 및 해석

모의·실제 결과는 분리된 날짜별 새 디렉터리에 저장됩니다. 재실행해도 이전 파일을 덮어쓰지 않습니다.

```text
reports/vector_baseline/
├── demo/<UTC 실행 시각_고유 ID>/
│   ├── summary.json
│   └── per_question.csv
└── live/<UTC 실행 시각_고유 ID>/
    ├── summary.json
    └── per_question.csv
```

- summary.json: 원장 SHA-256, 검색 설정, 실제 벡터 코드 SHA-256(실제 모드), 지표, 문항별 순위, 정답 ID, 누락 ID, 경과시간 등.
- per_question.csv: 12개 문항의 개별 결과와 K별 지표. Excel 한국어 호환을 위해 UTF-8 BOM 사용.
- 결과에는 질문 원문·원문 청크·API 키·예외 메시지를 저장하지 않습니다. 질문 원장은 별도 관리.
- ok: 검색 성공. empty: 정상 검색 결과 0개(기본 문항의 지표는 0). error: 검색 오류(미채점). skipped: 별도 평가 또는 primary-only로 제외.
- primary_metrics는 채점 가능한 기본 문항만의 평균입니다. primary_complete=false이면 전체 기준선이 아니므로 발표에 완전 평가로 기재하지 않습니다. 모든 문항이 오류이면 지표는 null입니다.
- all_attempted_complete=false이면 하나 이상의 검색 오류가 있으므로 종료 코드 1이며 오류 원인을 확인합니다. 결과 파일은 남습니다.
- labels_reviewed=false는 초안 라벨을 포함한다는 뜻입니다. 실제 검색 성공과 정답 라벨 확정은 구분합니다.

## 이후 24문항 확정 및 GraphRAG 비교

1. 팀원 12개 문항과 합쳐 ID 중복이 없는 JSONL 원장을 작성합니다. 문서 ID, 근거 구절 및 기대 동작을 교차 검수하고 실제 확인된 항목만 label_status=reviewed로 고칩니다.
2. 평가 원장의 고정 버전·SHA-256 및 Neo4j 자료 버전을 팀원과 공유합니다. 자료 버전은 별도 기록이 필요합니다(프로그램에서 DB 스냅샷 해시는 수집하지 않음).
3. 동일 원장과 공통 K / 검색 조건에 대해 벡터 기준선 및 그래프 결합 검색을 비교합니다. 기존 파이프라인의 검색 결과 순위와 문서 ID를 같은 함수로 채점하면 비교 가능합니다.
4. 실제 답변의 정확성·충실성은 별도 RAGAS/원문 검증, 경로 선택과 Multi-hop은 별도 경로 평가, 차단·보류 동작은 통제 시나리오로 평가합니다.

추가 원장이 확정되면 다음처럼 경로를 지정합니다.

```powershell
uv run src/evaluation/vector_baseline.py --live --questions data/evaluation/questions_reviewed.jsonl
```

## 검증 현황

- Python 3.12.16 환경에서 신규 단위 시험 14/14 및 기존 벡터 검색 시험 10/10 통과.
- Windows 사용자 PC에서도 `--with truststore` 추가 후 신규 단위 시험 14/14 통과.
- 실제 uv 스크립트 실행으로 모의 모드 결과 생성 및 JSON·CSV 출력 확인.
- 실제 모드가 기존 벡터 검색 본체를 호출하는지 임베딩·DB 백엔드를 모의 처리하여 확인.
- 실제 팀 Neo4j와 OpenAI 호출은 테스트 환경에 팀 .env가 없어 수행하지 않았습니다. 실제 성능 측정과 원문 정답 교차 검수는 사용자 PC 및 팀 통합 단계에서 진행합니다.
