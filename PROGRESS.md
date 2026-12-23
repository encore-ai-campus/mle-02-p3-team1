# 진행 현황
AI Privacy Navigator · 1팀 노드플로우 · 발표 12/28

세부 일정과 담당은 `docs/scope_and_schedule.md`를 따른다.

## 할 일
### M1 데이터·평가셋
- [x] M1 결정문 수집 | 12/17
- [x] M1 안내서·법령 수집 | 12/17
- [x] M1 로우데이터 31건 확정(출처·해시·중복) | 12/18
- [x] M1 결정문 메타 작성(지적·처분·확인 항목), 원문 대조 | 12/19
- [x] M1 개발용 질문 6개 | 12/21
- [x] M1 평가용 초안 각 10개 | 12/21
- [x] M1 평가용 각 12개 완성 | 12/22
- [x] M1 평가 질문 교차 검수·고정 | 12/23

### M2 하이브리드 인덱싱
- [x] M2 Neo4j 생성, .env.example 작성 | 12/17
- [x] M2 DB 접속, 임베딩 확인 | 12/18
- [x] M2 31건 청킹·임베딩, 벡터 인덱스 | 12/19
- [x] M2 그래프 노드·관계 적재 | 12/20
- [x] M2 벡터 검색 | 12/20
- [x] M2 적재·벡터 검색 실행 및 기능별 README 작성 | 12/20

### M3 검색 경로·Multi-hop
- [x] M3 설계 문서(아키텍처·그래프 스키마·인터페이스) | 12/17
- [x] M3 그래프 검색 C1~C4·Multi-hop | 12/21
- [x] M3 검색 서브그래프(방식 선택·그래프→벡터 전환·결합) | 12/22

### M4 근거 검증·보류
- [x] M4 추론·검증 서브그래프(주장별 검사·판정) | 12/22
- [x] M4 응답 생성 서브그래프(답변 생성·인용 대조·출력 검사) | 12/22
- [x] M4 성현: 최신 답변 생성 계약·함수 내부 재시도 1회 및 단위 테스트 17개, README 갱신(PR #11) | 12/23

### M5 RAGAS
- [x] M5 성현: 벡터 기준선 구현·12문항 예비 평가·최신 명세 대응 및 README 갱신(PR #12) | 12/23
- [ ] M5 벡터 기준선 공식 평가(최종 24문항 교차 검수·고정 후) | 12/23
- [ ] M5 RAGAS 비교 평가·실패 원인 분석 | 12/24
- [ ] M5 독립 평가 24문항 재실행 | 12/25
- [ ] M5 RAGAS·검색 리포트 | 12/26

### M6 Guardrails
- [x] M6 NeMo Guardrails 입력·출력 검사 구현·개별 테스트 및 README 작성 | 12/22
- [x] M6 성현: Guardrails 평가 기능·단위 테스트 15개, 실제 예비 평가 24/24·장애 진단 2/2 및 README 작성 | 12/21
- [ ] M6 Guardrails 공식 평가(검수된 평가 문항 기준) | 12/24
- [ ] M6 Guardrails 리포트 | 12/26

### M7 Supervisor·Langfuse
- [x] M7 Supervisor·서브그래프 구조 설계, 설계 문서 반영 | 12/21
- [x] M7 Supervisor 연결(서브그래프 호출·보완 검색·종료) | 12/22
- [x] M7 성현: Langfuse 실행 추적 구현·Trace 조회·최신 명세 대응 및 개별 테스트 22개, README 갱신(PR #11) | 12/23
- [ ] M7 Langfuse 실제 Supervisor 연결·단계별 기록 확인 | 12/22
- [ ] M7 trajectory 기록 | 12/24
- [ ] M7 오류 원인 분석·수정 | 12/25
- [ ] M7 trajectory 리포트 | 12/26

### M8 Streamlit·README
- [x] M8 저장소 생성 | 12/17
- [x] M8 .gitignore, 수집 가이드, README | 12/17
- [x] M8 범위·일정 정리 | 12/17
- [x] M8 저장소 재생성 | 12/21
- [x] M8 새 저장소에 문서·데이터 다시 올리기 | 12/22
- [x] M8 성현: Streamlit 화면 구현·최신 명세 대응, 단위 테스트 22개·모의 시연 8개 및 README 갱신(PR #11) | 12/22
- [ ] M8 Streamlit 실제 Supervisor 연동 | 12/23
- [ ] M8 시연 질문 5개 통합 테스트 | 12/23
- [ ] M8 README 확정 | 12/26
- [ ] M8 다른 컴퓨터에서 설치·실행·평가 재현 | 12/26
- [ ] M8 발표 자료, 시연 리허설 | 12/27

## 일지
### 12/23
- 성현: 답변 생성 최신 명세 대응, Supervisor 호출 1회와 생성 함수 내부 재시도 1회 계약 정리. 답변 생성 17개·Langfuse 22개 단위 테스트 통과. Langfuse Trace 조회·민감정보 비노출·로컬 대체 기록, Streamlit 최신 계약 및 UI 테스트 22개·모의 시연 8개 확인. 관련 README 갱신. PR #11 (병합 대기). 평가 질문 24문항 교차 검수·고정(eval/questions_eval.jsonl)
- 성현: 벡터 단독 기준선 최신 명세 대응 및 README 갱신. 기준선 평가 23개와 기존 벡터 검색 10개, 총 33개 단위 테스트 통과. Windows에서 모의 평가 정상 실행, 최종 질문 원장이 없으면 공식 평가가 안전하게 중단되는 동작 확인. PR #12 (병합 대기).
- 성현: 12/21 실제 예비 평가 기록 정리. 벡터 기준선 12문항 중 9문항 검색, 기본 채점 7/7, 검색 오류 0건. Hit@5=100%, MRR@5=0.6190, Recall@5=73.81%, AllGold@5=57.14%. Guardrails 입력·출력 성능 문항 24/24, 장애 진단 2/2, 검사 오류 0건(초안 평가셋 기준). 기존 Langfuse 데모 Trace 조회 성공(Observation 6개). 모두 모듈 또는 예비 평가 기록이며 전체 Supervisor 통합·공식 평가 완료를 뜻하지 않음.
- 기능별 README는 산출물에 추가. Langfuse 최신 경로는 `src/trace/README.md` (PR #11 병합 대기), 기존 호환 경로는 `src/observability/README.md`.
- 남은 작업: PR #11·#12 검토 및 승인 후 병합, 실제 Supervisor와 화면·추적 통합 시험, 평가 질문 교차 검수·고정, 공식 평가 및 리포트 작성.

### 12/22
새 저장소에 README·진행 관리 파일·requirements.txt 등록, 저장소 공개 전환, 설계 문서 보완(Supervisor 분기·근거 검증 규칙), 원문 31건·원장 5종·설계 문서 복원, 기존 구현 코드(적재·검색·생성·Guardrails·Langfuse·Streamlit)와 테스트 복원, C1~C4 그래프 검색 구현과 테스트 추가, 검색 서브그래프(방식 선택·벡터 전환·결합) 구현과 테스트 추가, 추론·검증(근거 맞춤·탈락 사유·참고 구분) 구현과 테스트 추가, 평가 질문 12개(EV13~EV24) 추가, 인용 대조(cite_check)·Supervisor 연결 구현과 테스트 추가

### 12/21
저장소 재생성(같은 이름), Supervisor와 서브그래프 구조로 README·설계 문서 수정, 개발용 질문 6개·평가용 초안 작성(eval/questions_dev.jsonl)

### 12/20
메타데이터 그래프 적재 코드 병합, 벡터 검색 구현·시험 병합

### 12/19
문서 31건 적재 코드 병합

### 12/18
로우데이터 31건 확정, 설계 문서와 범위·일정 문서 병합, 결정문 메타 작성·원문 대조 완료

### 12/17
범위·일정 확정, README 작성, 안내서 원문 추가

### 12/14
결정문·법령 수집, 그래프 스키마·인터페이스 명세 초안 작성

## 팀 규칙
- 브랜치: feat/ fix/ docs/ data/
- 커밋 메시지: feat fix docs data test
- main 직접 커밋: 금지

## 산출물
- README.md
- requirements.txt
- .env.example
- docs/architecture.md
- docs/data_collection_guide.md
- docs/graph_schema.md
- docs/interface_spec.md
- docs/scope_and_schedule.md
- docs/images/ (그림 5개)
- data/raw/ (원문 31건)
- data/checklist.jsonl
- data/evaluation/guardrails_cases.jsonl
- data/evaluation/questions_ev12.jsonl
- data/evaluation/questions_ev13_24.jsonl
- data/findings.jsonl
- data/measures.jsonl
- data/sources.jsonl
- data/spans.jsonl
- eval/questions_dev.jsonl(6)
- eval/questions_eval.jsonl(24)
- src/agent/ (7개)
- src/evaluation/ (4개)
- src/generation/ (3개)
- src/guard/ (5개)
- src/ingest/ (3개)
- src/observability/ (3개)
- src/retrieval/ (4개)
- src/ui/ (4개)
- tests/ (10개)
- src/ingest/README.md
- src/retrieval/README.md
- src/generation/README.md
- src/guard/README.md
- src/observability/README.md
- src/ui/README.md
- src/evaluation/README.md
- src/evaluation/guardrails/README.md
