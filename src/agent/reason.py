"""④ 추론: 검색 결과를 확인할 수 있는 작은 주장(Claim)으로 나눈다.

architecture 5.2의 1~3단계, interface_spec 2절 build_claims를 따른다.
주장은 모두 verdict="unchecked"로 만들고, 맞는지는 verify.py가 판정한다.
LLM을 부르지 않고 rows·evidence에 있는 값만으로 만든다.

claim_id 규칙(verify.py가 이 규칙으로 주장 종류를 읽는다)
  {finding_id}:finding   판단 주장(사건에서 이 요건을 위반·위반 소지로 봤다)
  {mid}:outcome          처분 주장(부과·미부과·비금전 처분)
  {mid}:amount           금액 주장(부과액). outcome 주장에 의존한다
  {chk}:check            점검 항목 주장(C2·C3)
  {evidence_id}:general  벡터 근거로 하는 일반 설명
  같은 처분에 값이 둘 이상이면 뒤에 #1, #2를 붙인다(충돌 표시)
"""

from __future__ import annotations

from typing import Optional

from src.agent.state import Claim, SearchResult

OUTCOME_WORDS = {"imposed": "부과", "not_imposed": "미부과", "nonmonetary": "비금전 처분"}


def _ids(value) -> list[str]:
    """None·문자열·목록 어느 것이 와도 근거 ID 목록으로 바꾼다."""
    if not value:
        return []
    if isinstance(value, str):
        return [value]
    return [v for v in value if v]


def _triple_spans(value) -> list[str]:
    """C2·C3의 [doc_id, chunk_id, span_id] 목록에서 span_id만 뽑는다."""
    out = []
    for item in value or []:
        if item and len(item) >= 3 and item[2]:
            out.append(item[2])
    return out


def _uniq(items: list[str]) -> list[str]:
    seen, out = set(), []
    for x in items:
        if x not in seen:
            seen.add(x)
            out.append(x)
    return out


def _claim(claim_id: str, text: str, evidence_ids: list[str], finding_id: Optional[str] = None,
           measure_id: Optional[str] = None, qualification: Optional[str] = None) -> Claim:
    return {
        "claim_id": claim_id,
        "text": text,
        "finding_id": finding_id,
        "measure_id": measure_id,
        "evidence_ids": _uniq(evidence_ids),
        "qualification": qualification if qualification in ("위반", "위반 소지") else None,
        "verdict": "unchecked",
    }


def _measure_rows(rows: list[dict], template: Optional[str]) -> list[dict]:
    """C1·C4 행을 처분 단위로 바꾼다. finding은 C1=other_finding, C4=finding."""
    out = []
    for r in rows:
        if not r.get("mid"):
            continue
        if template == "C1":
            doc, finding, role = r.get("other"), r.get("other_finding"), r.get("other_role")
            judgment = _ids(r.get("other_judgment"))
        else:
            doc, finding, role = r.get("doc_id"), r.get("finding"), r.get("role")
            judgment = _ids(r.get("judgment"))
        out.append({**r, "_doc": doc, "_finding": finding, "_role": role, "_judgment": judgment})
    return out


def _measure_claims(mrows: list[dict]) -> list[Claim]:
    """처분마다 outcome·amount 주장을 만든다. 같은 처분에 값이 갈리면 #번호로 나눠 둔다."""
    claims: list[Claim] = []
    by_mid: dict[str, list[dict]] = {}
    for r in mrows:
        by_mid.setdefault(r["mid"], []).append(r)

    for mid, group in by_mid.items():
        for field in ("outcome", "amount"):
            values = []
            for r in group:
                v = r.get(field)
                if field == "amount" and (v is None or r.get("outcome") != "imposed"):
                    continue
                if v not in [x[0] for x in values]:
                    values.append((v, r))
            for n, (v, r) in enumerate(values, 1):
                suffix = f"#{n}" if len(values) > 1 else ""
                ev = _ids(r.get("orders")) + _ids(r.get("links"))
                if field == "outcome":
                    text = f"{r['_doc']} {mid}: {r.get('kind')} {OUTCOME_WORDS.get(v, v)}"
                    if r.get("amount_scope"):
                        text += f" ({r['amount_scope']})"
                else:
                    text = f"{r['_doc']} {mid}: {r.get('kind')} {v:,}원"
                claims.append(_claim(f"{mid}:{field}{suffix}", text, ev,
                                     finding_id=r.get("linked_finding"), measure_id=mid,
                                     qualification=r.get("_role")))
    return claims


def _finding_claims(mrows: list[dict], rows: list[dict], template: Optional[str]) -> list[Claim]:
    """사건별 판단 주장. 판단 구절(judgment)이 근거다."""
    claims, seen = [], set()
    src = mrows if template in ("C1", "C4") else rows
    for r in src:
        if template == "C1":
            doc, finding, role, judg = r.get("_doc"), r.get("_finding"), r.get("_role"), r.get("_judgment")
        elif template == "C4":
            doc, finding, role, judg = r.get("_doc"), r.get("_finding"), r.get("_role"), r.get("_judgment")
        else:
            doc, finding, role, judg = r.get("doc_id"), r.get("finding"), r.get("role"), _ids(r.get("judgment"))
        if not finding or finding in seen:
            continue
        seen.add(finding)
        text = f"{doc} {finding}: {r.get('req')} {role or ''}".strip()
        claims.append(_claim(f"{finding}:finding", text, judg or [], finding_id=finding, qualification=role))
    return claims


def _check_claims(rows: list[dict], template: Optional[str]) -> list[Claim]:
    """C2·C3 점검 항목 주장. C3는 요건 근거와 항목 근거를 같이 건다."""
    claims, seen = [], set()
    for r in rows:
        chk = r.get("chk")
        if not chk or chk in seen:
            continue
        seen.add(chk)
        ev = _triple_spans(r.get("check_evidence"))
        if template == "C3":
            ev = _triple_spans(r.get("req_evidence")) + ev
        claims.append(_claim(f"{chk}:check", f"{r.get('req')} {chk}: {r.get('item')}", ev,
                             finding_id=r.get("finding")))
    return claims


def _general_claims(result: SearchResult) -> list[Claim]:
    """벡터 근거는 일반 설명 주장으로만 쓴다. 처분 귀속에는 쓰지 않는다."""
    return [_claim(f"{e['evidence_id']}:general", e.get("quote", ""), [e["evidence_id"]])
            for e in result.get("evidence") or [] if e.get("retriever") == "vector"]


def build_claims(question: str, result: Optional[SearchResult]) -> list[Claim]:
    """검색 결과 전체를 받아 후보 주장 목록을 돌려준다(전부 unchecked).

    question은 interface_spec 2절 모양을 맞추려고 받지만 지금은 쓰지 않는다.
    """
    if not result or result.get("status") == "error":
        return []
    rows = result.get("rows") or []
    template = result.get("template")
    claims: list[Claim] = []
    if template in ("C1", "C4"):
        mrows = _measure_rows(rows, template)
        claims += _finding_claims(mrows, rows, template)
        claims += _measure_claims(mrows)
    elif template in ("C2", "C3"):
        if template == "C2":
            claims += _finding_claims([], rows, template)
        claims += _check_claims(rows, template)
    claims += _general_claims(result)
    return claims