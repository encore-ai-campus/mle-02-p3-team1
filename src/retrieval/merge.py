"""③ 검색의 결합. interface_spec 5절, architecture 4.3을 따른다.

merge_results: 같은 회차의 그래프·벡터 결과를 하나로 합친다(C3+벡터 결합 검색).
merge_rounds: 보완 검색 결과를 앞 회차 결과에 붙인다.
"""

from __future__ import annotations

MAX_EVIDENCE = 10
SUCCESS = ("ok", "partial")


def _span_key(item: dict) -> tuple:
    """문서와 원문 시작·끝 위치가 같으면 같은 근거로 본다."""
    return (item.get("doc_id"), item.get("start"), item.get("end"))


def dedupe(items: list[dict]) -> list[dict]:
    """evidence_id가 같거나 문서·구간이 같은 근거를 하나로 합친다.

    먼저 나온 근거를 남기고, 뒤에 나온 근거의 path_ids·chunk_ids만 더한다.
    """
    kept: list[dict] = []
    by_id: dict = {}
    by_span: dict = {}
    for item in items:
        same = by_id.get(item.get("evidence_id")) or by_span.get(_span_key(item))
        if same is None:
            copy = dict(item)
            copy["path_ids"] = list(item.get("path_ids") or [])
            copy["chunk_ids"] = list(item.get("chunk_ids") or [])
            kept.append(copy)
            by_id[copy.get("evidence_id")] = copy
            by_span[_span_key(copy)] = copy
            continue
        for field in ("path_ids", "chunk_ids"):
            for value in item.get(field) or []:
                if value not in same[field]:
                    same[field].append(value)
    return kept


def _status(results: list[dict], evidence: list[dict]) -> str:
    """한쪽만 성공하면 partial, 둘 다 0건이면 empty, 둘 다 실패하면 error."""
    statuses = [r["status"] for r in results]
    if all(s == "error" for s in statuses):
        return "error"
    if not evidence:
        return "empty"
    if all(s == "ok" for s in statuses):
        return "ok"
    return "partial"


def _combine(results: list[dict], mode: str, evidence: list[dict]) -> dict:
    """여러 결과의 칸을 합쳐 SearchResult 하나를 만든다."""
    truncated = len(evidence) > MAX_EVIDENCE or any(r.get("truncated") for r in results)
    errors = [r.get("error_code") for r in results if r.get("error_code")]
    fallbacks = [r.get("fallback") for r in results if r.get("fallback")]
    missing: list[str] = []
    for r in results:
        for m in r.get("missing") or []:
            if m not in missing:
                missing.append(m)
    return {
        "status": _status(results, evidence),
        "mode": mode,
        "template": next((r.get("template") for r in results if r.get("template")), None),
        "rows": [row for r in results for row in r.get("rows") or []],
        "evidence": evidence[:MAX_EVIDENCE],
        "paths": [p for r in results for p in r.get("paths") or []],
        "missing": missing,
        "fallback": fallbacks[-1] if fallbacks else None,
        "error_code": errors[0] if errors else None,
        "truncated": truncated,
        "elapsed_ms": sum(r.get("elapsed_ms") or 0 for r in results),
    }


def merge_results(vector: dict, graph: dict) -> dict:
    """같은 회차의 벡터·그래프 결과를 합친다. 그래프 근거가 앞, 벡터는 유사도순으로 뒤."""
    graph_ev = list(graph.get("evidence") or []) if graph["status"] in SUCCESS else []
    vector_ev = list(vector.get("evidence") or []) if vector["status"] in SUCCESS else []
    vector_ev.sort(key=lambda e: e.get("score") or 0, reverse=True)
    evidence = dedupe(graph_ev + vector_ev)
    return _combine([graph, vector], "hybrid", evidence)


def merge_rounds(previous: dict, new: dict) -> dict:
    """보완 검색 결과를 앞 회차 결과에 붙인다.

    새 결과가 0건이거나 오류면 앞서 확보한 근거를 그대로 쓴다(architecture 4.2).
    앞 근거를 먼저 남기고 새 근거를 뒤에 붙인 뒤 최대 10건으로 자른다.
    """
    if new["status"] not in SUCCESS:
        kept = dict(previous)
        kept["truncated"] = previous.get("truncated", False)
        return kept
    evidence = dedupe(list(previous.get("evidence") or []) + list(new.get("evidence") or []))
    found = {e.get("evidence_id") for e in evidence}
    merged = _combine([previous, new], previous["mode"], evidence)
    # 누락 항목을 최종 근거 기준으로 다시 계산한다(4.3).
    merged["missing"] = [m for m in merged["missing"] if m not in found]
    if previous["status"] in SUCCESS and merged["status"] == "partial" and not merged["missing"]:
        merged["status"] = "ok"
    return merged