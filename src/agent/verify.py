"""④ 검증: reason.py가 만든 주장마다 원문·연결로 확인해 판정한다.

architecture 5.2의 4~7단계·5.3, interface_spec 6절을 따른다.
LLM을 부르지 않는다. rows(연결 정보)와 evidence(원문 구절)만 본다.

판정
  supported     근거가 다 있고 연결·금액·미부과 표현이 맞음
  insufficient  근거가 없거나 연결·금액이 확인 안 됨
  conflict      같은 처분에 값이 둘 이상(reason.py가 #1·#2로 나눈 것)
"""

from __future__ import annotations

import re
from typing import Optional

from src.agent.state import Claim, SearchResult, VerificationResult

NOT_IMPOSED_WORDS = ("부과하지", "미부과")
MONEY = re.compile(r"(\d[\d,]*)\s*(천|백만|억)?\s*원")
UNIT = {None: 1, "천": 1_000, "백만": 1_000_000, "억": 100_000_000}


def _kind(claim_id: str) -> str:
    """claim_id 규칙(reason.py)에서 주장 종류를 읽는다. 예: DEC_004_M1:amount → amount"""
    return claim_id.split(":", 1)[1].split("#", 1)[0] if ":" in claim_id else ""


def _base(claim_id: str) -> str:
    return claim_id.split("#", 1)[0]


def _money(text: str) -> set[int]:
    """구절에 적힌 금액을 원 단위로 바꾼다. 879,000천 원 → 879000000"""
    out = set()
    compact = text.replace(" ", "")
    for num, unit in MONEY.findall(compact):
        out.add(int(num.replace(",", "")) * UNIT[unit or None])
    return out


def _row_for(result: SearchResult, mid: str) -> list[dict]:
    return [r for r in result.get("rows") or [] if r.get("mid") == mid]


def _row_finding(result: SearchResult, row: dict) -> Optional[str]:
    """그 행이 말하는 지적 ID. C1은 other_finding, C4는 finding."""
    return row.get("other_finding") if result.get("template") == "C1" else row.get("finding")


def _check(claim: Claim, result: SearchResult, ev: dict[str, dict], related: bool) -> Optional[str]:
    """통과면 None, 탈락이면 이유를 돌려준다."""
    ids = claim["evidence_ids"]
    if not ids:
        return "no_evidence"
    lost = [i for i in ids if i not in ev]
    if lost:
        return "evidence_missing:" + ",".join(lost)
    for i in ids:  # 5단계: 원문 위치가 구절 길이와 맞는지
        e = ev[i]
        if not e.get("quote") or e["end"] - e["start"] != len(e["quote"]):
            return "position_mismatch:" + i

    kind = _kind(claim["claim_id"])
    if kind in ("outcome", "amount"):
        if any(ev[i].get("retriever") != "graph" for i in ids):
            return "vector_only_attribution"  # 6절: 벡터만으로 처분 귀속 금지
        rows = _row_for(result, claim["measure_id"])
        if not rows:
            return "measure_not_in_rows"
        if not related:  # 4단계: 처분이 그 지적에 연결돼 있는지
            if not claim["finding_id"] or not any(
                    r.get("linked_finding") == claim["finding_id"] == _row_finding(result, r) for r in rows):
                return "not_linked"
        row = rows[0]
        quotes = " ".join(ev[i]["quote"] for i in ids)
        if kind == "outcome" and row.get("outcome") == "not_imposed":
            if not any(w in quotes.replace(" ", "") for w in NOT_IMPOSED_WORDS):
                return "not_imposed_not_stated"  # 미부과는 원문 명시가 있어야 함
        if kind == "amount":
            amount = row.get("amount")
            if "합계" in (row.get("amount_scope") or ""):
                return "amount_is_total"  # 여러 위반 합계는 위반별 금액으로 쓰지 않음
            orders = [ev[i]["quote"] for i in _ids(row.get("orders")) if i in ev]
            links = [ev[i]["quote"] for i in _ids(row.get("links")) if i in ev]
            if not any(amount in _money(q) for q in orders):
                return "amount_not_in_order"
            if not related and not any(amount in _money(q) for q in links):
                return "amount_not_in_calculation"
    return None


def _ids(value) -> list[str]:
    if not value:
        return []
    return [value] if isinstance(value, str) else [v for v in value if v]


def _is_related(claim: Claim, result: SearchResult, target_req: Optional[str]) -> bool:
    """같은 결정의 다른 처분인지. C4에서 묻는 요건(target_req)에 안 붙은 처분이면 참고용."""
    if result.get("template") != "C4" or not target_req or not claim.get("measure_id"):
        return False
    rows = _row_for(result, claim["measure_id"])
    return not any(r.get("req") == target_req and r.get("linked_finding") for r in rows)


ISSUE_REQS = {"ISS_TRANSFER": ("R05", "R06", "R07"),
              "ISS_AI": ("R03", "R11", "R12")}


def _scope_reason(claim, result, ev, plan):
    if not plan:
        return None
    intent, doc = plan.get("intent"), plan.get("doc_id")
    kind = _kind(claim["claim_id"])
    if intent in ("case_compare", "case_check", "case_outcome"):
        if kind == "general" or not doc:
            return "case_scope_not_verified"
        if intent == "case_compare":
            if result.get("template") != "C1" or not plan.get("req"):
                return "case_comparison_not_verified"
        elif intent == "case_outcome":
            if kind not in ("finding", "outcome", "amount"):
                return "outside_requested_scope"
            if any(ev[i].get("doc_id") != doc for i in claim["evidence_ids"] if i in ev):
                return "wrong_case"
            if kind == "finding" and plan.get("req") and result.get("rows"):
                if not any(r.get("finding") == claim.get("finding_id") and r.get("req") == plan["req"]
                           for r in result["rows"]):
                    return "outside_requested_requirement"
        elif intent == "case_check":
            if kind not in ("finding", "check") or not (claim.get("finding_id") or "").startswith(doc + "_"):
                return "wrong_case"
    if intent == "guide" and plan.get("issue_id"):
        if kind != "check" or result.get("template") != "C3":
            return "checklist_scope_not_verified"
        cid = claim["claim_id"].split(":", 1)[0]
        if not any(r.get("chk") == cid and r.get("issue") == plan["issue_id"]
                   and (not plan.get("req") or r.get("req") == plan["req"])
                   for r in result.get("rows") or []):
            return "outside_requested_checklist"
    if kind == "general" and set(plan.get("requested_parts") or []) & {"amount", "outcome", "finding"}:
        return "vector_only_attribution"
    return None


def _coverage_missing(plan, allowed, result):
    if not plan:
        return []
    intent = plan.get("intent")
    kinds = {_kind(c["claim_id"]) for c in allowed}
    if intent == "guide" and plan.get("issue_id"):
        reqs = ISSUE_REQS.get(plan["issue_id"], ())
        if plan.get("req"):
            reqs = tuple(r for r in reqs if r == plan["req"])
        expected = [f"CK{req[1:]}_{n:02d}" for req in reqs for n in (1, 2)]
        found = {c["claim_id"].split(":", 1)[0] for c in allowed if _kind(c["claim_id"]) == "check"}
        return [cid for cid in expected if cid not in found] or ([] if found else ["requested:check"])
    parts = set(plan.get("requested_parts") or [])
    if not parts:
        default = {"case_compare": "outcome", "case_outcome": "outcome", "case_check": "check"}.get(intent)
        if default:
            parts.add(default)
    # 원문에 미부과라고 명시된 처분은 숫자 대신 미부과 결과가 답이다.
    if "amount" in parts and "amount" not in kinds:
        mids = {c.get("measure_id") for c in allowed if _kind(c["claim_id"]) == "outcome"}
        rows = [r for r in result.get("rows") or [] if r.get("mid") in mids]
        if rows and all(r.get("outcome") == "not_imposed" for r in rows):
            kinds.add("amount")
    return ["requested:" + p for p in sorted(parts - kinds) if p in ("finding", "outcome", "amount", "check", "general")]


def _focus_missing(plan, allowed, ev):
    if not plan or plan.get('intent') not in ('general', 'guide'):
        return []
    # 검수된 쟁점의 점검 질문은 검색어가 아닌 체크리스트 충족 여부로 판정한다.
    if (plan.get('intent') == 'guide' and plan.get('issue_id') in ISSUE_REQS
            and set(plan.get('requested_parts') or ['check']) == {'check'}):
        return []
    missing = ['requested:focus_terms_unverified'] if plan.get('focus_terms_unverified') else []
    groups = plan.get('focus_terms') or []
    if not groups:
        return missing
    norm = lambda text: re.sub(r'[^\w]', '', (text or '').casefold())
    quotes = [norm(ev[eid].get('quote')) for claim in allowed
              for eid in claim.get('evidence_ids', []) if eid in ev]
    return missing + [f'requested:direct_evidence_{n}' for n, terms in enumerate(groups, 1)
            if not any(norm(term) in quote for term in terms if norm(term) for quote in quotes)]


def verify_claims(question: str, claims: list[Claim], result: Optional[SearchResult],
                  round: int, target_req: Optional[str] = None,
                  plan: Optional[dict] = None) -> VerificationResult:
    """주장 목록을 판정해 VerificationResult를 돌려준다.

    target_req는 interface_spec 2절에 없는 추가 인자다. C4에서 질문한 요건(plan["req"])을
    넘기면 그 요건에 연결 안 된 같은 결정의 처분을 related_claims(참고 문장)로 보낸다.
    """
    result = result or {}
    ev = {e["evidence_id"]: e for e in result.get("evidence") or []}
    judged: list[Claim] = []
    rejected: list[dict] = []
    missing: list[str] = list(result.get("missing") or [])

    # 6단계: 같은 처분·같은 종류에 값이 둘 이상이면 충돌
    counts: dict[str, int] = {}
    for c in claims:
        counts[_base(c["claim_id"])] = counts.get(_base(c["claim_id"]), 0) + 1

    for c in claims:
        c = {**c}
        scope_reason = _scope_reason(c, result, ev, plan)
        if scope_reason:
            rejected.append({"claim_id": c["claim_id"], "reason": scope_reason})
            continue
        related = _is_related(c, result, target_req)
        if counts[_base(c["claim_id"])] > 1:
            c["verdict"], why = "conflict", "conflicting_values"
        else:
            why = _check(c, result, ev, related)
            c["verdict"] = "insufficient" if why else "supported"
        if why:
            rejected.append({"claim_id": c["claim_id"], "reason": why})
            if why.startswith("evidence_missing:"):
                missing += why.split(":", 1)[1].split(",")
        c["_related"] = related
        judged.append(c)

    # 금액은 부과 주장에 의존: 부과 주장이 떨어지면 금액도 뺀다
    ok_outcome = {_base(c["claim_id"]).split(":")[0] for c in judged
                  if _kind(c["claim_id"]) == "outcome" and c["verdict"] == "supported"}
    for c in judged:
        if _kind(c["claim_id"]) == "amount" and c["verdict"] == "supported" and c["measure_id"] not in ok_outcome:
            c["verdict"] = "insufficient"
            rejected.append({"claim_id": c["claim_id"], "reason": "depends_on_outcome"})

    clean = lambda c: {k: v for k, v in c.items() if k != "_related"}
    allowed = [clean(c) for c in judged if c["verdict"] == "supported" and not c["_related"]]
    related_claims = [clean(c) for c in judged if c["verdict"] == "supported" and c["_related"]]
    main = [c for c in judged if not c["_related"]]
    has_conflict = any(c["verdict"] == "conflict" for c in main)
    coverage_missing = _coverage_missing(plan, allowed, result) + _focus_missing(plan, allowed, ev)
    missing += coverage_missing
    for item in coverage_missing:
        cid = item + ":check" if item.startswith("CK") else item
        if not any(r["claim_id"] == cid for r in rejected):
            rejected.append({"claim_id": cid, "reason": "requested_evidence_missing",
                             "text": f"{item} 근거 미확인"})

    # 7단계: 상태와 다음 동작(interface_spec 6절 표)
    if not main:
        status, action = "insufficient", "research" if round < 2 else "hold"
    elif all(c["verdict"] == "supported" for c in main) and not coverage_missing and (not plan or not missing):
        status, action = "sufficient", "answer"
    elif allowed:
        status = "partial"
        action = "research" if round < 2 and missing and not has_conflict else "answer"
    elif has_conflict:
        status, action = "conflict", "hold"
    else:
        status, action = "insufficient", "research" if round < 2 else "hold"

    reason = f"{status}: 통과 {len(allowed)}·참고 {len(related_claims)}·탈락 {len(rejected)}"
    return {
        "status": status,
        "allowed_claims": allowed,
        "related_claims": related_claims,
        "rejected": rejected,
        "missing": list(dict.fromkeys(missing)),
        "next_action": action,
        "reason": reason,
    }