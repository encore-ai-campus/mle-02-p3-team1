# AI Privacy Navigator 적재 가이드

## 문서 적재

VS Code에서 팀 저장소를 열고, 터미널의 현재 폴더를 저장소 루트로 맞춥니다. Python 3.10 이상과 `uv`를 사용합니다. 수림님이 원장 반영을 알리면 로컬 `main`에서 `git pull --ff-only origin main`을 실행해 반영된 원장과 원문을 함께 받습니다.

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

## 그래프 관계 적재

문서와 청크 적재가 끝나고 수림님이 메타 검수를 완료하면 진행합니다. `graph.py`와 `documents.py`를 같은 `src/ingest/` 폴더에 두고, 최신 `main`의 `data/`와 `docs/`를 사용합니다. 문서 적재에서 사용한 팀 Neo4j 설정을 저장소 루트의 `.env`에서 읽습니다.

### Windows에서 Aura 인증서 확인

Windows에서는 Aura의 접속 포트가 열려 있어도 Python이 서버 인증서를 확인하지 못하면 연결에 실패할 수 있습니다. 이번에 확인한 환경에서는 Windows 자체의 인증서 검증이 통과했지만, Python에서는 인증서 검증에 실패해 Neo4j 드라이버에 `Unable to retrieve routing information`이 표시됐습니다.

수정한 `graph.py`를 Windows에서 실행하면 `uv`가 `truststore`를 준비하고, `check`와 `load`는 Neo4j 드라이버를 불러오기 전에 Windows의 시스템 인증서 검증을 사용하도록 설정합니다. `.env`의 Aura 주소는 `neo4j+s://`로 유지합니다. 수정본을 사용하면 아래의 짧은 명령을 Windows PowerShell에서도 그대로 실행할 수 있습니다. [truststore 공식 문서](https://truststore.readthedocs.io/en/latest/)

### 명령 3개와 실행 순서

```powershell
uv run src/ingest/graph.py plan
uv run src/ingest/graph.py check
uv run src/ingest/graph.py load
```

위에서부터 **한 줄씩 실행하고 정상 완료를 확인한 뒤 다음 줄로 넘어갑니다.** `plan`은 로컬 파일, `check`는 기존 Neo4j 데이터, `load`는 실제 그래프 적재를 확인하는 단계입니다.

이미 그래프를 적재한 뒤 Windows에서 연결을 다시 확인할 때는 `uv run src/ingest/graph.py check`만 실행하면 됩니다. 실제 적재가 필요한 경우에는 `check` 성공 후 `uv run src/ingest/graph.py load`를 실행합니다.

| 순서 | 명령 | 어디에서 무엇을 확인하는가 | Neo4j 사용 |
|---|---|---|---|
| 1. 적재 계획 | `uv run src/ingest/graph.py plan` | 로컬의 출처 원장·원문 JSON과 지적·처분·확인 항목·인용문 원장을 읽습니다. 근거 구절과 해시를 원문과 대조하고, 생성할 노드와 관계 수, 요건별 검수 상태를 출력합니다. | 연결 없음 |
| 2. 기존 적재 확인 | `uv run src/ingest/graph.py check` | 1단계의 파일 대조를 다시 한 뒤, `.env`가 가리키는 Neo4j에서 문서·청크를 읽습니다. 원문 해시, 청크 좌표·본문, 문서와 청크의 연결이 로컬 파일에 맞는지 확인합니다. | 읽기만 |
| 3. 그래프 관계 적재 | `uv run src/ingest/graph.py load` | 파일과 기존 DB 데이터를 다시 대조한 뒤, 요건·쟁점·확인 항목·처분 노드와 연결 관계를 저장합니다. 실행 결과에 신규 노드와 관계 수가 표시됩니다. | 메타 노드·관계 쓰기 |

세 명령 모두 OpenAI API를 호출하지 않습니다. `load`는 기존 문서·청크·임베딩과 벡터 인덱스를 보존합니다. 새 메타 노드 유형의 유일 제약을 확인하거나 추가하므로, DB 계정에 해당 스키마와 데이터 쓰기 권한이 필요합니다.

### 정상 완료 확인

- **`plan`** — 확정 원장 기준 문서 **31건**, 청크 **743개**, 근거 구절 **76개**. `R03`·`R05`·`R06`·`R07`·`R11`·`R12`의 상태가 모두 `verified`인지 확인합니다.
- **`check`** — `기존 Neo4j 문서·청크와 소유 관계 대조 완료`가 표시되면 현재 접속 대상에 그래프를 연결할 문서와 청크가 준비된 상태입니다.
- **`load`** — 메타가 아직 없는 DB에서 이 원장으로 처음 실행하면 **신규 메타 노드 38개·신규 관계 91개**가 생성됩니다. 같은 원장으로 다시 실행하면 **신규 메타 노드 0개·신규 관계 0개**가 정상입니다.

`Requirement`는 해당 요건의 확인 항목이 모두 `verified`일 때 `verified`로 저장합니다. 예를 들어 `R05`는 `CK05_01`과 `CK05_02`가 둘 다 승인돼야 합니다. 처분을 특정 지적에 연결할 때는 같은 결정문·요건의 지적 ID와 연결 근거를 확인합니다. 출처가 확인된 피심인 원장이 제공되면 조직 연결을 별도로 추가할 수 있습니다.

`plan`에 `pending` 요건이 표시되면 최신 원장을 받았는지 확인합니다. `check`에서 문서나 청크가 없거나 다르다고 나오면 `.env`의 Neo4j 접속 대상과 원문 버전을 확인한 뒤 다시 점검합니다.

팀 기준은 [아키텍처](https://github.com/encore-ai-campus/mle-02-p3-team1/blob/main/docs/architecture.md)와 [그래프 스키마](https://github.com/encore-ai-campus/mle-02-p3-team1/blob/main/docs/graph_schema.md)를 따릅니다.
