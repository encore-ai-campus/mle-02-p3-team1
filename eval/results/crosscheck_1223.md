# 평가 질문 교차 검수 (12/23)

대상: `data/evaluation/questions_ev12.jsonl`(EV01~12), `data/evaluation/questions_ev13_24.jsonl`(EV13~24)
도구: `eval/check_questions.py` · 고정본: `eval/questions_eval.jsonl`(24문항, `label_status: fixed`)

## 1. 형식 검사

| 항목 | 결과 |
|---|---|
| 문항 수 | 12 + 12 = 24 |
| ID | EV01~EV24 빠짐·중복 없음 |
| 칸 이름 | 두 파일 10개 칸 동일 |
| 질문 문장 중복 | 없음 |
| 근거 문서 ID | `data/sources.jsonl` 대조 결과는 실행 출력 참고 |

## 2. 내용 대조

| 문항 | 확인 내용 | 결과 |
|---|---|---|
| EV07·EV13·EV15·EV17·EV22 | 금액·처분을 12/22 C1 실제 실행 결과(DEC_003_M2 미부과, DEC_004_M1 879,000,000, DEC_005_M1 1,978,000,000, DEC_017_M1 경고)와 대조 | 일치 |
| EV14·EV23 | 틱톡 10,306,000,000원을 행태정보 처분으로 두 문항이 같게 처리 | 일치 |
| EV06·EV19·EV20 | DEC_016_M1·DEC_017_M2 개선권고, 위반 소지 판단이 서로 같음 | 일치 |
| EV22 | 근거에 DEC_017(경고)이 있으나 gold에 없음 | 목록 제외가 정답이라 의도대로 |
| EV10·EV24 | 근거는 있으나 gold 비어 있음 | 출력 보류·범위 밖 보류 문항이라 의도대로 |

## 3. 구성

| 구분 | 문항 |
|---|---|
| primary(16) | EV01~04, EV06·07·11, EV13~20, EV22 |
| control(5) | EV05·09·10·21·24 |
| diagnostic(3) | EV08·EV23(related), EV12(no_gold) |
| 경로 | graph 13 · vector 6 · none 3 · hybrid 2 |

## 4. 남은 확인

- `docs/architecture.md`의 "RAGAS 대상 13문항(일반·Multi-hop·결합)"과 실제 해당 문항 수가 다름. 일반·Multi-hop·결합 유형은 EV01~04·06·07·11·17·22로 9개. RAGAS 대상 문항을 정할 때 이 차이를 맞춰야 함.
- 유형 표기가 파일마다 다름(EV01~12는 `일반 · 조건 판단`처럼 가운뎃점 앞뒤 띄움, EV13~24는 `처분 귀속·금액`). 유형별 집계 전에 한쪽으로 통일 필요.