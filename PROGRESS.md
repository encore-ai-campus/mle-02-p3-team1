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
- [x] M4 최신 답변 생성 인터페이스 반영 및 단위 테스트 | 12/23

### M5 RAGAS
- [x] M5 벡터 기준선 구현 및 예비 평가 | 12/23
- [x] M5 벡터 기준선 공식 평가(최종 24문항 교차 검수·고정 후) | 12/23
- [x] M5 RAGAS 비교 평가·실패 원인 분석 | 12/24
- [x] M5 독립 평가 24문항 재실행 | 12/25
- [x] M5 RAGAS·검색 리포트 | 12/26

### M6 Guardrails
- [x] M6 NeMo Guardrails 입력·출력 검사 구현·개별 테스트 및 README 작성 | 12/22
- [x] M6 Guardrails 평가 기능 구현 및 예비 평가 | 12/21
- [x] M6 Guardrails 공식 평가(검수된 평가 문항 기준) | 12/24
- [x] M6 Guardrails 리포트 | 12/26

### M7 Supervisor·Langfuse
- [x] M7 Supervisor·서브그래프 구조 설계, 설계 문서 반영 | 12/21
- [x] M7 Supervisor 연결(서브그래프 호출·보완 검색·종료) | 12/22
- [x] M7 Langfuse 추적 기능 구현·Trace 조회·단위 테스트 | 12/23
- [x] M7 Langfuse 실제 Supervisor 연결·단계별 기록 확인 | 12/23
- [x] M7 trajectory 기록 | 12/24
- [x] M7 오류 원인 분석·수정 | 12/25
- [x] M7 trajectory 리포트 | 12/26

### M8 Streamlit·README
- [x] M8 저장소 생성 | 12/17
- [x] M8 .gitignore, 수집 가이드, README | 12/17
- [x] M8 범위·일정 정리 | 12/17
- [x] M8 저장소 재생성 | 12/21
- [x] M8 새 저장소에 문서·데이터 다시 올리기 | 12/22
- [x] M8 Streamlit 화면 구현·단위 테스트·모의 시연 | 12/22
- [x] M8 Streamlit 실제 Supervisor 연동 | 12/23
- [x] M8 시연 질문 5개 통합 테스트 | 12/23
- [x] M8 Streamlit 화면 가독성 개선·맥 실행 오류 수정 | 12/26
- [x] M8 README 확정 | 12/26
- [x] M8 다른 컴퓨터에서 설치·실행·평가 재현 | 12/26
- [x] M8 발표 자료, 시연 리허설 | 12/27

## 일지

### 12/28
- 최종 발표 진행.
- README 프로젝트 소개에 배경, 해결하려는 문제, 서비스 범위를 추가하고 기술 태그 추가.

### 12/27
- 그래프 스키마 문서의 제약 이름을 적재 코드와 맞추고, C1 검색 경로 확인 결과와 기대값을 구분.
- RAGAS 0점 9문항의 판정 결과와 사건명 재채점 해석을 보완.
- README의 화면 사용법, 역할, 맥 인증서 안내를 개선된 화면 기준으로 수정.
- 추가 확인 질문 뒤 시연 버튼 표시 오류와 데모 유형 변경 시 이전 답변이 남는 문제 수정, 화면 단위 테스트 27개 통과 확인.
- Guardrails·Trajectory 리포트와 기능별 README 8개의 오래된 표기를 최종 기준으로 정정.
- 12/25 다른 PC 재현 로그를 바탕으로 실행 결과와 재현 범위 반영.
- EV06 수정 전후 Langfuse 실행 기록 화면을 Trajectory 리포트에 추가.
- 답변 생성 README의 해결된 항목과 재현 로그 근거 표기 정정.
- README와 RAGAS 리포트에 최종 결과 요약과 실행 화면 추가.
- 발표 자료와 대본 정리, 시연 영상 녹화 및 리허설.

### 12/26
- 아키텍처·함수 명세·그래프 스키마 문서와 환경 설정 예시를 최종 코드 기준으로 정정.
- 교차 검수 문서의 남은 확인 항목 정리.
- RAGAS 0점 문항 대조와 사건명을 붙인 진단 재채점 결과를 리포트에 반영.
- README에 수집·전처리, 이용 조건, 디버깅 사례, 질문별 검색 경로, 다음 개선 순서 추가.
- Streamlit 화면 가독성 개선, 시연 질문 버튼 추가, 맥 환경의 인증서 문제로 생긴 Neo4j 연결 오류 수정.

### 12/25
- Supervisor 질문 해석에 검수 사건 목록 반영, 비교 검색어 보존 및 직접 근거 부족 판정 보완.
- 체크리스트 기반 점검 질문의 근거 충분성 판정 보완, 시연 1번 정상 답변 복구 및 전체 회귀 테스트 249개 통과.
- 질문 해석 검색어 형식 오류 처리 보완, 전체 회귀 테스트 251개 통과 및 오류 문항 3건 재실행 시 정상 검색 진입 확인.
- 그래프 처분 주장의 위반 소지 검증, 벡터 답변의 비교표·각주 보존, Trace 테스트 반환 계약 수정.
- 다른 PC에서 최신 main 설치 환경 확인, 시연 5문항 및 독립 공식 평가 재실행.
- Trajectory 중간·최종 평가 결과 보존, 검색 방식 불일치 및 시스템 오류 개선 결과 분석, 리포트 확정.
- RAGAS 최종 독립 재평가 결과와 오류·한계 분석 반영, README 설치·실행·평가 안내 확정. 별도 PC 재현 및 최종 평가 결과 대조 확인.

### 12/24
- README에 UI 사용법·디버깅·시연·회고·한계 절 추가, 프로젝트 구조·역할·문서 목록을 main 파일 기준으로 정정.
- Supervisor 실행에 Langfuse 기록 모듈 연결(단계·분기 기록, 실행 Trace ID로 기록 조회).
- 최종 24문항 기준 벡터 단독 검색 공식 평가 수행 및 결과 저장.
- 검수된 평가 문항 기준 Guardrails 공식 평가 수행 및 결과 리포트 작성.
- RAGAS 비교 평가 실행 코드 구현 및 모의 검증(고정 평가 원장 24문항, 벡터 단독·GraphRAG 비교, 채점 데이터 형식 확인).
- Supervisor 최초 LLM 질문 해석·검색 및 근거 충분성 판정 개선, 문장별 인용 번호·공개 분기 기록 반환, 시연 질문 재검증.
- RAGAS 공식 24문항 비교 평가 실행, 채점 오류 복구 및 결과 분석·리포트 작성.

### 12/23
- 평가 질문 24문항 교차 검수·고정 및 평가 질문 원장 작성(`eval/questions_eval.jsonl`).
- 답변 생성 인터페이스 보완 및 모듈 단위 시험.
- 벡터 기준선 및 Guardrails 평가 기능 보완, 기존 예비 평가 기록 정리. 예비 평가 결과는 공식 평가 결과와 구분함.
- Langfuse 추적 및 Streamlit 화면 기능 보완, 모듈 테스트와 모의 시연 수행.
- Supervisor·검색·검증·생성 코드와 설계 문서 대조, 통합 시 발견된 오류 검토.
- 남은 작업: 실제 Supervisor와 화면·추적 연동, 공식 평가, 통합 테스트 및 리포트 작성.

### 12/22
새 저장소에 README·진행 관리 파일·requirements.txt 등록, 저장소 공개 전환, 설계 문서 보완(Supervisor 분기·근거 검증 규칙), 원문 31건·원장 5종·설계 문서 복원, 기존 구현 코드(적재·검색·생성·Guardrails·Langfuse·Streamlit)와 테스트 복원, C1~C4 그래프 검색 구현과 테스트 추가, 검색 서브그래프(방식 선택·벡터 전환·결합) 구현과 테스트 추가, 추론·검증(근거 맞춤·탈락 사유·참고 구분) 구현과 테스트 추가, 평가 질문 12개(EV13~EV24) 추가, 인용 대조(cite_check)·Supervisor 연결 구현과 테스트 추가.

### 12/21
저장소 재생성(같은 이름), Supervisor와 서브그래프 구조로 README·설계 문서 수정, 개발용 질문 6개·평가용 초안 작성(eval/questions_dev.jsonl).

### 12/20
메타데이터 그래프 적재 코드 병합, 벡터 검색 구현·시험 병합.

### 12/19
문서 31건 적재 코드 병합.

### 12/18
로우데이터 31건 확정, 설계 문서와 범위·일정 문서 병합, 결정문 메타 작성·원문 대조 완료.

### 12/17
범위·일정 확정, README 작성, 안내서 원문 추가.

### 12/14
결정문·법령 수집, 그래프 스키마·인터페이스 명세 초안 작성.

## 팀 규칙
- 브랜치: feat/ fix/ docs/ data/
- 커밋 메시지: feat fix docs data test
- main 직접 커밋: 금지

## 산출물
- README.md
- requirements.txt
- .env.example
- .streamlit/config.toml
- docs/architecture.md
- docs/data_collection_guide.md
- docs/graph_schema.md
- docs/interface_spec.md
- docs/scope_and_schedule.md
- RAGAS: docs/ragas_report.md
- docs/images/
- data/raw/
- data/checklist.jsonl
- data/evaluation/guardrails_cases.jsonl
- data/evaluation/questions_ev12.jsonl
- data/evaluation/questions_ev13_24.jsonl
- data/findings.jsonl
- data/measures.jsonl
- data/sources.jsonl
- data/spans.jsonl
- eval/questions_dev.jsonl
- eval/rescore_context.py
- eval/run_eval.py
- 평가 질문: eval/questions_eval.jsonl
- eval/build_questions_eval.py
- eval/check_questions.py
- eval/results/crosscheck_1223.md
- eval/results/guardrails/live/
- eval/results/ragas/diagnostic/
- eval/results/ragas/live/
- eval/results/trajectory/live/
- eval/results/vector_baseline/live/
- src/agent/
- src/evaluation/
- src/generation/
- src/guard/
- src/ingest/
- src/observability/
- src/retrieval/
- src/trace/
- src/ui/
- tests/
- app.py
- src/ingest/README.md
- src/retrieval/README.md
- src/generation/README.md
- src/guard/README.md
- src/observability/README.md
- src/trace/README.md
- src/ui/README.md
- src/evaluation/README.md
- src/evaluation/trajectory/README.md
- src/evaluation/guardrails/README.md
- Guardrails: docs/guardrails.md
- Trajectory: docs/trajectory.md