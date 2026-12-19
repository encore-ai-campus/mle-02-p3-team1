# AI Privacy Navigator 문서 적재

ZIP의 `src/ingest/`를 팀 저장소 루트에 풀어 이전 적재 코드를 교체하고, VS Code 터미널을 저장소 루트에서 엽니다. Python 3.10 이상과 `uv`를 사용합니다. 수림님이 원장 반영을 알리면 로컬 `main`에서 `git pull --ff-only origin main`을 실행해 반영된 원장과 원문을 함께 받습니다.

| 명령 | 확인하는 내용 |
|---|---|
| `uv run src/ingest/documents.py check` | 로컬 `.env` 설정으로 지정한 Neo4j DB에서 `RETURN 1` 실행. OpenAI에 고정 테스트 문장 한 건을 보내 응답 모델과 1,536차원 확인. 결과는 각각 표시. |
| `python src/ingest/documents.py plan` | 출처 원장의 검색 대상 31건과 원문의 본문 해시를 대조하고 문서별 청크 수 확인. Neo4j나 OpenAI 호출 없음. |
| `uv run src/ingest/documents.py load` | **수림님이 원본과 수집 원장을 확정한 뒤 실행.** 원장 해시 대조, 임베딩, 문서·청크 적재, 벡터 인덱스 상태 확인. |

## 환경 점검

- 팀 저장소 루트의 기존 `.env` 사용. `NEO4J_URI`, `NEO4J_USERNAME`, `NEO4J_PASSWORD`, `NEO4J_DATABASE`, `OPENAI_API_KEY`를 확인합니다. Aura에서 받은 사용자명과 데이터베이스 이름을 그대로 사용합니다.
- 임베딩은 `text-embedding-3-small` 고정. `OPENAI_EMBEDDING_MODEL` 또는 `EMBEDDING_DIM`을 설정했다면 각각 `text-embedding-3-small`, `1536`이어야 합니다.
- `check`는 읽기 쿼리와 고정 문장 1건의 임베딩만 실행합니다. DB·인덱스·문서는 변경하지 않습니다. 두 줄 모두 `OK`면 환경 점검 완료입니다.
- 오류에는 누락된 설정의 이름이나 오류 분류만 표시합니다. 키·비밀번호·원문과 전체 오류 응답은 출력하지 않습니다.

## 입력 원문과 출처 좌표

- `data/sources.jsonl`에서 `use`가 `graph` 또는 `search`인 자료를 선택합니다. 이번 범위는 DEC 21건, GUIDE 2건, FAQ 8건으로 총 31건입니다. 같은 이름의 `data/raw/{doc_id}.json`에서 `text`를 읽습니다. 보관 자료는 적재 대상에서 빠집니다.
- 청크는 최대 800자, 겹침 100자입니다. `start`와 `end`는 JSON에서 읽은 원문 문자열의 글자 위치로, 시작은 포함하고 끝은 제외합니다. `text[start:end]`가 청크 본문과 일치합니다. 줄바꿈과 공백을 유지합니다.
- 청크 ID는 `DEC_001_C001` 형식입니다. `source_hash`는 문서 원문 전체의 UTF-8 SHA-256이며 `hash`는 청크 본문만의 UTF-8 SHA-256입니다. 원문 해시와 문자 위치로 인용 구절을 다시 확인할 수 있습니다.

## 확정 원장 및 적재

- `plan`과 `load`는 확정 `data/sources.jsonl`이 필요합니다. 대상 수나 본문 해시가 다르면 적재 전에 중단합니다. 원장의 `doc_id`, `use`, 본문 SHA-256을 사용합니다. 본문 해시는 `source_hash`, `text_hash`, `text_sha256`, `body_sha256`, `hash`, `sha256` 중 해당 값을 읽습니다. 해시 대상은 **JSON의 `text` 값 자체를 UTF-8로 인코딩한 결과**입니다. 원장에 URL이 있으면 원문과 대조합니다.
- DEC는 `Decision`, GUIDE와 FAQ는 `Guide` 노드에 연결합니다. 각 문서에서 `Chunk`로 `HAS_CHUNK` 관계를 저장합니다. `chunk_embedding` 인덱스는 1,536차원·cosine 설정입니다. Neo4j 계정에 스키마 생성과 데이터 쓰기 권한이 필요합니다.
- 동일한 자료로 다시 실행하면 ID로 노드·관계를 합치고, 모델과 차원이 검증된 기존 임베딩을 재사용합니다. 같은 ID의 원문·좌표가 바뀌거나 기존 인덱스에 다른 문서의 벡터가 있으면 중단합니다. 기존 데이터 삭제나 스키마 교체는 수행하지 않습니다.
- 지적·처분·체크리스트의 의미 관계는 승인된 메타데이터를 사용하는 별도 적재 단계입니다.
- `FAQ_003`의 발췌 상태와 조문 번호 대조는 별도 검수 기록에 남아 있습니다. 이 코드는 팀 원장의 검색 대상 지정을 따릅니다. 문서 적재 뒤 답변 근거로 허용할지는 근거 검증 단계에서 처리합니다.

팀 기준은 [아키텍처](https://github.com/encore-ai-campus/mle-02-p3-team1/blob/main/docs/architecture.md)와 [그래프 스키마](https://github.com/encore-ai-campus/mle-02-p3-team1/blob/main/docs/graph_schema.md)를 따릅니다.
