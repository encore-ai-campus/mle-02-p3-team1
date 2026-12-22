# 벡터 검색 (T-24)

팀 Neo4j에 적재한 청크에서 질문과 가까운 원문을 검색합니다. `vector_search`는 Supervisor와 벡터 기준선에서 공통으로 사용합니다. 함수 형식은 `docs/interface_spec.md`의 3절을 따릅니다.

## 실행 준비

- 최신 팀 저장소의 `src/ingest/documents.py`와 검색 원문을 사용합니다.
- 저장소 루트의 `.env`에 기존 OpenAI 및 Neo4j Aura 접속 설정을 저장합니다.
- 임베딩은 `text-embedding-3-small`(1536차원), 인덱스는 `chunk_embedding`, 기본 상위 결과는 5개, 최소 유사도는 0.40입니다.
- Windows에서 기존 Aura 인증서 오류를 해결하기 위해 `truststore`로 시스템 인증서 검증을 사용합니다. `uv`가 실행 의존성을 준비합니다.

## 실제 검색 확인

VS Code 터미널에서 저장소 루트를 기준으로 실행합니다.

```powershell
uv run src/retrieval/vector.py "해외에서 개인정보를 조회해도 국외이전인가?"
```

### 표 형식으로 검색 결과 확인

```powershell
uv run src/retrieval/vector.py "해외에서 개인정보를 조회해도 국외이전인가?" --table
```

`--table` 옵션은 다음 세 표를 출력합니다.

- 검색 상태 — `status`, `mode`, 검색 건수(`count`), `error_code`, `elapsed_ms`.
- 검색 결과 — 순위(`rank`), 청크 ID, 문서 ID, 유사도(소수점 4자리), 원문 시작·끝 위치.
- 출처 — 문서 ID별 공식 URL. 같은 출처는 한 번만 표시.

긴 원문과 해시는 기본 표에서 생략합니다. 전체 근거와 해시를 확인하려면 출력 옵션 없이 실행하여 기존 JSON을 출력합니다. `--debug`와 `--table`은 함께 사용할 수 있습니다. 검색 결과가 없거나 오류이면 검색 상태와 0건 안내가 표시됩니다.

### 검색 결과와 청크 본문 함께 확인

```powershell
uv run src/retrieval/vector.py "해외에서 개인정보를 조회해도 국외이전인가?" --table --show-quote
```

`--show-quote` 옵션은 검색 상태, 검색 결과, 출처 표에 이어 순위별 청크 본문(`quote`)을 출력합니다. 각 영역은 `====` 구분선으로, 각 청크는 `----` 구분선과 빈 줄로 분리합니다. 청크 ID, 유사도, 문서 ID와 제목, 원문 위치, 출처 URL을 본문 위에 표시하며 본문은 생략하거나 변경하지 않습니다. 검색 결과가 없거나 오류인 경우 본문 영역은 표시하지 않습니다.

| 출력 옵션 | 표시 내용 |
|---|---|
| 옵션 없음 | 기존 전체 SearchResult JSON (본문 및 해시 포함) |
| `--table` | 검색 상태, 순위 및 출처 표 |
| `--table --show-quote` | 검색 상태, 순위 및 출처 표 + 전체 청크 본문 |
| `--show-quote` | 위와 동일 (표 형식 자동 적용) |

본문을 3개만 확인할 때는 `--top-k 3`을 함께 사용합니다.

```powershell
uv run src/retrieval/vector.py "해외에서 개인정보를 조회해도 국외이전인가?" --table --show-quote --top-k 3
```

`--debug`도 동시에 사용 가능합니다. 출력 옵션은 임베딩, 검색 순위, 유사도 및 원문 데이터에 영향을 주지 않습니다.

### 문서 유형별 검색 확인

안내서에 한정해 확인하려면 다음과 같이 실행합니다.

```powershell
uv run src/retrieval/vector.py "해외에서 개인정보를 조회해도 국외이전인가?" --doc-type 가이드라인 --top-k 5
```

| 결과 항목 | 확인할 값 |
|---|---|
| `status` | 검색에 성공하면 `ok` |
| `mode` | `vector` |
| `evidence` | 최대 5개, 유사도 내림차순 |
| `evidence_id` | `GUIDE_004_C050`이 상위 5개에 있는지 확인 |
| `doc_id` | `GUIDE_004` |
| `start`, `end` | C050의 실제 청크 범위 `34300`, `35100`(끝 위치 제외) |
| `source_hash` | `c978b3a4da39a803d124b5a3dfe8cbc12de2f9deab1642c0e0417ca1cc3ab1ed` |
| `url` | [해외사업자 개인정보 보호법 적용 안내서](https://www.privacy.go.kr/front/bbs/bbsView.do?bbsNo=BBSMSTR_000000000049&bbscttNo=20691) |
| `quote` | 원문 `text[34300:35100]` 그대로. 국외에서 조회하는 경우에 관한 문장이 34943 위치에서 시작 |
| `span_id`, `page`, `role` | `null` |
| `score` | 실제 Neo4j 유사도(실행 시 확인) |

명세 예시의 `start`와 `end`는 구절 위치입니다. 실제 벡터 검색은 적재된 청크 전체의 원문 위치와 본문을 반환합니다. 위 C050 청크 범위와 해시는 현재 팀 원문 및 적재 코드로 확인한 값입니다. 실제 조회 순위와 점수는 팀 Aura에 연결한 뒤 확인합니다.

## 반환과 실패 처리

- `ok` — 원문 근거가 1개 이상 검색됨.
- `empty` — 결과 0건 또는 최소 유사도 미달.
- `error` — `bad_params`(잘못된 입력), `db_unavailable`(DB 연결 장애), `query_error`(쿼리·임베딩·설정 오류).
- 문서 유형은 `결정문`, `가이드라인`, `FAQ`를 지원합니다. 생략하면 전체 검색 대상입니다.
- 검색은 읽기 트랜잭션만 사용합니다. 질문 임베딩은 OpenAI API에서 1건 생성합니다.

## `query_error` 원인 확인

```powershell
uv run src/retrieval/vector.py "해외에서 개인정보를 조회해도 국외이전인가?" --debug
```

`--debug`는 설정(`settings`), 임베딩(`embedding`), Neo4j 검색(`neo4j_search`) 중 실패 단계와 오류 종류를 stderr에 표시합니다. API 키, 비밀번호, SDK 오류 본문, 질문 및 문서 본문은 디버그 로그에 기록하지 않습니다. 기존 SearchResult JSON의 형식은 동일합니다. `embedding` 성공 후 `neo4j_search` 실패이면 DB 쿼리 단계, `embedding` 실패이면 임베딩 요청·응답부터 확인합니다.

## 단독 시험

```powershell
uv run --no-project --with truststore python -m unittest discover -s tests -p test_vector.py -v
```

팀 원문으로 C050을 재현해 본문·좌표·해시·URL 반환 형식을 확인하고, 문서 유형 필터, 최소 유사도 전달, 빈 결과, 잘못된 입력, 오류 상태를 모의 처리합니다. 표 출력, 본문 표시 여부, 원문 보존, JSON 호환, 빈 결과와 오류 출력도 확인합니다. 시험에서는 외부 DB/API를 호출하지 않습니다. 실제 검색 명령으로 상위 결과와 유사도를 확인하는 단계가 별도로 필요합니다.
