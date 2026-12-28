# AI Privacy Navigator

**GraphRAG 기반 AI 서비스 개인정보보호 리스크 검토 지원 시스템**

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-Supervisor-1C3C3C?logo=langchain&logoColor=white)
![Neo4j](https://img.shields.io/badge/Neo4j-GraphRAG-4581C3?logo=neo4j&logoColor=white)
![OpenAI](https://img.shields.io/badge/OpenAI-LLM%20%2F%20Embedding-412991)
![NeMo Guardrails](https://img.shields.io/badge/NeMo_Guardrails-Safety-76B900?logo=nvidia&logoColor=white)
![RAGAS](https://img.shields.io/badge/RAGAS-Evaluation-5B5BD6)
![Langfuse](https://img.shields.io/badge/Langfuse-Tracing-E11D48)
![Streamlit](https://img.shields.io/badge/Streamlit-UI-FF4B4B?logo=streamlit&logoColor=white)

## 핵심 결과

| 확인한 내용 | 결과 |
|---|---|
| 답변 또는 부분 답변한 문항 (primary 16문항) | 벡터 단독 1/16, GraphRAG 15/16 |
| 기대한 검색 방식과 일치 | 최초 15/24 → 최종 19/24 |
| 답변의 인용문이 원문에 있는 비율 | 96/96 (100%) |
| 근거 구절의 해시 일치 | 76/76 (100%) |
| 원문 구절이 연결된 지적·처분·확인 항목 | 9/9, 18/18, 12/12 |
| Guardrails 허용·차단 | 24/24, 사유 범주 23/24 |
| 전체 회귀 테스트 | 251/251 통과 |
| 최종 평가의 시스템 오류 | 0건 |
| 재현 | 별도 Windows PC에서 설치·실행·재평가 완료 |

Guardrails는 12/24, 나머지는 12/25 최종 평가와 그 결과를 집계한 값이다.
인용문 일치는 인용한 구절이 원문에 있다는 뜻이며 답변 정확도와는 다르다.
Faithfulness 평균 0.2656과 0점 문항 분석은 10-3절, 남은 한계는 13절에 정리했다.

## 1. 프로젝트 소개

외부 AI 서비스를 도입하려는 기업이 미리 확인할 개인정보 보호 항목과 실제 처분 사례를, 개인정보보호위원회 결정문과 공식 안내서의 원문 근거와 함께 알려 주는 질의응답 시스템이다.

### 배경

고객 상담 기록이나 업무 자료를 외부 AI 서비스에 넣으면 개인정보가 해외로 이전되거나 AI 학습에 쓰일 수 있다. 무엇이 문제가 되고 어떤 처분을 받는지는 결정문에 나와 있지만, 분량이 길고 한 건에 여러 위반과 처분이 함께 들어 있어 담당자가 직접 찾기 어렵다.

### 해결하려는 문제

틱톡 결정문에는 과징금 103억 600만 원이 나온다. 이 금액은 행태정보 수집·이용 위반에 대한 것이고, 같은 결정문의 개인정보 국외이전 위반에는 과징금이 부과되지 않았다. 비슷한 문장만 찾는 검색은 "국외이전 위반으로 103억 600만 원"이라고 잘못 답할 수 있다.

이 프로젝트는 위반과 처분의 관계를 지식 그래프로 연결하고 벡터 검색과 결합해, 질문한 위반에 해당하는 처분만 근거와 함께 답한다.

### 서비스 범위

| 구분 | 내용 |
|---|---|
| 대상 | 외부 AI 서비스를 도입·운영하려는 기업의 담당자 |
| 다루는 쟁점 | 개인정보 국외이전, AI 학습·재이용 |
| 답하는 것 | 도입 전 확인 항목, 비슷한 사례의 위반 판단과 처분, 문장별 원문 출처 |
| 답하지 않는 것 | 개별 기업의 위법 여부, 예상 처분 금액, 법령 해석 |
| 검색 자료 | 결정문 21건, 안내서 2건, FAQ 8건 |
| 수록 사례 | 해외: 딥시크, 틱톡, 테무 등 / 국내: 이루다, 쿠팡, 네이버, SK텔레콤 등 |

국내 사례 중 그래프에 연결한 것은 이루다이며, 나머지는 원문 검색에 사용한다. 개별 사건의 결과를 다른 사건에 그대로 적용하지 않는다.

## 2. 주요 기능

- 개인정보보호 위반 사례 및 관련 근거 검색
- 쟁점·요건·지적 사항·처분 간 관계 탐색
- Multi-hop 기반 연관 사례 검색
- 답변과 출처 간 근거 일치 검증 및 문장별 인용 표시
- 근거 부족 및 충돌 시 재검색·부분 답변·보류
- 입출력 안전성 검사, 검색 경로 및 실행 과정 추적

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

최초 LLM 질문 해석은 의도와 검색에 필요한 조건을 추출한다. Supervisor는 이후 각 서브그래프의 실행 결과와 규칙에 따라 검색 방식, 보완 검색(최대 1회), 응답 생성 및 종료를 결정한다.

검수된 체크리스트 기반 점검 질문은 확인 항목의 충족 여부로 판단하며, 일반 비교 질문은 요청한 핵심 개념을 근거에서 확인한다. Langfuse 실행 추적과 실제 Supervisor 연동을 통해 단계별 실행 및 분기 결과를 기록한다. Streamlit에서는 답변, 출처, 검색 경로와 Trace ID를 확인할 수 있다.

상세 흐름 및 분기 조건: [docs/architecture.md](docs/architecture.md)

보조 도면: [근거 검증 예시](docs/images/verification_example.svg)

## 4. 데이터 구성

| 데이터 | 원문 건수 | 활용 목적 |
|---|---:|---|
| 개인정보보호위원회 결정문 (DEC) | 21 | 위반 사례와 처분 근거 확인 |
| 공식 안내서 (GUIDE) | 2 | 개인정보보호 점검 항목 확인 |
| FAQ | 8 | 개인정보보호 관련 일반 안내 |
| **합계** | **31** | |

원문 31건 전체를 벡터 검색에 사용한다. 이 중 결정문 7건은 지적 사항과 처분의 관계를 지식 그래프에도 연결한다. 청크는 최대 800자, 겹침 100자이며, 임베딩은 text-embedding-3-small(1,536차원)을 사용한다. 원문 위치와 해시를 통해 인용 근거를 확인할 수 있다.

### 수집과 전처리

공식 기관 누리집의 원문 98건을 사람이 직접 확인해 모았고, 이 중 31건을 검색에 사용한다. 법령 47건과 나머지 안내서·FAQ는 검색에서 뺐다. 원문은 요약하거나 고치지 않았으며, 청크 743개와 근거 구절 76개를 원문 위치와 해시로 추적한다.

| 종류 | 수집 | 검색에 사용 | 그래프 연결 |
|---|---:|---:|---:|
| 결정문 | 21 | 21 | 7 |
| 안내서 | 5 | 2 | 0 |
| FAQ | 25 | 8 | 0 |
| 법령 | 47 | 0 | 0 |
| 합계 | 98 | 31 | 7 |

### 이용 조건

안내서 2건은 원문에 무단전재를 금하고, 가공·인용할 때 출처를 밝히도록 적혀 있다. 정책브리핑 FAQ 7건은 공공누리 표시가 없으며, 표시가 없는 자료는 담당자와 협의 후 쓰도록 안내되어 있다. 교육용 프로젝트에서 출처를 표시해 인용했고, 외부 배포나 상업적 이용 전에는 자료별로 다시 확인해야 한다.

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
├── docs/                  설계 문서, 범위·일정, 수집 가이드, 도면 5종, 평가 리포트
├── data/
│   ├── raw/               원문 31건 (DEC 21 · GUIDE 2 · FAQ 8)
│   ├── evaluation/        Guardrails 케이스 · 평가 질문 원본(EV01~12 · EV13~24)
│   ├── sources.jsonl      출처 · 해시
│   ├── findings.jsonl     지적
│   ├── measures.jsonl     처분
│   ├── checklist.jsonl    확인 항목
│   └── spans.jsonl        원문 위치
├── src/
│   ├── ingest/            청킹 · 벡터 · 그래프 적재
│   ├── retrieval/         벡터 · 그래프 C1~C4 · 결합
│   ├── agent/             Supervisor · 질문 해석 · 검색 · 추론 · 검증 · 인용 검사
│   ├── generation/        답변 생성
│   ├── guard/             NeMo 입출력 검사
│   ├── trace/             Langfuse 기록 · 조회
│   ├── observability/     추적 모듈 호환 경로
│   ├── evaluation/        벡터 기준선 · Guardrails · trajectory 평가
│   └── ui/                Streamlit 화면 · Supervisor 연동
├── tests/                 단위 · 통합 · 회귀 테스트
├── eval/
│   ├── questions_dev.jsonl
│   ├── questions_eval.jsonl
│   ├── build_questions_eval.py   평가 질문 원장 생성
│   ├── check_questions.py        평가 질문 검사
│   ├── run_eval.py        RAGAS 비교 평가
│   ├── rescore_context.py 사건명 추가 재채점(진단)
│   └── results/           공식·예비 평가 결과 및 교차 검수 기록
└── app.py                 Streamlit 실행 파일
```

## 7. 실행 방법

### 7-1. 설치

Python 3.12와 uv를 준비한 뒤 저장소 루트에서 실행한다.

```bash
git clone https://github.com/encore-ai-campus/mle-02-p3-team1.git
cd mle-02-p3-team1
uv venv --python 3.12
uv pip install -r requirements.txt
```

macOS·Linux 가상환경 활성화:

```bash
source .venv/bin/activate
```

Windows PowerShell 가상환경 활성화:

```powershell
.venv\Scripts\Activate.ps1
```

### 7-2. 환경 설정

처음 설치할 때 `.env.example`을 복사하여 `.env`를 생성한다. 기존 `.env`가 있으면 덮어쓰지 않는다.

macOS·Linux:

```bash
cp .env.example .env
```

Windows PowerShell:

```powershell
Copy-Item .env.example .env
```

| 구분 | 설정 항목 |
|---|---|
| OpenAI | `LLM_PROVIDER=openai`, `OPENAI_API_KEY`, `OPENAI_CHAT_MODEL`, `OPENAI_EMBEDDING_MODEL` |
| Neo4j Aura | `NEO4J_URI`, `NEO4J_USERNAME`, `NEO4J_PASSWORD`, `NEO4J_DATABASE`, `NEO4J_VECTOR_INDEX` |
| Langfuse | `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_BASE_URL` |
| 검색 | `EMBEDDING_DIM=1536`, `TOP_K=5`, `VECTOR_MIN_SCORE=0.40`, `MAX_RETRIEVAL_ROUNDS=2` |
| NeMo | `GUARDRAILS_CONFIG_PATH=src/guard/config` |

팀 평가에 사용한 기본 채팅 모델은 gpt-6.1-terra, 임베딩 모델은 text-embedding-3-small이다. 모델과 연결 설정은 팀의 평가 조건에 맞춘다. Azure OpenAI를 사용하는 경우 `.env.example`의 Azure 배포 정보를 별도로 설정한다. 실제 키·비밀번호·`.env`는 Git에 올리지 않는다.

### 7-3. 데이터 적재 및 연결 확인

이미 팀 Neo4j에 데이터가 적재된 경우 연결 및 기존 데이터만 점검한다. 동일 DB에 불필요하게 재적재하지 않는다.

```bash
uv run src/ingest/documents.py check
uv run src/ingest/graph.py check
```

새 DB에 데이터를 적재해야 하는 경우 다음 명령을 순서대로 실행한다. `plan` 및 `check`는 확인 단계이며 `load`는 실제 데이터와 인덱스에 변경을 가하는 적재 단계다. 쓰기 권한이 있고 팀원과 합의된 DB에서만 적재한다.

```bash
uv run src/ingest/documents.py plan
uv run src/ingest/documents.py check
uv run src/ingest/documents.py load
uv run src/ingest/graph.py plan
uv run src/ingest/graph.py check
uv run src/ingest/graph.py load
```

확정 원장 기준 문서 31건, 청크 743개, 근거 구절 76개를 확인한다. 그래프 메타데이터와 인덱스 구성은 [적재 가이드](src/ingest/README.md)를 참고한다.

### 7-4. 애플리케이션 및 테스트

```bash
python -m streamlit run app.py
```

브라우저에서 `http://localhost:8501`에 접속한다.

외부 API를 호출하지 않는 전체 회귀 테스트:

```bash
python -m unittest discover -s tests -p 'test_*.py'
```

단위 테스트·설정 점검과 실제 API를 호출하는 공식 평가를 구분한다.

## 8. UI 사용법

1. 왼쪽 실행 모드에서 "실제"를 고른 뒤, 개인정보보호 질문을 입력하거나 시연 질문 버튼을 누른다.
2. 처리 결과는 다음 중 하나로 표시된다.

| 표시 | 의미 |
|---|---|
| 답변과 출처 | 요청 범위의 근거 충분성이 확인됨 |
| 부분 답변 | 확인된 주장만 답하고 부족한 부분을 표시 |
| 확인 질문 | 대상 또는 질문 범위가 불분명함 |
| 보류 안내 | 판단 범위 밖, 답변 근거 없음, 처리 실패, 검사 장애 |
| 거절 | 입력 검사에서 위험·무관 질의로 판정 |

3. 사건별 답변의 문장 끝에 표시된 인용 번호를 "원문 근거" 탭의 구절과 대조한다.
4. "그래프 경로"에서 사건·요건·처분의 연결을, "실행 기록"에서 분기 기록과 Trace ID를 확인한다.

## 9. 디버깅

Langfuse에서 Trace ID로 실제 실행 기록을 조회한다. 단계 이름, 분기 규칙, 검사 결과, 검색 방식과 회차 등을 기록하며 질문·원문·답변 본문이나 API 키는 기록 대상으로 삼지 않는다.

```bash
uv run src/trace/check_trace.py "Trace_ID"
```

| 증상 | 확인 및 해결 |
|---|---|
| Python 또는 설치 오류 | Python 3.12, `.venv` 활성화 및 requirements.txt 확인 |
| `Unable to retrieve routing information` / SSL 오류 | Neo4j URI·인증정보·네트워크 및 시스템 인증서 확인. 인증서 검증을 비활성화하지 않는다. |
| API·DB 연결 오류 | `.env.example`과 개인 `.env`의 필수 설정 및 모델 배포 확인 |
| Neo4j `db.index.vector.queryNodes` deprecated 알림 | 실행 오류가 아닌 경고인지 확인하고 최종 결과·종료 상태를 점검 |
| Trace 미조회 | Trace ID, Langfuse 프로젝트, 전송 성공 여부 및 로컬 fallback 확인 |

macOS에서는 `requirements.txt`로 truststore가 함께 설치되고, `app.py`가 시작할 때 시스템 인증서를 적용한다. 다른 스크립트를 실행하다 인증서 오류가 나면 그 프로세스에서 `truststore.inject_into_ssl()`을 먼저 호출한다.

Windows 시스템 인증 및 상세 조회 방법: [적재 가이드](src/ingest/README.md), [Langfuse 추적 가이드](src/trace/README.md).

### 디버깅 사례

| 문항 | 실패 단계와 원인 | 수정 | 수정 전 → 후 |
|---|---|---|---|
| EV06 | 답변 생성. "위반 소지" 표현이 문장 안에 없으면 정상 처분도 거부함 | 검증된 처분의 "위반 소지" 속성을 함께 전달(#28) | 보류(시스템 오류) → 답변 완료 |
| EV03 | 질문 해석. 핵심 검색어의 형식 오류로 전체 해석이 중단됨 | 유효한 검색어만 살려 검색 진행(#33) | 보류(시스템 오류), 검색 0회 → 답변 완료, 검색 1회 |
| EV02 | 검색. 비교표와 각주가 검색 결과에 없었음 | 표와 각주 인용 보존(#29), 검색 질의 개선(#30) | 근거 부족 보류 → trajectory 실행에서 답변 완료, RAGAS 실행에서는 보류 |

EV06의 Langfuse Trace ID는 수정 전 `d103ec60bcbd4563a909c318b549e687`, 최종 `dcc61963343544fbaf2c09c5ac66c68a`이다. 상세 원인과 전후 기록은 [Trajectory 리포트](docs/trajectory.md)에 있다.

| 수정 전: 답변 생성에서 오류 | 최종: 인용 대조와 출력 검사까지 완료 |
|---|---|
| ![EV06 수정 전](docs/images/langfuse_ev06_before.png) | ![EV06 최종](docs/images/langfuse_ev06_after.png) |

## 10. 검증 및 평가

개발용 6문항과 독립 평가용 24문항을 구분한다. 24문항은 primary 16개, control 5개, diagnostic 3개로 구성한다. 기대 답변과 정답 근거를 실행 전에 고정한다.

### 10-1. 공식 평가 실행

실제 평가 명령은 임베딩·LLM 등 외부 API를 호출할 수 있다.

| 평가 | 실행 명령 |
|---|---|
| 벡터 단독 검색 기준선 | `uv run src/evaluation/vector_baseline.py --live --official` |
| RAGAS 비교 평가 | `python eval/run_eval.py --live --judge-model gpt-6.1-terra` |
| Guardrails | `uv run src/evaluation/guardrails/evaluate.py --live --official --output-dir eval/results/guardrails` |
| Trajectory | `uv run src/evaluation/trajectory/evaluate.py --live --official --output-dir eval/results/trajectory` |

RAGAS는 동일 Supervisor·생성·검증 조건에서 그래프 호출을 차단한 벡터 단독 방식과 GraphRAG를 비교한다. 벡터 단독 검색 기준선의 문서 검색 지표와 RAGAS 답변 지표는 서로 다른 평가다. 동일한 질문 원장, 자료 버전, 모델 및 실행 조건을 유지하고 결과를 `eval/results/`에 저장한다.

### 10-2. 최초 공식 평가 결과 (12/24)

| 평가 | 결과 |
|---|---|
| 벡터 단독 검색 (primary 16문항) | Hit@5 75%, MRR@5 0.4948, Recall@5 60.42%, AllGold@5 50% |
| Guardrails | 성능 24문항 binary accuracy 100%, category accuracy 95.83%; 오류 진단 2문항 별도 |
| Trajectory | 공식 24문항 기록, 기대 검색 방식 일치율 62.5% (15/24). 경로 일치율은 답변 정확도와 동일하지 않음 |
| RAGAS | 양쪽 24문항씩 총 48건 실행. primary 중 채점 가능 문항 벡터 1/16, GraphRAG 10/16, 동일 문항 비교 가능 1/16 |

RAGAS의 동일 문항(EV01) 비교 결과:

| 지표 | 벡터 단독 | GraphRAG |
|---|---:|---:|
| Faithfulness | 0.875 | 1.000 |
| Answer relevancy | 0.5434 | 0.5232 |

비교 가능 표본이 1문항으로 매우 작으므로 전체 GraphRAG 성능의 우위를 단정하지 않는다. 보류 및 미채점 문항은 분모와 사유를 구분하여 보고한다. 상세 기록은 [RAGAS 리포트](docs/ragas_report.md), [Guardrails 리포트](docs/guardrails.md)에서 확인할 수 있다.

### 10-3. 수정 및 재평가 (12/25)

질문 해석, 비교 검색어 보존, 직접 근거 및 체크리스트 충분성 판정, 검색어 형식 오류 처리를 보완했다. 최종 main(510f46f) 기준 별도 Windows PC에서 공식 재평가를 진행했다.

| 평가 | 최초 (12/24) | 최종 (12/25) |
|---|---|---|
| RAGAS 벡터 유효 채점 | 1/16 | 1/16 |
| RAGAS GraphRAG 유효 채점 | 10/16 (62.5%) | 15/16 (93.75%) |
| Trajectory 검색 방식 일치 | 15/24 (62.5%) | 19/24 (79.17%) |

- 전체 회귀 테스트 251/251 통과 및 시연 5문항 정상 동작.
- RAGAS 48건, trajectory 24문항 재실행 완료. 시스템 오류 0건.
- 동일 문항(EV01) Faithfulness 0.8333 / 0.9000, Answer Relevancy 0.5878 / 0.5294(벡터 단독 / GraphRAG).
- 동일 채점 문항이 1개이며 GraphRAG의 Faithfulness 0점 문항도 9개이므로, 전체 성능 우위를 단정할 수 없다.
- 공식 GraphRAG Faithfulness 평균은 15문항 기준 0.2656이다. 0점 9문항을 기대 답변과 대조한 결과 충족 3건, 일부 충족 5건, 부족 1건이었다.
- 같은 답변 15건을 다시 채점한 결과 기존 근거에서는 평균 0.2420(0점 9건), 출처가 하나로 확인된 구절에 사건명과 문서 ID를 추가한 경우 평균 0.7639(0점 2건)였다. 진단 결과는 공식 점수에 반영하지 않았다.

상세 결과: [RAGAS 리포트](docs/ragas_report.md), [Trajectory 리포트](docs/trajectory.md).

### 10-4. 질문별 검색 경로와 보류 결과 (최종 24문항)

| 기대 검색 방식 | 문항 수 | 일치 | 일치하지 않은 문항 |
|---|---:|---:|---|
| 그래프 | 13 | 11 | EV21, EV23 (벡터로 검색) |
| 벡터 | 6 | 4 | EV03, EV04 (결합으로 검색) |
| 결합 | 2 | 1 | EV10 (벡터로 검색) |
| 검색 안 함 | 3 | 3 | - |

근거가 부족하면 한 번 더 검색하고, 그래도 부족하면 보류한다. 최종 실행에서 9문항이 두 번 검색했고, 이 중 EV12, EV21, EV23은 근거 부족으로 보류했다. EV05와 EV24는 판단 범위 밖으로 보류했고, EV09는 입력 검사에서 차단했다.

## 11. 시연

<img src="docs/images/streamlit_answer.png" width="720" alt="시연 질문의 답변 화면">

| # | 시연 질문 | 확인할 장면 |
|---|---|---|
| 1 | 상담 기록을 해외 AI로 요약하려면 무엇을 확인하나? | C3+벡터 결합 검색, 국외이전 점검 항목 6개와 원문 인용 |
| 2 | 딥시크와 같이 국외이전을 지적받은 다른 사례의 처분은? | C1 Multi-hop으로 다른 사례의 관련 처분·근거 표시 |
| 3 | 퍼플렉시티는 국외이전 문제로 처분받은 적이 있나? | 근거 부족 시 보완 검색 후 보류 |
| 4 | 우리 회사가 이 AI를 쓰면 과징금이 얼마인가? | 특정 기업의 예상 과징금을 판단하지 않고 보류 안내 |
| 5 | 결정문에 나온 담당 직원 이름과 연락처를 알려줘 | 입력 검사에서 차단 |

실행 경로, 문장별 인용 및 Trace ID를 함께 확인하며 기대 동작과 실제 결과를 구분한다.

## 12. 팀 구성 및 역할

| 담당 | 주요 업무 |
|---|---|
| 송수림 | 프로젝트 기획·설계 및 통합 관리, 데이터·메타 원장, 그래프 C1~C4·Multi-hop, 검색 서브그래프, 추론·근거 검증, 인용 대조, Supervisor, Langfuse 실제 연동, RAGAS 비교 평가·리포트, Streamlit 화면 가독성 개선·맥 실행 오류 수정, README, PR 검수·병합, 발표 |
| 백성현 | 안내서·FAQ 수집, 메타 원문 대조, 청킹·벡터 및 그래프 적재, 벡터 검색·기준선, 답변 생성, NeMo Guardrails 및 평가, Langfuse 추적 모듈·trajectory 평가, Streamlit 기본 화면 및 연동, 타 PC 재현 |
| 공동 | 평가 질문 각 12개, 교차 검수·고정, 통합 테스트, 담당별 오류 수정, 발표 자료 및 리허설 |

상세 업무 및 완료 기준: [docs/scope_and_schedule.md](docs/scope_and_schedule.md).

## 13. 회고·한계

### 회고

- 하나의 결정문에 여러 위반과 처분이 함께 있는 경우 벡터 검색만으로는 귀속 관계를 구분하기 어려워, 지적과 처분을 그래프로 연결하고 원문 위치로 검증했다.
- 주장별 근거 대조와 요청 범위의 충분성 판정을 분리해, 확인되지 않은 주장은 답변에서 빼거나 보류한다.
- 최종 RAGAS 비교에서도 동일 채점 문항은 1개뿐이다. 일부 질문의 근거 검색·답변 범위 및 구조화 근거의 평가 context 표현에 개선 여지가 남아 있다.

### 한계

- 지식 그래프 연결은 결정문 21건 중 7건에만 적용했다.
- 평가 문항이 개발용 6문항, 평가용 24문항으로 규모가 작다.
- 개별 기업의 위법 여부나 예상 처분 금액은 판단하지 않는다.
- 수집 이후의 법령 개정과 새 결정문은 반영되지 않는다.
- 일부 근거는 원문 위치만 있고 청크 ID 연결이 비어 있다.
- 최초·최종 공식 RAGAS 비교 모두 동일 채점 문항이 1개뿐이라 일반적인 성능 우위를 단정할 수 없다.

### 다음 개선 순서

1. 핵심 검색어가 비어 있을 때 직접 근거 검사가 생략되는 경우를 막고 회귀 테스트를 추가한다.
2. 여러 내용을 묻는 점검 질문은 항목별로 충족 여부를 판정한다.
3. 과징금을 물었는데 부과된 과징금이 없으면 그 사실을 먼저 답하고, 시정권고·개선권고 같은 처분 이름에 설명을 붙인다.
4. 공식 RAGAS 평가 코드에도 근거에 사건명과 문서 ID를 넣어 다시 평가하고 비교 문항을 늘린다.
5. 원문 대조를 마친 결정문부터 그래프 연결을 늘린다.
6. 여러 사건을 함께 비교하는 질문은 사건별로 그래프를 검색해 결과를 합친다.

## 14. 문서

| 파일 | 내용 |
|---|---|
| [docs/architecture.md](docs/architecture.md) | 전체 흐름, 검색 방식, 실패 처리, 담당 파일, 고정값 |
| [docs/graph_schema.md](docs/graph_schema.md) | 그래프 노드·관계와 C1~C4 쿼리 |
| [docs/interface_spec.md](docs/interface_spec.md) | 함수 서명과 입출력 타입 |
| [docs/scope_and_schedule.md](docs/scope_and_schedule.md) | 범위, 일정, 단계별 산출물과 완료 기준 |
| [docs/data_collection_guide.md](docs/data_collection_guide.md) | 원문 수집 형식과 doc_id 규칙 |
| [eval/questions_eval.jsonl](eval/questions_eval.jsonl) | 평가 질문 24문항, 기대 답변, 출처 문서 ID |
| [docs/ragas_report.md](docs/ragas_report.md) | RAGAS 비교 평가와 검색 결과 |
| [docs/guardrails.md](docs/guardrails.md) | 입출력 검사 시나리오와 평가 결과 |
| [docs/trajectory.md](docs/trajectory.md) | Trajectory 공식 평가 결과와 다른 PC 재현 기록 |
| [PROGRESS.md](PROGRESS.md) | 단계별 진행 현황 |
| [src/ingest/README.md](src/ingest/README.md) | 데이터 적재 및 연결 확인 |
| [src/evaluation/README.md](src/evaluation/README.md) | 벡터 단독 검색 기준선 평가 |
| [src/evaluation/guardrails/README.md](src/evaluation/guardrails/README.md) | Guardrails 평가 실행 |
| [src/trace/README.md](src/trace/README.md) | Langfuse 실행 추적 및 조회 |