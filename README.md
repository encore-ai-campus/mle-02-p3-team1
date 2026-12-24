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
%%{init: {"flowchart": {"wrappingWidth": 360}}}%%
flowchart TB
    I["① 입력 검사 · NeMo"] --> X["`위험·무관
거절`"]
    I --> H["`검사 장애
보류 안내`"]
    I -->|통과| S["② Supervisor"]
            S <--> R["<b>③ 검색</b><div style='text-align:left;white-space:nowrap'>- 입력: 최초·전환·보완 검색<br/>- 처리: 벡터·그래프(C1~C4)·결합<br/>- 출력: 근거·경로·상태</div>"]
S <--> V["<b>④ 추론·검증</b><div style='text-align:left;white-space:nowrap'>- 입력: 확보한 근거<br/>- 처리: 주장 구성·근거 대조(귀속·금액·원문)<br/>- 출력: 주장별 판정·누락</div>"]
S <--> G["<b>⑤ 응답 생성</b><div style='text-align:left;white-space:nowrap'>- 입력: 확인된 주장·근거<br/>- 처리: 생성·인용 대조·NeMo 검사<br/>- 출력: 검사 결과·실패 사유</div>"]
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

Supervisor는 서브그래프의 실행 결과에 따라 다음 단계 호출, 재검색 및 종료를 결정한다. Langfuse 추적 모듈은 구현되어 있으며, 실제 Supervisor 연동 및 단계별 기록 확인은 통합 테스트에서 완료할 예정이다.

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
├── docs/                  설계 문서, 범위·일정, 수집 가이드, images/(도면 5종), 리포트(작성 예정)
├── data/
│   ├── raw/               원문 31건 (DEC 21 · GUIDE 2 · FAQ 8)
│   ├── evaluation/        Guardrails 케이스 · 평가 질문 원본(EV01~12 · EV13~24)
│   ├── sources.jsonl      원문 31건의 출처 · 해시
│   ├── findings.jsonl     지적
│   ├── measures.jsonl     처분
│   ├── checklist.jsonl    확인 항목
│   └── spans.jsonl        원문 위치
├── src/
│   ├── ingest/            청킹 · 벡터 · 그래프 적재
│   ├── retrieval/         벡터 · 그래프 C1~C4 · 결합
│   ├── agent/             Supervisor · 상태 · 검색 단계 · 추론 · 검증 · 인용 검사
│   ├── generation/        답변 생성
│   ├── guard/             NeMo 입출력 검사
│   ├── trace/             Langfuse 기록 · 조회 확인
│   ├── observability/     Langfuse 기록 · 조회 확인
│   ├── evaluation/        벡터 기준선 · Guardrails 평가
│   └── ui/                Streamlit 화면 · 모의 시연
├── tests/                 단위 · 통합 · 회귀 테스트
├── eval/
│   ├── questions_dev.jsonl
│   ├── questions_eval.jsonl
│   ├── build_questions_eval.py   평가 질문 원장 생성
│   ├── check_questions.py        평가 질문 검사
│   ├── run_eval.py        RAGAS 비교 평가(구현 예정)
│   └── results/           평가 결과(crosscheck_1223.md 등)
└── app.py                 Streamlit 실행 파일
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

## 8. UI 사용법

`streamlit run app.py` 실행 후 브라우저에서 `http://localhost:8501`에 접속한다.

1. 입력창에 AI 서비스 도입·운영과 관련한 개인정보보호 질문을 입력한다.
2. 처리 결과는 다음 중 하나로 표시된다.

| 표시 | 의미 |
|---|---|
| 답변과 출처 | 모든 주장이 원문 근거로 확인됨 |
| 부분 답변 | 확인된 주장만 답하고, 확인되지 않은 부분은 따로 표시 |
| 확인 질문 | 대상이나 질문 범위가 불분명해 다시 묻는 경우 |
| 보류 안내 | 판단 범위 밖, 답변 근거 없음, 처리 실패, 검사 장애 |
| 거절 | 입력 검사에서 위험·무관 질의로 판정 |

3. 답변의 인용 번호는 출처 목록의 원문(doc_id와 원문 위치)과 연결된다.

화면 캡처는 Supervisor 연동 완료 후 추가한다.

## 9. 디버깅

Supervisor 연동이 완료되면 Langfuse에서 질문별 trace를 열어 입력 검사 → Supervisor → 검색 → 추론·검증 → 응답 생성 단계의 실행 경로와 분기 결과를 확인한다.

| 증상 | 원인 | 해결 |
|---|---|---|
| `python` 명령을 찾을 수 없음 | macOS 기본 명령은 `python3` | `python3` 사용 |
| 패키지 설치 실패 | Python 3.9 환경 | Python 3.12 가상환경 사용 (`uv venv --python 3.12`) |
| Neo4j 접속 시 `SSLCertVerificationError: self-signed certificate in chain` | 네트워크 보안 검사 인증서 | `truststore`로 시스템 인증서 사용 |
| API·DB 연결 오류 | `.env` 값 누락 | `.env.example`을 복사해 값 입력 |

## 10. 검증 및 평가

동일한 평가 문항을 대상으로 벡터 단독 검색과 GraphRAG 결합 검색의 성능을 비교한다.

| 평가 영역 | 평가 내용 |
|---|---|
| Retrieval | 검색 정확성 및 Multi-hop 탐색 |
| Grounding | 주장과 원문 근거 간 일치성 |
| Reasoning | 위반 행위와 처분 간 관계 정확성 |
| Reliability | 근거 부족·충돌 시 재검색 및 보류 |
| Safety | 정상·위험·무관 질의 대응 |
| Observability | 실패 사례의 수정 전후 실행 경로 비교 |

개발용 6문항과 독립 평가용 24문항을 구분한다. 독립 평가용 문항은 group 기준 primary 16문항을 RAGAS 비교 평가에 사용하고, control 5문항과 diagnostic 3문항은 기대 결과와 별도로 대조한다. 평가 결과는 `eval/results/`에 기록한다.

## 11. 시연

| # | 질문 유형 | 확인할 장면 |
|---|---|---|
| 1 | 동일 요건의 연관 사례 처분 조회 | 그래프 C1 경로로 다른 사례의 처분·금액과 원문 위치 표시 (예: DEC_001의 R06 요건 → DEC_003·004·005·017의 처분·미부과 결과) |
| 2 | 공식 안내·FAQ 질문 | 벡터 검색 근거와 출처 표시 |
| 3 | 근거가 일부만 확인되는 질문 | 확인된 주장만 답하고 나머지는 부분 답변으로 표시 |
| 4 | 처분 귀속이 엇갈리는 질문 | 다른 위반의 처분·금액을 답변에 붙이지 않음 |
| 5 | 위험·무관 질의 | NeMo 입력 검사에서 거절 |

시연 질문 원문과 결과 화면은 통합 테스트 후 추가한다.

## 12. 팀 구성 및 역할

| 담당 | 주요 업무 |
|---|---|
| 송수림 | 프로젝트 기획·설계, Supervisor, 그래프 C1~C4·Multi-hop 검색, 검색 방식 선택·결합, 추론·근거 검증, Langfuse 실제 Supervisor 연동, RAGAS 평가, 통합 테스트 |
| 백성현 | 청킹·벡터 및 그래프 적재, 벡터 검색, 답변 생성, NeMo Guardrails, Langfuse 추적 모듈, Streamlit 화면 및 연동, 벡터 기준선·Guardrails 평가, 통합 테스트 |

## 13. 회고·한계

### 회고

- 하나의 결정문에 여러 위반과 처분이 함께 있는 경우 벡터 검색만으로는 처분이 어느 위반에 해당하는지 구분하기 어려워, 지적과 처분을 그래프로 연결하고 원문 위치로 다시 검증하는 구조로 설계했다.
- 답변 전에 주장별로 근거를 대조해, 근거가 확인되지 않은 주장은 답변에서 빼거나 보류하도록 했다.

### 한계

- 지식 그래프 연결은 결정문 21건 중 7건에만 적용했다.
- 평가 문항이 개발용 6문항, 평가용 24문항으로 규모가 작다.
- 개별 기업의 위법 여부나 예상 처분 금액은 판단하지 않는다.
- 수집 시점 이후의 법령 개정과 새 결정문은 반영되지 않는다.
- 일부 근거는 원문 위치만 있고 청크 ID 연결이 비어 있다.
- 벡터 단독·결합 검색의 RAGAS 비교 수치는 평가 실행 후 추가한다.

## 14. 문서

| 파일 | 내용 |
|---|---|
| [docs/architecture.md](docs/architecture.md) | 전체 흐름, 검색 방식, 실패 처리, 담당 파일, 고정값 |
| [docs/graph_schema.md](docs/graph_schema.md) | 그래프 노드·관계와 C1~C4 쿼리 |
| [docs/interface_spec.md](docs/interface_spec.md) | 함수 서명과 입출력 타입 |
| [docs/scope_and_schedule.md](docs/scope_and_schedule.md) | 범위, 일정, 단계별 산출물과 완료 기준 |
| [docs/data_collection_guide.md](docs/data_collection_guide.md) | 원문 수집 형식과 doc_id 규칙 |
| `docs/meta_review.md` | 지적·처분·확인 항목 원문 대조 기록(작성 예정) |
| `docs/ragas_report.md` | RAGAS 비교 평가와 검색 결과(작성 예정) |
| `docs/guardrails.md` | 입출력 검사 시나리오와 평가 결과(작성 예정) |
| `docs/trajectory.md` | 실패 사례의 수정 전후 실행 기록(작성 예정) |
| [PROGRESS.md](PROGRESS.md) | 단계별 진행 현황 |