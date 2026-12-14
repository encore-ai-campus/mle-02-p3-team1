# 그래프 스키마 (초안 v0.1, 2026-12-13)

AI Privacy Navigator · Neo4j Aura 1개 · 임베딩 text-embedding-3-small(1536, cosine)
`[결정]` 표시 = 송수림 확정 필요. 기본값을 채워 두었으니 그대로 두면 기본값으로 간다.

## 1. 전체 구조

```mermaid
flowchart LR
    DEC["Decision<br/>결정문 DEC_*"] -- CITES --> ART["Article<br/>조문"]
    DEC -- ABOUT --> ISS["Issue<br/>쟁점"]
    DEC -- AGAINST --> ORG["Organization<br/>피심인"]
    DEC -- IMPOSES --> MEA["Measure<br/>처분"]
    LAW["Law<br/>조문 원문 LAW_*"] -- TEXT_OF --> ART
    GUI["Guide<br/>가이드라인 GUIDE_*"] -- EXPLAINS --> ART
    FAQ["FAQ<br/>FAQ_*"] -- EXPLAINS --> ART
    GUI -- ABOUT --> ISS
    FAQ -- ABOUT --> ISS
    DOC["Document 공통<br/>(DEC·LAW·GUIDE·FAQ)"] -- HAS_CHUNK --> CH["Chunk<br/>본문 조각+임베딩"]
    CH -- NEXT --> CH
    CH -- MENTIONS --> ART
```

- 문서 노드 4종(Decision·Law·Guide·FAQ)은 모두 `:Document` 라벨을 같이 단다 → 벡터 검색 결과(Chunk)에서 문서 정보로 바로 올라갈 수 있다.
- 조문(Article)은 문서와 따로 둔다. 결정문이 인용한 조문은 LAW 원문이 아직 없어도 먼저 노드로 생기고, 백성현이 LAW를 수집하면 `TEXT_OF`로 붙는다(LAW 수집이 결정문 인용 목록 뒤에 오기 때문).
- 벡터는 별도 벡터 DB 없이 Neo4j의 Chunk 노드에 저장한다(벡터 인덱스). `[결정]` 기본값: Neo4j 하나로 벡터·그래프 모두 처리.

## 2. 노드

| 라벨 | 키(유일) | 속성 | 만드는 곳 |
|---|---|---|---|
| `:Document:Decision` | `doc_id` (DEC_001) | title, url, date, source, doc_type="결정문", collector, case_no(의안번호), decided_on | data/raw/DEC_*.json + 결정문 메타 |
| `:Document:Law` | `doc_id` (LAW_001) | title, url, date(그 조문 본의 시행일), source, doc_type="법령", collector, law_name, article_key(버전 포함) | data/raw/LAW_*.json |
| `:Document:Guide` | `doc_id` (GUIDE_001) | title, url, date(발행일), source, doc_type="가이드라인", collector | data/raw/GUIDE_*.json |
| `:Document:FAQ` | `doc_id` (FAQ_001) | title(질문), url, date, source, doc_type="FAQ", collector | data/raw/FAQ_*.json |
| `:Chunk` | `chunk_id` (DEC_001_C007) | doc_id, seq, text, char_start, char_end, embedding(1536) | 청킹·임베딩(백성현) |
| `:Article` | `article_key` (PIPA-28의8@2024-03-15) | base_key(PIPA-28의8), law_name, article_no("제28조의8"), title(조 제목), effective_date(시행일), law_no(법률 제19234호 등), is_current(현재 시행본이면 true) | 결정문 인용·LAW 수집 |
| `:Issue` | `issue_id` (ISS_TRANSFER) | name("국외이전") , description | 쟁점 목록(아래 5절) |
| `:Organization` | `name` | org_type(기업/공공/해외사업자) | 결정문 메타 |
| `:Measure` | `measure_id` (DEC_001_M1) | type(과징금/과태료/시정명령/개선권고/시정권고/공표), amount(원, 없으면 null), basis_article_key(처분 근거 조문, 버전 포함) | 결정문 메타 |

`article_key` 규칙: `{법코드}-{조번호}@{시행일}` — 같은 조문이라도 시행본이 다르면 다른 노드다(예: 舊 제29조와 현행 제29조는 섞지 않음). `base_key`(`{법코드}-{조번호}`)는 버전을 넘어 같은 조문을 묶을 때만 쓴다. 항·호는 키에 넣지 않고 CITES 관계 속성으로 둔다. `[결정]` 기본값: 조 단위 노드.

버전 규칙:
- 결정문의 CITES는 그 결정문이 적용한 시행본 노드를 가리킨다(의결서 각주의 시행일·법률 번호, 예: DEC_001 → 2024-03-15 시행 법률 제19234호).
- LAW 문서의 `date`는 그 조문 본의 시행일이다 → 적재할 때 이 날짜로 `article_key`를 만든다. 같은 조문·같은 시행본은 LAW 1건만 받는다.
- 과거 사건 질문 → 결정문이 CITES로 가리키는 시행본을 반환 / 현재 기준 질문 → `is_current = true`인 시행본을 반환. 답변에 시행일을 적는다.

| 법코드 | 법령 |
|---|---|
| PIPA | 개인정보 보호법 |
| PIPA_ENF | 개인정보 보호법 시행령 |
| SAFE_STD | 개인정보의 안전성 확보조치 기준(고시) |
| TECH_STD | 舊 개인정보의 기술적·관리적 보호조치 기준(고시, 2023.9.15 개정 전) |
| ETC_{약어} | 그 밖의 법령(나올 때 추가) |

예: 법 제28조의8(2024-03-15 시행본) → `PIPA-28의8@2024-03-15`, 시행령 제30조 → `PIPA_ENF-30@{시행일}`, 안전성 확보조치 기준 제6조 → `SAFE_STD-6@{시행일}`

## 3. 관계

| 관계 | 방향 | 속성 | 의미 |
|---|---|---|---|
| `HAS_CHUNK` | Document → Chunk | — | 문서의 본문 조각 |
| `NEXT` | Chunk → Chunk | — | 같은 문서 안 다음 조각(앞뒤 문맥 보강용) |
| `MENTIONS` | Chunk → Article | raw("제29조 제1항") | 그 조각 본문에 조문이 나옴 → 인용 구절 찾기 |
| `CITES` | Decision → Article | paragraph(항·호 원문 표기), role(위반/소지/검토/근거/처분근거) | 결정문이 인용한 조문(그 결정문이 적용한 시행본). 소지·검토는 위반이 확정되지 않은 것 → 근거부족 판정에 씀 |
| `ABOUT` | Decision·Guide·FAQ → Issue | — | 쟁점 |
| `AGAINST` | Decision → Organization | — | 피심인 |
| `IMPOSES` | Decision → Measure | — | 처분 |
| `TEXT_OF` | Law → Article | — | 조문 원문 문서 |
| `EXPLAINS` | Guide·FAQ → Article | — | 조문을 해설 |

## 4. 수집 JSON → 그래프 매핑

| JSON 필드 | 그래프 |
|---|---|
| doc_id | Document.doc_id, Chunk.doc_id, chunk_id 앞부분 |
| title, url, date, source, collector | Document 속성 그대로 |
| doc_type | 라벨: 결정문→Decision, 법령→Law, 가이드라인→Guide, FAQ→FAQ |
| text | Chunk로 쪼갬 → Chunk.text·embedding / 조문 패턴 → MENTIONS |

관계를 만드는 방법(`[결정]` 기본값):
- `MENTIONS`·LAW의 `article_key`: 정규식으로 자동 추출. 패턴 `(법|시행령|기준)?\s*제\d+조(의\d+)?(\s*제\d+항)?(\s*제\d+호)?` → 법코드는 앞 단어(“시행령”, “안전성 확보조치 기준”, 없으면 법)로 정한다.
- `CITES`·`ABOUT`·`AGAINST`·`IMPOSES`: 송수림이 결정문 판단 근거를 정리하면서 만드는 메타 파일 `data/meta/dec_meta.json`에서 읽는다(LLM 자동 추출 안 함 → 그래프에 지어낸 관계가 안 들어감).
- `EXPLAINS`·Guide/FAQ의 `ABOUT`: 정규식으로 본문 조문 패턴을 잡아 EXPLAINS를 만들고, 쟁점은 메타 파일에 doc_id별로 적는다.

`data/meta/dec_meta.json` 형식(1개 파일에 결정문 전부):

```json
[
  {
    "doc_id": "DEC_001",
    "case_no": "제2025-009-026호",
    "decided_on": "2025-04-23",
    "organization": {"name": "DeepSeek", "org_type": "해외사업자"},
    "issues": ["ISS_TRANSFER", "ISS_AGENT"],
    "applied_version": {"effective_date": "2024-03-15", "law_no": "법률 제19234호"},
    "cites": [
      {"article_key": "PIPA-28의8@2024-03-15", "paragraph": "제1항", "role": "위반"},
      {"article_key": "PIPA-30@2024-03-15", "paragraph": "제1항·제2항", "role": "위반"},
      {"article_key": "PIPA-15@2024-03-15", "paragraph": "제1항", "role": "소지"},
      {"article_key": "PIPA-3@2024-03-15", "paragraph": "제4항·제5항·제8항", "role": "근거"}
    ],
    "measures": [
      {"type": "시정권고", "amount": null, "basis_article_key": "PIPA-63의2@2024-03-15"},
      {"type": "개선권고", "amount": null, "basis_article_key": "PIPA-61@2024-03-15"}
    ]
  }
]
```

위 DEC_001 값: 의안번호·의결일은 결정문 목록 페이지, 위반·소지 조문과 처분(시정권고·개선권고)은 결정문 본문(dec_candidates.md 1절), 적용 시행본(2024-03-15, 법률 제19234호)은 의결서 공개용 PDF 3쪽 각주, 제3조제4·5·8항은 같은 PDF 10쪽(조문 제시)·13·15쪽(판단) 기준이다. 쟁점 id와 cites 일부(제18조·제22조의2·제29조 소지)는 dec_meta.json을 채울 때 마저 넣는다.

## 5. 쟁점(Issue) 목록 — 기본값

결정문 후보 28건 제목 기준으로 잡은 초기 목록. 결정문을 읽으며 늘리거나 합친다.

| issue_id | name |
|---|---|
| ISS_CONSENT | 수집·이용 동의·고지 |
| ISS_TRANSFER | 국외이전 |
| ISS_THIRD | 제3자 제공·처리위탁 |
| ISS_SAFETY | 안전조치(접근통제·암호화·접속기록) |
| ISS_BREACH | 유출 통지·신고 |
| ISS_POLICY | 처리방침 공개 |
| ISS_AGENT | 국내대리인 |
| ISS_AI | AI 학습·생성형 AI 처리 |
| ISS_BIOMETRIC | 생체정보(안면인증 등) |
| ISS_CHILD | 아동 개인정보 |
| ISS_RIGHTS | 정보주체 권리(열람·삭제·처리정지) |
| ISS_DESTROY | 파기·보유기간 |

## 6. 제약·인덱스 (적재 전에 한 번 실행)

```cypher
CREATE CONSTRAINT document_id IF NOT EXISTS FOR (d:Document) REQUIRE d.doc_id IS UNIQUE;
CREATE CONSTRAINT chunk_id IF NOT EXISTS FOR (c:Chunk) REQUIRE c.chunk_id IS UNIQUE;
CREATE CONSTRAINT article_key IF NOT EXISTS FOR (a:Article) REQUIRE a.article_key IS UNIQUE;
CREATE INDEX article_base IF NOT EXISTS FOR (a:Article) ON (a.base_key);
CREATE CONSTRAINT issue_id IF NOT EXISTS FOR (i:Issue) REQUIRE i.issue_id IS UNIQUE;
CREATE CONSTRAINT org_name IF NOT EXISTS FOR (o:Organization) REQUIRE o.name IS UNIQUE;
CREATE CONSTRAINT measure_id IF NOT EXISTS FOR (m:Measure) REQUIRE m.measure_id IS UNIQUE;

CREATE VECTOR INDEX chunk_embedding IF NOT EXISTS
FOR (c:Chunk) ON (c.embedding)
OPTIONS {indexConfig: {`vector.dimensions`: 1536, `vector.similarity_function`: 'cosine'}};

CREATE FULLTEXT INDEX chunk_text IF NOT EXISTS FOR (c:Chunk) ON EACH [c.text];
```

## 7. 청킹 기준 (백성현 구현, 기본값)

- 결정문·가이드라인: 문단 기준, 최대 800자, 겹침 100자. `chunk_id = {doc_id}_C{순번3자리}` (DEC_001_C001부터)
- 법령(조문 1건)·FAQ(질문 1건): 800자 이하면 1문서 1청크(`_C001`), 넘으면 위와 같이 자른다.
- Chunk.text는 원문 그대로(요약·수정 금지) → 답변의 인용 구절을 여기서 그대로 뽑는다.
- `[결정]` 800자/100자는 12/16 기준선에서 검색이 안 잡히면 한 번만 조정하고, 평가 시작 후엔 고정.

## 8. Cypher 검색 예시 (graph_search가 쓰는 고정 쿼리)

`[결정]` 기본값: LLM이 Cypher를 자유 생성(Text2Cypher)하지 않고, 아래 고정 쿼리 중 하나를 Supervisor가 고르고 파라미터만 채운다 → 없는 라벨·관계를 지어내 실패하는 일을 막는다.

Q1 특정 결정문이 인용한 조문 (`cited_articles`)
```cypher
MATCH (d:Decision {doc_id: $doc_id})-[c:CITES]->(a:Article)
OPTIONAL MATCH (d)-[:HAS_CHUNK]->(ch:Chunk)-[:MENTIONS]->(a)
RETURN d.doc_id, d.title, d.url, a.article_key, a.article_no, c.paragraph, c.role,
       collect(ch {.chunk_id, .text})[0..2] AS evidence_chunks
```

Q2 조문으로 결정문 찾기 (`decisions_by_article`) — 시행본이 달라도 같은 조문이면 모으고, 각 결정문이 적용한 시행일을 같이 돌려준다
```cypher
MATCH (a:Article {base_key: $base_key})<-[c:CITES]-(d:Decision)
OPTIONAL MATCH (d)-[:IMPOSES]->(m:Measure)
RETURN d.doc_id, d.title, d.url, d.decided_on, a.effective_date AS applied_version, c.role, collect(m.type) AS measures
ORDER BY d.decided_on DESC LIMIT $limit
```

Q3 쟁점으로 결정문·해설 찾기 (`docs_by_issue`)
```cypher
MATCH (i:Issue {issue_id: $issue_id})<-[:ABOUT]-(doc:Document)
RETURN doc.doc_id, doc.doc_type, doc.title, doc.url, doc.date
ORDER BY doc.date DESC LIMIT $limit
```

Q4 조문 원문·해설 (`article_detail`) — 과거 사건 질문은 `$doc_id`(결정문이 적용한 시행본), 현재 기준 질문은 `$doc_id = null`(현재 시행본). 과거 사건인데 적용 시행본이 그래프에 없으면 현행법으로 대신하지 않고 빈 결과를 돌려준다(→ 근거 부족 처리). 800자를 넘어 청크가 여러 개인 조문은 첫 청크만이 아니라 전체 청크를 seq 순서대로 `article_chunks`로 돌려준다
```cypher
OPTIONAL MATCH (:Decision {doc_id: $doc_id})-[:CITES]->(cited:Article {base_key: $base_key})
OPTIONAL MATCH (cur:Article {base_key: $base_key, is_current: true})
WITH CASE WHEN $doc_id IS NULL THEN cur ELSE cited END AS a
WHERE a IS NOT NULL
OPTIONAL MATCH (law:Law)-[:TEXT_OF]->(a)
CALL {
  WITH law
  OPTIONAL MATCH (law)-[:HAS_CHUNK]->(c:Chunk)
  WITH c ORDER BY c.seq
  RETURN collect(c.text) AS article_chunks
}
OPTIONAL MATCH (g:Document)-[:EXPLAINS]->(a)
RETURN a.article_key, a.article_no, a.effective_date, a.law_no, law.doc_id, law.url,
       article_chunks,
       collect(DISTINCT g {.doc_id, .doc_type, .title, .url}) AS explained_by
```

## 9. Multi-hop 예시 경로 (시연·평가용)

M1 “딥시크와 같은 조문을 위반한 다른 결정은 어떤 처분을 받았나?” — 결정문 → 조문 → 다른 결정문 → 처분 (3홉)
```cypher
MATCH (d1:Decision {doc_id: $doc_id})-[:CITES {role: '위반'}]->(a1:Article)
MATCH (a2:Article {base_key: a1.base_key})<-[:CITES {role: '위반'}]-(d2:Decision)-[:IMPOSES]->(m:Measure)
WHERE d2 <> d1
RETURN a1.base_key, a1.effective_date AS d1_version, d2.doc_id, d2.title, d2.url,
       a2.effective_date AS d2_version, m.type, m.amount
LIMIT $limit
```

M2 “딥시크가 지적받은 국외이전에 대해 가이드라인은 뭐라고 하나?” — 결정문 → 쟁점 → 가이드·FAQ → 본문 조각 (3홉)
```cypher
MATCH (d:Decision {doc_id: $doc_id})-[:ABOUT]->(i:Issue {issue_id: $issue_id})
      <-[:ABOUT]-(g:Document)-[:HAS_CHUNK]->(c:Chunk)
WHERE g:Guide OR g:FAQ
RETURN i.name, g.doc_id, g.title, g.url, c.chunk_id, c.text
LIMIT $limit
```

M3 “해외사업자가 받은 처분과 그 근거 조문” — 피심인 유형 → 결정문 → 처분·조문 (2~3홉)
```cypher
MATCH (o:Organization {org_type: '해외사업자'})<-[:AGAINST]-(d:Decision)-[:IMPOSES]->(m:Measure)
OPTIONAL MATCH (a:Article {article_key: m.basis_article_key})
RETURN o.name, d.doc_id, d.title, d.url, m.type, m.amount, a.article_no
ORDER BY d.decided_on DESC LIMIT $limit
```

## 10. 송수림 결정 목록(이 문서)

1. 벡터를 Neo4j에 같이 저장 — 기본값: 예
2. 조문 노드 단위 — 기본값: 조 단위, 항·호는 CITES 속성
3. CITES·쟁점·피심인·처분 관계 — 기본값: 송수림 메타 파일 수동(`data/meta/dec_meta.json`), 조문 언급(MENTIONS)만 정규식 자동
4. 쟁점 목록 12개 — 기본값: 5절 그대로 시작
5. 청킹 800자/겹침 100자 — 기본값: 그대로
6. 그래프 검색 방식 — 기본값: 고정 Cypher 템플릿 7개(Q1~Q4, M1~M3), 자유 Cypher 생성 안 함
