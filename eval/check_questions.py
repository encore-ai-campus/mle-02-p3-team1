# 평가 질문 교차 검수용 (레포는 읽기만 함)
import json, sys, glob, os, re
from collections import Counter

repo = sys.argv[1]
files = sorted(glob.glob(os.path.join(repo, "data", "evaluation", "questions*.jsonl")))
src = os.path.join(repo, "data", "sources.jsonl")
doc_ids = set()
if os.path.exists(src):
    for line in open(src, encoding="utf-8"):
        if line.strip():
            doc_ids.add(json.loads(line).get("doc_id"))

rows = []
for f in files:
    for n, line in enumerate(open(f, encoding="utf-8"), 1):
        if not line.strip():
            continue
        try:
            r = json.loads(line)
        except Exception as e:
            print(f"[깨짐] {os.path.basename(f)} {n}행: {e}")
            continue
        r["_file"], r["_line"] = os.path.basename(f), n
        rows.append(r)

print("파일:", [os.path.basename(f) for f in files])
print("문항 수:", Counter(r["_file"] for r in rows))

# 1. 파일별 칸 이름 비교
keys = {}
for r in rows:
    keys.setdefault(r["_file"], set()).update(k for k in r if not k.startswith("_"))
allk = set().union(*keys.values()) if keys else set()
for f, k in keys.items():
    miss = allk - k
    print(f"[칸] {f}: {sorted(k)}" + (f"  ← 다른 파일엔 있는데 없음: {sorted(miss)}" if miss else ""))

# 2. ID 중복·번호 빠짐
idk = next((k for k in ("id", "question_id", "qid") if k in allk), None)
ids = [r.get(idk) for r in rows] if idk else []
for i, c in Counter(ids).items():
    if c > 1:
        print(f"[ID 중복] {i} {c}번")
nums = sorted(int(m.group()) for i in ids if i and (m := re.search(r"\d+", str(i))))
gap = sorted(set(range(1, 25)) - set(nums))
print("[ID 빠진 번호 1~24]", gap or "없음")

# 3. 같은 질문 문장
qk = next((k for k in ("question", "q", "query") if k in allk), None)
if qk:
    for q, c in Counter(r.get(qk, "").strip() for r in rows).items():
        if c > 1:
            print(f"[질문 중복] {q[:40]}")

# 4. 근거 doc_id가 sources.jsonl에 있는지
pat = re.compile(r"\b(?:DEC|GUIDE|FAQ|LAW)_\d{3}\b")
for r in rows:
    text = json.dumps({k: v for k, v in r.items() if k != qk}, ensure_ascii=False)
    for d in sorted(set(pat.findall(text))):
        if doc_ids and d not in doc_ids:
            print(f"[없는 문서] {r.get(idk)} → {d}")

# 5. 유형 분포
tk = next((k for k in ("type", "category", "qtype") if k in allk), None)
if tk:
    print("[유형]", Counter((r["_file"], r.get(tk)) for r in rows))

# 6. 눈으로 볼 목록
print("\n---- 문항 ----")
for r in rows:
    print(f"{r.get(idk)} | {r.get(tk, '')} | {str(r.get(qk, ''))[:70]}")