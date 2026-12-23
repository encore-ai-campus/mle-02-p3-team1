"""⑤ 응답 생성의 인용 대조.

초안 문장마다 사건·행위·부과 여부·금액·단위·출처를 주장과 근거에 대 본다.
하나라도 어긋나면 passed=False이고, Supervisor는 초안을 버리고 citation_failed로 보류한다.
"""
import re

from src.agent.state import CiteCheckResult, Claim, Draft, Evidence

MONEY = re.compile(r"(\d[\d,]*)\s*(천|백만|억)?\s*원")
UNIT = {"": 1, "천": 1_000, "백만": 1_000_000, "억": 100_000_000}
NOT_IMPOSED = ("부과하지", "미부과", "부과되지")
DOC_ID = re.compile(r"DEC_\d{3}")


def _money(text: str) -> set[int]:
    """문장 속 금액을 원 단위 정수로 모은다. 879,000천 원 = 879,000,000원."""
    compact = text.replace(" ", "")
    found = set()
    for num, unit in MONEY.findall(compact):
        found.add(int(num.replace(",", "")) * UNIT[unit or ""])
    return found


def check_citations(draft: Draft, claims: list[Claim], evidence: list[Evidence]) -> CiteCheckResult:
    """초안이 허용된 주장과 그 근거 밖의 내용을 말하지 않는지 문장마다 확인한다."""
    if not draft or not draft.get("sentences"):
        return {"passed": False, "failures": [{"sentence": -1, "reason": "no_draft"}]}

    by_claim = {c["claim_id"]: c for c in claims}
    by_evidence = {e["evidence_id"]: e for e in evidence}
    failures: list[dict] = []

    for i, sentence in enumerate(draft["sentences"]):
        text = sentence.get("text") or ""
        ids = sentence.get("claim_ids") or []

        # 출처: 문장은 허용된 주장을 하나 이상 가리키고, 그 주장의 근거가 실제로 있어야 한다.
        if not ids:
            failures.append({"sentence": i, "reason": "no_claim"})
            continue
        unknown = [c for c in ids if c not in by_claim]
        if unknown:
            failures.append({"sentence": i, "reason": "unknown_claim:" + ",".join(unknown)})
            continue
        used = [by_claim[c] for c in ids]
        if any(c.get("verdict") != "supported" for c in used):
            failures.append({"sentence": i, "reason": "claim_not_supported"})
            continue
        ev_ids = [e for c in used for e in c.get("evidence_ids") or []]
        missing = [e for e in ev_ids if e not in by_evidence]
        if not ev_ids or missing:
            failures.append({"sentence": i, "reason": "evidence_missing:" + ",".join(missing)})
            continue

        source = " ".join([c.get("text") or "" for c in used] + [by_evidence[e]["quote"] for e in ev_ids])

        # 사건: 문장에 나온 결정문 ID는 주장의 근거 문서여야 한다.
        docs = {by_evidence[e]["doc_id"] for e in ev_ids}
        wrong_doc = set(DOC_ID.findall(text)) - docs
        if wrong_doc:
            failures.append({"sentence": i, "reason": "wrong_doc:" + ",".join(sorted(wrong_doc))})
            continue

        # 금액·단위: 문장 속 금액은 주장이나 근거에 같은 값으로 있어야 한다.
        extra = _money(text) - _money(source)
        if extra:
            failures.append({"sentence": i, "reason": "amount_mismatch"})
            continue

        # 부과 여부: 미부과라고 쓰면 근거에 미부과가 명시돼 있어야 한다.
        if any(w in text for w in NOT_IMPOSED) and not any(w in source for w in NOT_IMPOSED):
            failures.append({"sentence": i, "reason": "not_imposed_unsupported"})
            continue

        # 표현: 위반 소지인 주장을 확정 위반으로 쓰지 않는다.
        if any(c.get("qualification") == "위반 소지" for c in used) and "소지" not in text:
            failures.append({"sentence": i, "reason": "qualification_dropped"})
            continue

    return {"passed": not failures, "failures": failures}