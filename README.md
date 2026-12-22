# AI Privacy Navigator

**GraphRAG 기반 AI 서비스 개인정보보호 리스크 검토 지원 시스템**

## 1. 프로젝트 소개

기업이 외부 AI 서비스를 도입하거나 운영할 때 참고할 수 있는 개인정보보호 위반 사례와 관련 근거를 제공하는 질의응답 시스템이다.

벡터 검색은 문서의 의미적 유사성을 기반으로 정보를 검색하지만, 하나의 결정문에 여러 위반 행위와 처분이 포함된 경우 각각의 관계를 정확하게 파악하기 어렵다.

본 프로젝트는 벡터 검색과 지식 그래프를 결합하여 이러한 한계를 보완하고, 검증 가능한 근거에 기반한 답변을 제공하는 것을 목표로 한다. 개별 기업의 위법 여부나 예상 처분 금액은 판단하지 않으며, 개별 사건의 결과를 다른 사건에 그대로 적용하지 않는다.

## 2. 주요 기능

- 개인정보보호 위반 사례 및 관련 근거 검색
- 위반 행위·법 조항·처분 간 관계 탐색
- Multi-hop 기반 연관 사례 검색
- 답변과 출처 간 근거 일치 검증
- 근거 부족 및 충돌 시 재검색·부분 답변·보류
- 입출력 안전성 검사 및 실행 과정 추적

## 3. 시스템 아키텍처

```mermaid
flowchart TB
    I["① 입력 검사 · NeMo"] --> X["`위험·무관
거절`"]
    I --> H["`검사 장애
보류 안내`"]
    I -->|통과| S["② Supervisor"]
    S <--> R["`③ 검색
↓ 최초 검색·전환·보완
검색 방식 선택
벡터
그래프 C1~C4
결합
↑ 근거·경로·상태`"]
    S <--> V["`④ 추론·검증
↓ 근거 확보
주장 구성 → 근거 대조
처분 귀속 · 금액
원문 위치 검증
↑ 주장별 판정·누락`"]
    S <--> G["`⑤ 응답 생성
↓ 확인된 주장과 근거
답변 생성 → 인용 대조
→ NeMo 출력 검사
↑ 검사 결과·실패 사유`"]
    S -->|종료 결정| D["처리 결과"]
    D --> B["`판단 범위 밖
답변 근거 없음
처리 실패
보류 안내`"]
    D --> C["`대상·질문 범위
확인 필요
확인 질문`"]
    D --> F["`검사 통과
전체 또는 부분
답변과 출처`"]
```

Main Supervisor는 서브그래프의 실행 결과에 따라 다음 단계 호출, 재검색 및 종료를 결정한다. Langfuse를 통해 전체 실행 경로와 단계별 결과를 추적한다.

상세 흐름 및 분기 조건: [docs/architecture.md](docs/architecture.md)

## 4. 데이터 구성

| 데이터 | 원문 건수 | 활용 목적 |
|---|---:|---|
| 개인정보보호위원회 결정문 (DEC) | 21 | 위반 사례와 처분 근거 확인 |
| 공식 안내서 (GUIDE) | 2 | 개인정보보호 점검 항목 확인 |
| FAQ | 8 | 개인정보보호 관련 일반 안내 |
| **합계** | **31** | |

원문 31건 전체를 벡터 검색에 사용한다. 이 중 결정문 7건은 지적 사항과 처분의 관계를 지식 그래프에도 연결한다.

## 5. 기술 스택

| 구분 | 기술 |
|---|---|
| LLM / Embedding | OpenAI API |
| Agent Orchestration | LangGraph |
| Vector DB / Knowledge Graph | Neo4j |
| Safety | NeMo Guardrails |
| Observability | Langfuse |
| Evaluation | RAGAS |
| UI | Streamlit |

## 6. 프로젝트 구조

```text
├── README.md
├── PROGRESS.md
├── .gitignore
├── .env.example
├── requirements.txt
├── docs/                  설계 문서, 리포트, images/(도면 5종)
├── data/
│   ├── raw/               원문 31건 (DEC 21 · GUIDE 2 · FAQ 8)
│   ├── sources.jsonl      원문 31건의 출처 · 해시
│   ├── findings.jsonl     지적
│   ├── measures.jsonl     처분
│   ├── checklist.jsonl    확인 항목
│   └── spans.jsonl        원문 위치
├── src/
│   ├── ingest/            청킹 · 벡터 · 그래프 적재
│   ├── retrieval/         벡터 · 그래프 C1~C4 · 결합
│   ├── agent/             Supervisor · 상태 · 추론 · 검증 · 인용 검사
│   ├── generation/        답변 생성
│   ├── guard/             NeMo 입출력 검사
│   └── trace/             Langfuse 기록
├── tests/                 단위 · 통합 · 회귀 테스트
├── eval/
│   ├── questions_dev.jsonl
│   ├── questions_eval.jsonl
│   ├── run_eval.py
│   └── results/
└── app.py                 Streamlit 화면
```

## 7. 실행 방법

### 환경 설정

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

OpenAI API 및 Neo4j 연결 정보를 설정하고 데이터를 적재한 후 애플리케이션을 실행한다.

```bash
streamlit run app.py
```

세부 환경변수, 데이터 적재 명령 및 통합 실행 절차는 구현 및 테스트 완료 후 확정한다.

## 8. 검증 및 평가

동일한 평가 문항을 대상으로 벡터 단독 검색과 GraphRAG 결합 검색의 성능을 비교한다.

| 평가 영역 | 평가 내용 |
|---|---|
| Retrieval | 검색 정확성 및 Multi-hop 탐색 |
| Grounding | 주장과 원문 근거 간 일치성 |
| Reasoning | 위반 행위와 처분 간 관계 정확성 |
| Reliability | 근거 부족·충돌 시 재검색 및 보류 |
| Safety | 정상·위험·무관 질의 대응 |
| Observability | 실패 사례의 수정 전후 실행 경로 비교 |

개발용 6문항과 독립 평가용 24문항을 구분하며, 평가 결과는 `eval/results/`에 기록한다.

## 9. 팀 구성 및 역할

| 담당 | 주요 업무 |
|---|---|
| 송수림 | 프로젝트 기획·설계, Supervisor, 벡터 검색·결합, 근거 검증, RAGAS 평가, 통합 테스트 |
| 백성현 | 지식 그래프·Multi-hop 검색, NeMo Guardrails, Langfuse, Streamlit, 테스트 |

## 10. 문서

| 파일 | 내용 |
|---|---|
| [docs/architecture.md](docs/architecture.md) | 전체 흐름, 검색 방식, 실패 처리, 담당 파일, 고정값 |
| [docs/graph_schema.md](docs/graph_schema.md) | 그래프 노드·관계와 C1~C4 쿼리 |
| [docs/interface_spec.md](docs/interface_spec.md) | 함수 서명과 입출력 타입 |
| [docs/scope_and_schedule.md](docs/scope_and_schedule.md) | 범위, 일정, 단계별 산출물과 완료 기준 |
| [docs/data_collection_guide.md](docs/data_collection_guide.md) | 원문 수집 형식과 doc_id 규칙 |
| [docs/meta_review.md](docs/meta_review.md) | 지적·처분·확인 항목의 원문 대조 결과 |
| [docs/ragas_report.md](docs/ragas_report.md) | RAGAS 비교 평가와 검색 결과 |
| [docs/guardrails.md](docs/guardrails.md) | 입출력 검사 시나리오와 평가 결과 |
| [docs/trajectory.md](docs/trajectory.md) | 실패 사례의 수정 전후 실행 기록 |
| [PROGRESS.md](PROGRESS.md) | 단계별 진행 현황 |
