# 교차 검수 끝난 평가 질문 24개를 eval/questions_eval.jsonl 하나로 고정
import json, os, sys

repo = sys.argv[1]
src = ["questions_ev12.jsonl", "questions_ev13_24.jsonl"]
rows = []
for name in src:
    path = os.path.join(repo, "data", "evaluation", name)
    for line in open(path, encoding="utf-8"):
        if line.strip():
            r = json.loads(line)
            r["label_status"] = "fixed"
            rows.append(r)

rows.sort(key=lambda r: int(r["question_id"][2:]))
assert [r["question_id"] for r in rows] == [f"EV{i:02d}" for i in range(1, 25)]

out = os.path.join(repo, "eval", "questions_eval.jsonl")
with open(out, "w", encoding="utf-8") as f:
    for r in rows:
        f.write(json.dumps(r, ensure_ascii=False) + "\n")
print(f"{out} 저장: {len(rows)}문항")