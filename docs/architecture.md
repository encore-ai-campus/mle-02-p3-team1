# 아키텍처

AI Privacy Navigator의 구성 요소와 처리 흐름을 정한다. 노드·관계·쿼리는 `graph_schema.md`, 함수와 반환 형식은 `interface_spec.md`를 따른다.

## 1. 목적과 범위

외부 AI를 도입하려는 담당자에게 확인할 개인정보 항목과 비슷한 사례의 처분을 공식 원문과 함께 보여 준다. 근거를 찾지 못하면 답하지 않고 보류한다.

| 구분 | 내용 |
|---|---|
| 그래프 쟁점 | 국외이전(ISS_TRANSFER), AI 학습·재이용(ISS_AI) |
| 검색 자료 | 결정문 21건, 안내서 2건(GUIDE_001·004), FAQ 8건 |
| 관계로 연결하는 사례 | DEC_001·003·004·005·016·017·021 |
| 원문 검색만 하는 사례 | 나머지 결정문 14건 |
| 적재하지 않는 자료 | 법령. 원문만 보관 |
| 답하지 않는 것 | 회사의 위법 여부, 예상 과징금, 법령 해석 |

## 2. 데이터 구축

```mermaid
flowchart LR
  RAW["원문 JSON<br/>data/raw"] --> LOCK["로우데이터 확정<br/>건수·해시·중복"]
  LOCK --> CHUNK["청킹·임베딩<br/>800자·겹침 100자"]
  LOCK --> META["판단·처분·확인 항목<br/>원장 작성"]
  META --> CHECK["원문 대조<br/>pending → verified"]
  CHUNK --> DB[("Neo4j<br/>벡터 + 그래프")]
  CHECK --> DB
```

- 벡터와 그래프는 Neo4j 하나에 저장한다.
- 청킹은 원문이 확정되면 시작한다. 원장 작성을 기다리지 않는다.
- 근거는 청크 ID가 아니라 문서 ID와 원문 글자 위치로 저장한다. 청크를 다시 만들어도 근거 위치는 바뀌지 않는다.
- 서비스는 원문 대조를 마친 `verified` 자료만 조회한다.

## 3. 실행 흐름

```mermaid
flowchart TD
  UI["Streamlit 질문"] --> IG{"input_guard"}
  IG -->|차단| REF["거절 안내"]
  IG -->|검사 장애| HOLD["보류 안내"]
  IG -->|허용| SUP["supervisor"]
  SUP -->|대상이 모호함| CLA["확인 질문"]
  SUP -->|지원 범위 밖| HOLD
  SUP -->|검색| RET["retrieve<br/>벡터·그래프·결합"]
  RET --> REA["reason"]
  REA --> VER{"verify"}
  VER -->|부족·재검색 가능| SUP
  VER -->|쓸 수 있는 주장 없음| HOLD
  VER -->|쓸 수 있는 주장 있음| GEN["generate"]
  GEN --> CIT{"cite_check"}
  CIT -->|불일치| HOLD
  CIT -->|일치| OG{"output_guard"}
  OG -->|차단·검사 장애| HOLD
  OG -->|통과| OUT["답변·경로·출처"]
```

| 단계 | 담당 | 파일 |
|---|---|---|
| input_guard | 백성현 | `src/guard/` |
| supervisor | 송수림 | `src/agent/graph.py` |
| retrieve(벡터) | 백성현 | `src/retrieval/vector.py` |
| retrieve(그래프) | 송수림 | `src/retrieval/graph.py` |
| retrieve(결합) | 송수림 | `src/retrieval/merge.py` |
| reason | 송수림 | `src/agent/reason.py` |
| verify | 송수림 | `src/agent/verify.py` |
| generate | 백성현 | `src/generation/` |
| cite_check | 송수림 | `src/agent/cite_check.py` |
| output_guard | 백성현 | `src/guard/` |
| 화면 | 백성현 | `app.py` |
| 적재 | 백성현 | `src/ingest/` |

각 단계가 하는 일은 다음과 같다.

- input_guard: 정상·무관·위험 질문을 구분
- supervisor: 질문 의도를 파악하고 검색 방식과 쿼리를 선택, 재검색 여부 결정
- retrieve(벡터): 질문과 가까운 원문 조각 검색
- retrieve(그래프): 고정 쿼리 C1~C4 실행, 원문 구절 복원
- retrieve(결합): 두 결과를 합치고 중복 제거
- reason: 검색 결과를 사건·판단·처분별 주장으로 정리
- verify: 주장마다 근거를 대조하고 다음 동작 결정
- generate: 검증된 주장만으로 답변 작성
- cite_check: 답변의 금액·대상·표현이 근거와 같은지 대조
- output_guard: 근거 밖 내용과 개인정보 노출 차단
- 화면: 답변·경로·출처·보류 사유 표시
- 적재: 청킹·임베딩·그래프 적재

과제의 세 에이전트는 검색(retrieve), 추론(reason), 검증(verify)이며 supervisor가 조정한다.

## 4. 검색 방식 선택

| 질문 | 방식 | 쿼리 |
|---|---|---|
| 무엇을 확인해야 하나 | hybrid | C3 + 벡터 검색 |
| 같은 지적을 받은 다른 사례의 처분은 | graph | C1 |
| 이 사례를 기준으로 무엇을 점검하나 | graph | C2, 근거는 C3와 대조 |
| 이 사건은 어떤 처분을 받았나 | graph | C4 |
| 그 밖의 내용 설명 | vector | 없음 |
| 판단이 안 되면 | hybrid | 쟁점이 정해지면 C3 |

## 5. 실패 처리

| 상황 | 처리 | 최종 상태 |
|---|---|---|
| 위험하거나 무관한 질문 | 검색하지 않고 거절 | refused |
| 사건이나 대상이 모호함 | 확인 질문 | clarify |
| 예상 과징금 등 범위 밖 | 검색하지 않고 보류 | hold |
| 그래프 오류 또는 0건 | 벡터로 1회 전환하고 화면에 표시 | 결과에 따름 |
| 근거 일부 누락 | 1회 재검색 후 검증된 주장만 답변 | partial, hold |
| 근거끼리 충돌 | 충돌한 주장을 빼고 답변 | partial, hold |
| Neo4j 전체 장애 | 벡터로 전환하지 않음 | hold |
| 답변 생성 실패 | 같은 요청 1회 재시도 | hold |
| 인용 불일치 | 초안을 버리고 고정 문구만 표시 | hold |
| 출력 검사 차단·장애 | 초안을 버리고 고정 문구만 표시 | hold |
| Langfuse 장애 | 단계 기록을 따로 저장하고 계속 | 영향 없음 |

- 근거가 충돌하면 사건과 적용 범위를 먼저 나눠 보고, 그래도 남는 충돌만 뺀다.
- 벡터와 그래프는 같은 DB를 쓰기 때문에 Neo4j가 멈추면 둘 다 실패한다.
- 검색은 최대 2회다. 그래프에서 벡터로 전환하면 재검색 1회를 쓴 것으로 센다.
- 벡터 결과만으로는 처분과 위반을 연결하지 않는다. 연결 근거가 없으면 그 주장은 보류한다.

## 6. 추적과 보안

- Langfuse에는 실행 ID, 단계, 검색 방식, 근거 ID, 건수, 소요 시간, 종료 코드만 남긴다.
- 질문 원문, 문서 본문, 차단된 초안, 비밀키는 남기지 않는다. 자동 수집되는 모델 입출력도 끈다.
- 디버깅할 질문은 평가 문항 ID로 찾는다.
- 비밀값은 `.env`에만 두고, 레포에는 `.env.example`만 올린다.

## 7. 평가 구성

| 대상 | 방법 |
|---|---|
| 비교 | 벡터 단독과 결합 시스템을 같은 조건으로 실행 |
| 문항 | 개발용 6개로 설정을 맞추고, 독립 평가 24개는 실행 전에 고정 |
| RAGAS | 13문항의 Faithfulness, Answer Relevancy |
| 안전 | 정상·무관·위험 질문의 허용·차단과 오탐·누락 |
| 디버깅 | 실제 실패 사례의 수정 전후 trace |

같은 조건은 문서, 청크, 모델, 생성 지시, 검증 방식이 같다는 뜻이다. 13문항은 일반·Multi-hop·Hybrid 질문이다.

## 8. 고정값

| 항목 | 값 |
|---|---|
| 청크 | 최대 800자, 겹침 100자, ID `DEC_001_C001` 형식 |
| 임베딩 | text-embedding-3-small, 1536차원, cosine |
| 벡터 인덱스 | `chunk_embedding` |
| 벡터 검색 개수 | 5 |
| 최소 유사도 | 0.40 |
| 검색 횟수 상한 | 2 |
| 결합 검색 근거 수 | 최대 10 |

최소 유사도는 개발용 문항으로 한 번만 조정하고, 평가를 시작한 뒤에는 고정한다.

## 9. 번호 읽는 법

| 번호 | 뜻 | 예 |
|---|---|---|
| C1~C4 | 고정 쿼리(Cypher) | C1 = 다른 사례의 처분 찾기 |
| DEC | 결정문(Decision) | DEC_004 = 테무 결정문 |
| GUIDE | 안내서(Guide) | GUIDE_004 = 해외사업자 안내서 |
| F | 지적 사항(Finding) | DEC_004_F01 = 국외이전 미공개 |
| M | 처분(Measure) | DEC_004_M1 = 위 지적의 과징금 |
| R | 확인 요건(Requirement) | R06 = 국외이전 근거·고지 |
| CK | 확인 항목(Checklist) | CK06_01 = 적용 근거 확인 |
| ISS | 쟁점(Issue) | ISS_TRANSFER = 국외이전 |
| ER | 업체에 요청할 자료 | ER05 = 처리계약 |
| S20, F04, G5 | 원문 구절 번호 | S20 = 위반 판단 문장 |

S, F, B, L, G 뒤에 숫자만 있으면 원문 구절 번호다. F04는 원문 구절이고, 문서 번호가 붙은 DEC_004_F01은 지적 사항이다.
