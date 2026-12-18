# 그래프 스키마

**사용자가 묻는 것은 특정 지적에 어떤 조치가 따랐느냐다.** 한 결정문에 여러 결과가 나오므로 사건 전체 금액을 바로 답하지 않는다. ‘무슨 문제가 있었나’는 판단 ID, ‘어떤 조치를 했나’는 결과 ID로 찾는다. 두 ID를 이어 주는 원문이 있을 때만 해당 판단의 결과로 답한다.

## 1. 입력과 원장

원장 6종(data/의 JSONL)은 로우데이터 확정과 메타 작성 단계에서 만든다. 아래 건수는 원문 71건으로 만든 사전 작업본 기준이며, 확정본에 맞춰 다시 센다.

- data/sources.jsonl에는 98개 실제 경로·커밋·문서 ID·발행일·공식 URL·본문 해시·활용 구분이 있다. 입력은 data/raw의 DEC·GUIDE·LAW JSON이다. doc_id가 중복되면 출처를 비교한다.
- data/chunks.jsonl은 22개 문서의 원문 시작·끝·해시 및 임시 청크 ID를 기록한다. 실제 청크는 최대 800자, 겹침 100자로 새로 만들고 ID는 DEC_001_C001 형식이다. 외부 배포 전 이용 조건을 점검한다. 법령 4개 후보는 같은 시행일인 2024-03-15 기준 LAW_013·014·015·020을 대조 대상으로만 골랐다. 사건 당시 적용 조문이나 현행법으로 간주하지 않는다. 이번 청크에는 포함하지 않았다.
- data/spans.jsonl은 43개와 보강 24개의 정확한 인용문을 담는다. 각 좌표는 원본 JSON을 해석한 문자열의 유니코드 문자 단위다. 시작 포함, 끝 제외다. source_hash는 text의 UTF-8 SHA-256, quote_hash는 text[start:end]의 SHA-256이다. 문서 파일의 Git 객체 ID와 구별한다. page는 PDF 대조 전 null이다. 안내서 근거의 좌표와 해시는 로우데이터 확정 후 확정본 기준으로 다시 계산한다.
- data/findings.jsonl에서 RAISED를 만든다. data/measures.jsonl에서 HAS_OUTCOME을 만들고, 판단 ID와 요건 ID 및 link_refs가 모두 있을 때만 FOR_REQUIREMENT를 만든다. 하나의 결과에 여러 연결이 필요하면 관계를 따로 만들고 결과 노드는 한 번만 생성한다.
- data/checklist.jsonl의 requirement_refs는 요건 근거, evidence_ids는 항목 근거다. 두 수준에서 각각 SUPPORTED_BY를 연결한다. request_names는 표시 사전용이다. 요청 자료는 별도 노드로 만들지 않는다.
- **pending은 후보**다. 근거가 속한 원문과 조건을 검수자가 대조하고 상태를 승인한 후에만 서비스에서 검색한다. 아래 후보 9개 판단과 결과 15개는 비교 시연 범위다. 각 사건의 모든 명령·공표·절차를 전수 구조화하지 않았다. C4는 전체 결과를 주장하기 전에 주문 전수 대조가 필요하다.

## 2. 노드 9종

| 노드 | 고유키 | 저장하는 것 |
|---|---|---|
| Decision | doc_id | 결정문 21건. 제목, 의결일, 출처 |
| Guide | doc_id | 검수된 안내서 후보 2건과 FAQ 8건 |
| Law | doc_id | 이번 적재에서 제외 |
| Chunk | chunk_id | 원문 구간, 본문, 해시, 임베딩 |
| Organization | org_id | 출처가 확인된 명칭과 별칭 |
| Measure | measure_id | 처분 종류, 상태, 금액, 근거 |
| Issue | issue_id | ISS_TRANSFER, ISS_AI |
| Requirement | requirement_id | 요건 6개. 제목, 조건, 상태 |
| Checklist | check_id | 확인 항목 본문, 상태, 요청 자료 |

- 요건 6개는 R03, R05, R06, R07, R11, R12다.
- 출처가 없는 조직 명칭은 공개하지 않는다.
- 법령은 적재·청킹·색인·연결에서 모두 제외한다. 제3조·제15조·제18조·제28조의8 각 1건만 대조 후보로 보존한다.
- 사건별 시행본 비교와 법령 해석은 지원하지 않는다.

## 3. 관계와 식별 규칙

| 관계 | 방향 | 뜻 |
|---|---|---|
| RAISED | Decision → Requirement | 지적 |
| HAS_OUTCOME | Decision → Measure | 처분 |
| FOR_REQUIREMENT | Measure → Requirement | 어느 지적의 처분인지 |
| AGAINST | Decision → Organization | 피심인 |
| HAS_REQUIREMENT | Issue → Requirement | 쟁점별 요건 |
| CHECKED_BY | Requirement → Checklist | 요건별 확인 항목 |
| SUPPORTED_BY | Requirement → Chunk | 요건의 근거 |
| SUPPORTED_BY | Checklist → Chunk | 확인 항목의 근거 |
| HAS_CHUNK | Decision → Chunk | 결정문의 청크 |
| HAS_CHUNK | Guide → Chunk | 안내서의 청크 |

관계를 만드는 조건은 다음과 같다.

- `RAISED`: 역할은 위반 또는 위반 소지다. 사실 근거와 판단 근거가 모두 있어야 한다.
- `HAS_OUTCOME`: Measure의 `doc_id`가 사건과 같고 결과 원문이 있어야 한다.
- `FOR_REQUIREMENT`: 같은 사건의 RAISED와 대응하고, 그 판단에 대한 처분이라는 근거가 있어야 한다.
- `AGAINST`: 피심인과 이름의 출처를 확인한 경우에만 만든다.
- `HAS_REQUIREMENT`: 쟁점별로 승인된 분류만 연결한다.
- `SUPPORTED_BY`: 검증된 공식 안내서 구간만 연결한다.
- `HAS_CHUNK`: 문서 소유 관계와 원본 좌표가 일치해야 한다.

`finding_id`는 사건 내부의 판단 하나를 가리킨다. 예를 들어 DEC_004의 첫 판단은 DEC_004_F01이다. `measure_id`는 DEC_004_M1처럼 사건별로 유일하다. 위반·소지, 사실·판단, 주문·산정은 별도 근거로 관리한다. 관계 속성의 참조 목록은 문자열 ID 배열로 저장하며, 원문 좌표 원장은 인용 복원에만 쓴다. 그래프 장애를 대신해 정답을 조회하지 않는다.

**연결 판정** — 같은 사건·요건에 판단이 두 개면 각각 식별한다. 한 처분이 여러 판단을 포괄할 때는 각 연결 구절을 확보하고 합산 여부를 표시한다. 항목별 금액이 분리되지 않으면 총액을 개별 판단에 배분하지 않는다. 연결이 없는 결과는 사건 전체 목록에만 남긴다. 멱등 적재 기준은 판단 ID, 결과 ID, 연결의 결과 ID와 판단 ID 쌍이다.

**결과 상태** — `imposed`는 금전 부과, `not_imposed`는 명시적 미부과, `nonmonetary`는 경고·시정권고·개선권고 등이다. 후자의 두 상태에는 금액을 넣지 않는다. 확인 불가와 미부과를 구분한다. 명시적 미부과는 해당 금전 처분의 미부과만 뜻한다.

### 3.1 속성표와 JSONL 매핑

노드와 관계가 가지는 속성을 한 줄에 하나씩 적는다. 원본은 같은 이름의 필드를 가져오는 JSONL 파일이다.

**노드 속성**

| 노드 | 속성 | 형식 | 필수 | 원본 |
|---|---|---|---|---|
| Decision | doc_id | 문자열 | 필수 | sources |
| | title | 문자열 | 선택 | sources |
| | url | 문자열 | 선택 | sources |
| | date | 문자열 | 선택 | sources |
| | source | 문자열 | 선택 | sources |
| Guide | doc_id | 문자열 | 필수 | sources |
| | title | 문자열 | 선택 | sources |
| | url | 문자열 | 선택 | sources |
| | date | 문자열 | 선택 | sources |
| | source | 문자열 | 선택 | sources |
| Chunk | chunk_id | 문자열 | 필수 | 실제 청킹 |
| | doc_id | 문자열 | 필수 | 실제 청킹 |
| | start | 정수 | 필수 | 실제 청킹 |
| | end | 정수 | 필수 | 실제 청킹 |
| | text | 문자열 | 필수 | 원문 |
| | source_hash | 문자열 | 필수 | sources |
| | embedding | 실수 배열 | 선택 | 실제 임베딩 |
| Organization | org_id | 문자열 | 필수 | 원장에 없음 |
| | name | 문자열 | 선택 | 원장에 없음 |
| | aliases | 문자열 배열 | 선택 | 원장에 없음 |
| Measure | measure_id | 문자열 | 필수 | measures |
| | doc_id | 문자열 | 필수 | measures |
| | kind | 문자열 | 필수 | measures |
| | outcome | 문자열 | 필수 | measures |
| | status | 문자열 | 필수 | measures |
| | order_refs | 문자열 배열 | 필수 | measures |
| | amount_krw | 정수 | 조건부 | measures |
| | amount_scope | 문자열 | 선택 | measures |
| | reason_refs | 문자열 배열 | 선택 | measures |
| Issue | issue_id | 문자열 | 필수 | checklist |
| Requirement | requirement_id | 문자열 | 필수 | checklist |
| | status | 문자열 | 필수 | 별도 검수 |
| | condition | 문자열 | 선택 | checklist |
| | title | 문자열 | 선택 | 원장에 없음 |
| Checklist | check_id | 문자열 | 필수 | checklist |
| | text | 문자열 | 필수 | checklist |
| | status | 문자열 | 필수 | checklist |
| | request_ids | 문자열 배열 | 필수 | checklist |

- `amount_krw`는 금액을 부과한 처분(`imposed`)에만 넣는다.
- `text`는 원문 text[start:end]이고, `embedding`은 1536차원이다. 원장에는 둘 다 없다.
- `start`와 `end`는 원문의 글자 위치다. chunks 원장의 청크 ID는 임시 번호라서 쓰지 않는다.
- Organization은 출처를 확인한 뒤 만들고, 확인된 명칭만 넣는다.
- Requirement의 `condition`은 확인 항목별 조건에서 가져온다.
- Law는 정의만 남기고 이번에는 적재하지 않는다.
- chunks 원장의 hash는 청크 구간의 해시다. `source_hash`는 sources에서 가져온다.
- 원장에 없는 속성은 원본을 확인한 뒤 만든다.

**관계 속성**

| 관계 | 속성 | 형식 | 원본 |
|---|---|---|---|
| RAISED | finding_id | 문자열 | findings |
| | role | 문자열 | findings |
| | status | 문자열 | findings |
| | fact_refs | 문자열 배열 | findings |
| | judgment_refs | 문자열 배열 | findings |
| FOR_REQUIREMENT | finding_id | 문자열 | measures |
| | status | 문자열 | measures |
| | link_refs | 문자열 배열 | measures |
| SUPPORTED_BY | span_id | 문자열 | checklist |

- 위 속성은 모두 필수다. `link_refs`가 비어 있으면 연결하지 않는다.
- `span_id`는 checklist의 `requirement_refs` 또는 `evidence_ids`에서 가져와 spans의 `span_id`와 맞춘다.
- 나머지 관계는 속성이 없다.

속성이 없는 관계는 다음 값으로 만든다.

- `HAS_OUTCOME`: measures의 `doc_id`와 `measure_id`
- `HAS_REQUIREMENT`: checklist의 `issue_id`와 `requirement_id`. 분류를 검수한 뒤 만든다.
- `CHECKED_BY`: checklist의 `requirement_id`와 `check_id`
- `HAS_CHUNK`: 실제 청크의 `doc_id`
- `AGAINST`: 피심인과 출처를 확인한 뒤 만든다.

spans는 span_id, doc_id, start, end, evidence_role, origin, source_hash, quote_hash, quote, chunk_ids, page, url, title을 가진 별도 원장이다.

SUPPORTED_BY는 spans의 임시 chunk_ids를 그대로 사용하지 않는다. 동일 문서 ID와 원문 해시에서 span 좌표와 겹치는 실제 청크를 찾는다. 경계에 걸치면 여러 청크를 연결하고 중복 구간을 제거해 전체 구절과 quote_hash를 대조한다. 누락 시 연결을 보류한다.

### 3.2 유일 제약과 벡터 인덱스

Neo4j 버전과 권한을 확인한 뒤 실행한다. 아래 생성문은 실제 실행하지 않았다. 임베딩 모델은 text-embedding-3-small, 1536차원, cosine이다.
```cypher
CREATE CONSTRAINT decision_id IF NOT EXISTS FOR (n:Decision) REQUIRE n.doc_id IS UNIQUE;
CREATE CONSTRAINT guide_id IF NOT EXISTS FOR (n:Guide) REQUIRE n.doc_id IS UNIQUE;
CREATE CONSTRAINT chunk_id IF NOT EXISTS FOR (n:Chunk) REQUIRE n.chunk_id IS UNIQUE;
CREATE CONSTRAINT org_id IF NOT EXISTS FOR (n:Organization) REQUIRE n.org_id IS UNIQUE;
CREATE CONSTRAINT measure_id IF NOT EXISTS FOR (n:Measure) REQUIRE n.measure_id IS UNIQUE;
CREATE CONSTRAINT issue_id IF NOT EXISTS FOR (n:Issue) REQUIRE n.issue_id IS UNIQUE;
CREATE CONSTRAINT requirement_id IF NOT EXISTS FOR (n:Requirement) REQUIRE n.requirement_id IS UNIQUE;
CREATE CONSTRAINT checklist_id IF NOT EXISTS FOR (n:Checklist) REQUIRE n.check_id IS UNIQUE;
CREATE VECTOR INDEX chunk_embedding IF NOT EXISTS
FOR (n:Chunk) ON (n.embedding)
OPTIONS {indexConfig: {`vector.dimensions`: 1536, `vector.similarity_function`: 'cosine'}};
```
판단은 finding_id, 귀속 관계는 measure_id와 finding_id 쌍으로 멱등 처리한다. 원장의 요건과 피심인 승인 상태는 별도로 검수한다.

## 4. 고정 Cypher와 반환값

서비스는 allowed_status=['verified']만 사용하고 후보 시험에서만 ['pending','verified']를 사용한다. C2·C3의 check_status가 허용 밖이거나 null이면 누락으로 분류하고 표시하지 않는다. C4는 주문 전수 구조화 전까지 확인된 처분 목록으로 표시한다. 아래는 구현용 초안이다. 승인된 메타 목록과 결과를 대조하기 위해 누락 가능성이 있는 연결을 보존한다. 필수 근거가 없는 후보를 그대로 답변으로 전달하지 않는다. 소규모 대상 집합 전체를 조회하고 검증·중복 제거 후 화면에 표시할 수를 제한한다.

### C1 · 사례 비교와 처분 귀속

```cypher
MATCH (d1:Decision {doc_id:$doc_id})-[x1:RAISED]->
      (r:Requirement {requirement_id:$req})
WHERE r.status IN $allowed_status AND x1.status IN $allowed_status
OPTIONAL MATCH (d2:Decision)-[x2:RAISED]->(r)
WHERE d2 <> d1 AND x2.status IN $allowed_status
OPTIONAL MATCH (d2)-[:HAS_OUTCOME]->(m:Measure)
WHERE m.doc_id=d2.doc_id AND m.status IN $allowed_status
OPTIONAL MATCH (m)-[f:FOR_REQUIREMENT]->(r)
WHERE f.finding_id=x2.finding_id AND f.status IN $allowed_status
RETURN DISTINCT d1.doc_id AS source, r.requirement_id AS req,
       x1.finding_id AS source_finding, x1.role AS source_role,
       x1.fact_refs AS source_facts, x1.judgment_refs AS source_judgment,
       d2.doc_id AS other, x2.finding_id AS other_finding,
       x2.role AS other_role, x2.fact_refs AS other_facts,
       x2.judgment_refs AS other_judgment,
       m.measure_id AS mid, m.kind AS kind, m.outcome AS outcome,
       m.amount_krw AS amount, m.amount_scope AS amount_scope,
       m.order_refs AS orders, f.finding_id AS linked_finding,
       f.link_refs AS links
ORDER BY other, other_finding, mid
```

주경로는 **사례 A → 요건 ← 사례 B → 결과**로 실제 관계 3개를 지난다. FOR_REQUIREMENT는 결과가 그 판단에 해당하는지 확인하는 추가 관계다. `finding_id` 비교는 대응 확인용 속성 조건이며 홉으로 세지 않는다.

**반환 행 처리 순서**

1. 두 사건의 사실·판단 구절과 역할을 복원한다. ‘위반’으로 한정한 질문에는 소지 사례를 위반으로 넣지 않는다.
2. `other_finding = linked_finding`이고 두 값이 모두 존재하는 행만 귀속 후보로 둔다. 다른 요건의 결과와 연결 미확인 결과는 제외한다. 한 사건의 일부 결과가 별개라는 이유로 검증된 다른 결과까지 버리지 않는다.
3. 금전 부과는 연결·산정 구절에서 처분 종류 및 대상과 최종액을 확인하고 주문 금액과 원 단위로 대조한다. 예를 들어 879,000천 원은 879,000,000원이다. 기초 산정액·감경 전 금액·다른 과태료를 쓰지 않는다. 금액을 확정할 수 없으면 금액 주장만 보류한다.
4. 미부과는 직접 명시된 구절을 요구한다. 미부과 주문이 따로 없으면 그 구절을 결과 근거에도 쓸 수 있다. 경고·권고는 대상 행위와 결과를 함께 확인한다.
5. 원문 대조를 통과한 행만 `source_finding, other_finding, mid`로 묶고 근거 ID를 합친다. 중복 키에 서로 다른 금액이 있으면 충돌로 분리한다. 화면에서는 같은 결과 ID를 한 번만 표시한다.
6. 검수한 메타의 예상 ID 집합과 조회 결과를 대조한다. 연결 누락과 문서 손상은 따로 기록한다. 전체 건수가 확인되지 않으면 ‘확인된 사례’로만 표시한다.

#### C1 승인 상태별 시험
후보 시험은 allowed_status=['pending','verified']이며 위반과 위반 소지를 모두 포함한다. 판단 ID가 일치하는 결과만 세고 중복 제거한다.

- DEC_001/R06 — 4건. DEC_003_M2, DEC_004_M1, DEC_005_M1, DEC_017_M1
- DEC_001/R11 — 4건. DEC_016_M1, DEC_017_M2, DEC_021_M1, DEC_021_M2
- DEC_016/R11 — 3건. DEC_017_M2, DEC_021_M1, DEC_021_M2
- DEC_021/R11 — 2건. DEC_016_M1, DEC_017_M2

DEC_021_M1 과징금은 세 위반의 합계이고 위반별 금액은 공개본에서 가려져 있다. R11 비교에서는 처분 종류만 보여주고 금액 주장은 보류한다.

모두 pending이면 ['verified']로 네 입력 모두 0건이다. 다른 개체가 verified이고 Measure만 pending이어도 그 결과와 금액을 보여주지 않는다. 기대값이며 Neo4j 실행 결과가 아니다.

### C2 · 사례에서 점검 항목 찾기

```cypher
MATCH (d:Decision {doc_id:$doc_id})-[x:RAISED]->(r:Requirement)
WHERE x.status IN $allowed_status AND r.status IN $allowed_status
OPTIONAL MATCH (r)-[:CHECKED_BY]->(c:Checklist)
OPTIONAL MATCH (c)-[s:SUPPORTED_BY]->(g:Chunk)<-[:HAS_CHUNK]-(a:Guide)
RETURN d.doc_id AS doc_id, x.finding_id AS finding, x.role AS role,
       x.fact_refs AS facts, x.judgment_refs AS judgment,
       r.requirement_id AS req, c.check_id AS chk, c.status AS check_status,
       c.text AS item, c.request_ids AS request_ids,
       collect(DISTINCT CASE WHEN a IS NOT NULL THEN
         [a.doc_id,g.chunk_id,s.span_id] END) AS check_evidence
ORDER BY req, finding, chk
```

주경로는 2홉이다. 사례 판단과 확인 항목의 근거를 복원하고, 요건 근거는 C3의 동일 요건 결과와 대조한다. 예상 확인 항목이 없거나 미검증인 경우는 누락으로 분류한다. 과거 사례의 지적과 일반적인 점검 권고를 구분한다.

### C3 · 쟁점별 안내와 확인 항목

```cypher
MATCH (i:Issue {issue_id:$issue_id})-[:HAS_REQUIREMENT]->(r:Requirement)
WHERE r.status IN $allowed_status
OPTIONAL MATCH (r)-[s:SUPPORTED_BY]->(g:Chunk)<-[:HAS_CHUNK]-(a:Guide)
WITH i,r,collect(DISTINCT CASE WHEN a IS NOT NULL THEN
     [a.doc_id,g.chunk_id,s.span_id] END) AS req_evidence
OPTIONAL MATCH (r)-[:CHECKED_BY]->(c:Checklist)
OPTIONAL MATCH (c)-[t:SUPPORTED_BY]->(h:Chunk)<-[:HAS_CHUNK]-(b:Guide)
RETURN i.issue_id AS issue, r.requirement_id AS req, req_evidence,
       c.check_id AS chk, c.text AS item, c.status AS check_status,
       c.request_ids AS request_ids,
       collect(DISTINCT CASE WHEN b IS NOT NULL THEN
         [b.doc_id,h.chunk_id,t.span_id] END) AS check_evidence
ORDER BY req, chk
```

먼저 요건 근거를 집계한 뒤 항목별 근거를 묶는다. 검증된 요건·항목, 두 종류의 유효 근거를 모두 확보해야 표시한다. 자료 ID는 명칭 사전에서 해석한다. 근거가 없거나 사전에 없는 요청 자료는 사용자에게 의무처럼 제시하지 않는다.

### C4 · 확인된 처분 목록과 연결 여부

```cypher
MATCH (d:Decision {doc_id:$doc_id})-[:HAS_OUTCOME]->(m:Measure)
WHERE m.doc_id=d.doc_id AND m.status IN $allowed_status
OPTIONAL MATCH (m)-[f:FOR_REQUIREMENT]->(r:Requirement)
WHERE f.status IN $allowed_status AND r.status IN $allowed_status
OPTIONAL MATCH (d)-[x:RAISED]->(r)
WHERE x.finding_id=f.finding_id AND x.status IN $allowed_status
RETURN DISTINCT d.doc_id AS doc_id, m.measure_id AS mid,
       m.kind AS kind, m.outcome AS outcome, m.amount_krw AS amount,
       m.amount_scope AS amount_scope, m.order_refs AS orders,
       m.reason_refs AS reasons, r.requirement_id AS req,
       f.finding_id AS linked_finding, f.link_refs AS links,
       x.finding_id AS finding, x.role AS role,
       x.fact_refs AS facts, x.judgment_refs AS judgment
ORDER BY mid, finding
```

주문으로 확인한 사건 결과와 요건 귀속을 나눠 표시한다. C1과 같은 귀속 검증을 적용한다. 연결이 없어도 원문상 사유가 명시된 경우에 한해 해당 구절을 인용할 수 있다. `req=null` 자체로 다른 위반에 대한 처분이라고 추론하지 않는다.

## 5. 검수 원장의 판단 9개

| 판단 | 요건 | 역할 | 사실 근거 | 판단 근거 |
|---|---|---|---|---|
| DEC_001_F01 | R06 | 위반 | F01 | S09 |
| DEC_001_F02 | R11 | 위반 소지 | S12 | S10 |
| DEC_003_F01 | R06 | 위반 | F03 | S14 |
| DEC_004_F01 | R06 | 위반 | F04 | S20 |
| DEC_005_F01 | R06 | 위반 | F05 | S25 |
| DEC_016_F01 | R11 | 위반 소지 | F16, B16 | S33 |
| DEC_017_F01 | R06 | 위반 | F17 | S37 |
| DEC_017_F02 | R11 | 위반 소지 | S41, F17A | S42, S38 |
| DEC_021_F01 | R11 | 위반 | F21 | S44 |

지적한 내용은 다음과 같다.

- DEC_001_F01: 동의·공개·통지 누락
- DEC_001_F02: 프롬프트 학습 활용과 목적 외 이용 소지
- DEC_003_F01: 해외 지급 위탁 관련 동의·기재 누락
- DEC_004_F01: 해외 처리위탁·보관 사실 미공개
- DEC_005_F01: 구매 시 국외이전 별도 동의 누락
- DEC_016_F01: 학습 전 고유식별정보 등 보호조치 부족 소지. 실제 포함은 미입증
- DEC_017_F01: 해외 처리위탁에 대한 공개·통지 누락
- DEC_017_F02: 통화 학습자료 비식별 처리 부족과 사생활 침해 최소화 원칙 위반 소지
- DEC_021_F01: 수집 목적 외로 카카오톡 대화문장을 이루다 학습·운영에 이용

## 6. 결과 15개와 판단 귀속

빈 판단 ID는 그 처분을 R06·R11 비교에서 제외한다는 뜻이다. 별도 사유 구절은 사건 안에서 확인할 수 있다. 과징금 미부과는 금액을 비워 둔다. 시정명령 3건(DEC_003 [398:478], DEC_004 [197:248], DEC_005 [567:699])은 메타 작성 때 pending 후보로 추가하고, 판단 귀속은 원문 대조 후 정한다. DEC_021_M2 시정명령은 공표 표에 제18조제1항 위반과 시정명령이 함께 적혀 있어 판단에 연결한다.

**처분 내용**

| 결과 | 종류 | 상태 | 금액(원) |
|---|---|---|---:|
| DEC_001_M1 | 시정권고 | nonmonetary | — |
| DEC_001_M2 | 개선권고 | nonmonetary | — |
| DEC_003_M1 | 과징금 | imposed | 10,306,000,000 |
| DEC_003_M2 | 과징금 | not_imposed | — |
| DEC_004_M1 | 과징금 | imposed | 879,000,000 |
| DEC_004_M2 | 과태료 | imposed | 17,600,000 |
| DEC_005_M1 | 과징금 | imposed | 1,978,000,000 |
| DEC_005_M2 | 과태료 | imposed | 7,800,000 |
| DEC_016_M1 | 개선권고 | nonmonetary | — |
| DEC_017_M1 | 경고 | nonmonetary | — |
| DEC_017_M2 | 개선권고 | nonmonetary | — |
| DEC_017_M3 | 시정권고 | nonmonetary | — |
| DEC_021_M1 | 과징금 | imposed | 55,500,000 |
| DEC_021_M2 | 시정명령 | nonmonetary | — |
| DEC_021_M3 | 과태료 | imposed | 47,800,000 |

무엇에 대한 처분인지는 다음과 같다. 적지 않은 것은 비금전 처분이다.

- DEC_003_M1: 행태정보 수집·이용
- DEC_003_M2: 국외이전 미부과
- DEC_004_M1: 국외이전 미공개
- DEC_004_M2: 위탁사항 미공개·국내대리인 미지정 합계
- DEC_005_M1: 국외이전 별도 동의 누락
- DEC_005_M2: 국외이전 보호조치
- DEC_017_M3: 접속기록 보관·점검
- DEC_021_M1: 목적 외 이용·아동 법정대리인 동의·민감정보 세 위반 합계
- DEC_021_M3: 파기·동의 방법·아동 동의·유효기간제 위반 합계

DEC_001_M2는 pending 신규 후보다.

**판단과 근거**

| 결과 | 판단 | 주문 | 사유 |
|---|---|---|---|
| DEC_001_M1 | DEC_001_F01 | S13 | S11, L01 |
| DEC_001_M2 | — | 신규 | B01 |
| DEC_003_M1 | — | S15 | S17, S18, S19 |
| DEC_003_M2 | DEC_003_F01 | S16 | S16 |
| DEC_004_M1 | DEC_004_F01 | S24 | S21, S23 |
| DEC_004_M2 | — | S22 | B04 |
| DEC_005_M1 | DEC_005_F01 | S30 | S27, S29 |
| DEC_005_M2 | — | S31 | S32, S26, S28, B05 |
| DEC_016_M1 | DEC_016_F01 | S36, 신규 | S35, S34, L16 |
| DEC_017_M1 | DEC_017_F01 | S39 | S39 |
| DEC_017_M2 | DEC_017_F02 | S40 | S38, L17 |
| DEC_017_M3 | — | S43 | S43 |
| DEC_021_M1 | DEC_021_F01 | S45 | L21 |
| DEC_021_M2 | DEC_021_F01 | N21 | L21A |
| DEC_021_M3 | — | S46 | B21 |

- "신규"는 원문 구절 번호를 새로 만들어야 하는 곳이다. DEC_001_M2는 주문 [407:762], DEC_016_M1은 별지 [16992:18084]다.

## 7. 확인 항목 12개의 근거

| 항목 | 질문 요지 | 요건 근거 | 항목 근거 |
|---|---|---|---|
| CK05_01 | 실제 처리·저장 국가 | G4 | S01, G4 |
| CK05_02 | 해외에서 조회·접근하는 주체 | G4 | G4 |
| CK06_01 | 적용 근거와 전제 사실 | G5 | G5, G8, G9 |
| CK06_02 | 동의·공개·고지한 내용 | G5 | G7, G8, G9 |
| CK07_01 | 이전받는 업체와 역할 | G6 | G7 |
| CK07_02 | 재이전 여부 및 재이전받는 업체 | G6 | G6 |
| CK03_01 | 최초 수집·이용 목적 | G1 | G1 |
| CK03_02 | AI 입력·처리 목적과 차이 | G1 | S02, G1 |
| CK11_01 | 입력의 학습 사용 여부 | G2 | G2, S04 |
| CK11_02 | 학습 제외 설정·계약의 적용 범위 | G2 | G3 |
| CK12_01 | 입력 보관 조건 | G2 | G2, G10 |
| CK12_02 | 서비스 개선 등 재이용 제한 조건 | G2 | S05, G10 |

요청 자료는 요건마다 같다.

| 요건 | 요청 자료 |
|---|---|
| R05 | 데이터 흐름도(ER02), 처리 지역 명세(ER07) |
| R06 | 서비스 약관(ER04), 처리방침·고지문(ER11) |
| R07 | 처리계약(ER05), 하위 처리업체 목록(ER06) |
| R03 | 항목 정의서(ER03), 처리방침(ER11) |
| R11 | AI 학습 정책(ER08), 처리계약(ER05) |
| R12 | 보유·파기 정책(ER10), 처리계약(ER05) |

항목을 해석할 때 지킬 조건은 다음과 같다.

- CK05_01: 처리국은 제공자 계약과 실제 전송 경로로 확인
- CK05_02: 해외 조회 가능성과 실제 접근 주체를 구별
- CK06_01: 별도 동의 외 근거는 전제 사실과 함께 제시
- CK06_02: 계약 이행에 따른 위탁·보관의 공개·통지와 동의 요건을 분리
- CK07_01: 동의 시 고지 항목을 참고해 업체와 역할을 확인
- CK07_02: 직접 수신자와 재이전받는 업체를 분리
- CK03_01: 최초 수집 시 동의·안내 목적 확인
- CK03_02: 기존 목적과 AI 사용 목적 비교
- CK11_01: 실제 학습 사용은 제공업체의 계약 근거가 필요
- CK11_02: 기업용 상품이라도 모든 설정에 일괄 적용 금지
- CK12_01: 보관기간과 파기 시점을 구체적으로 질문
- CK12_02: 학습 제외와 서비스 개선용 재사용 제외를 별도 확인

## 8. 적재·추적 시험

1. doc_id, chunk_id, measure_id, org_id, issue_id, requirement_id, check_id를 각 노드 유형에서 유일하게 유지한다. 판단은 사건 안에서 고유해야 한다. 같은 입력을 두 번 적재해 수량과 참조가 바뀌지 않아야 한다.
2. C1의 R06 네 결과와 R11 네 결과를 candidate 시험에서 각각 확인한 뒤 승인된 ID 집합으로 다시 시험한다. FOR_REQUIREMENT가 없거나 다른 판단이면 해당 결과를 비교에서 제거한다.
3. C2·C3에서 하위 항목 또는 안내 구절을 빼면 누락으로 표시한다. C4에서 판단 미연결 결과는 사유가 명시된 경우에만 설명한다.
4. C1은 실제 Requirement 노드 한 개를 공유한다.

## 9. 원장 확인과 수정 적재본

사전 작업본에는 sources 71행, chunks 783행, spans 67행, findings 8행, measures 11행, checklist 12행이 있다. 모두 JSON 파싱을 확인했다. 원본 원장은 보존하고 수정 적재본은 별도로 작성한다.
sources는 문서 출처·버전·해시, chunks는 사전시험 좌표와 임시 ID, spans는 근거 구절·좌표·해시를 담는다. findings는 판단, measures는 결과와 귀속, checklist는 확인 항목과 근거를 담는다. findings 8건, measures 11건, checklist 12건은 모두 pending이다.
DEC_001_M2는 원본에 없는 신규 후보이므로 적재본에 추가해야 한다. 주문 전체는 DEC_001 [407:762], 사유는 [13358:13437]이다. 기존 B01 [13353:13517]이 사유를 포함하므로 사유에 재사용한다. 주문 전체를 담는 span이 없으면 신규 ID를 부여한다. 원본과 변경분을 구분한다.
실제 청크는 원장과 별도 생성하며 문서 ID·본문 해시·원문 좌표로 근거를 연결한다. 서비스는 승인된 자료만 조회한다. 기존 여섯 원장만으로 누락된 요건·조직의 모든 속성과 승인 상태를 확정할 수 없다.
