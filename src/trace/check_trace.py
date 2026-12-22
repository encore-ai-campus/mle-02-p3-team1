# /// script
# requires-python = ">=3.10"
# dependencies = ["langfuse==5.2.0", "python-dotenv>=1,<2", "truststore>=0.10,<1; sys_platform == 'win32'"]
# ///
"""실제 원격 저장 또는 로컬 실패 기록을 Trace ID로 조회."""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
if __package__ in (None, ""):
    sys.path.insert(0, str(ROOT))

from src.trace.langfuse_trace import (DEFAULT_TRACE_DIR, FALLBACK_NAME, STAGES, TRACE_NAME,
                                      CODES, RULES, TARGETS, normalize_trace_id)


def display_name(value):
    return value if isinstance(value, str) and value in STAGES | {TRACE_NAME} else "unknown"


def get_observations(client, trace_id):
    end = datetime.now(timezone.utc)
    start = end - timedelta(days=7)
    observations, cursor, seen = [], None, set()
    while True:
        page = client.api.observations.get_many(
            trace_id=trace_id, from_start_time=start, to_start_time=end,
            fields="core,basic", limit=100, cursor=cursor,
        )
        observations.extend(page.data)
        cursor = getattr(page.meta, "cursor", None)
        if not cursor:
            return observations
        if cursor in seen:
            raise RuntimeError("invalid_pagination")
        seen.add(cursor)


def check_remote(trace_id, client=None):
    if normalize_trace_id(trace_id) is None:
        print("Trace ID 형식 오류")
        return 1
    trace_id = normalize_trace_id(trace_id)
    try:
        if client is None:
            from dotenv import load_dotenv
            if sys.platform == "win32":
                import truststore
                truststore.inject_into_ssl()
            load_dotenv(ROOT / ".env")
            from langfuse import get_client
            client = get_client()
        if not client.auth_check():
            print("인증 실패")
            return 1
        print("인증 성공")
        observations = get_observations(client, trace_id)
        print("Trace ID:", trace_id)
        print("Observation 수:", len(observations))
        if not observations:
            print("해당 Trace ID의 실행 기록을 찾을 수 없습니다. 프로젝트·조회 시점 확인 필요")
            return 1
        print("Trace 조회 성공")
        for obs in observations:
            kind = obs.type if isinstance(obs.type, str) and obs.type in {"SPAN", "GENERATION", "EVENT"} else "unknown"
            print(f"- {display_name(obs.name)} ({kind})")
        return 0
    except Exception:
        print("Trace 조회 실패: 인증·연결·API 설정 확인 필요")
        return 1


def _spans(payload):
    for resource in payload.get("resourceSpans", []):
        for scope in resource.get("scopeSpans", []):
            for span in scope.get("spans", []):
                yield span


def check_local(trace_id, trace_dir=DEFAULT_TRACE_DIR):
    trace_id = normalize_trace_id(trace_id)
    if trace_id is None:
        print("Trace ID 형식 오류")
        return 1
    found = []
    try:
        with (Path(trace_dir) / FALLBACK_NAME).open(encoding="utf-8") as file:
            for line in file:
                try:
                    payload = json.loads(line)
                    spans = list(_spans(payload))
                    hits = [s for s in spans if s.get("traceId") == trace_id]
                    if hits:
                        found = hits
                        break
                except (ValueError, TypeError, AttributeError):
                    continue
    except OSError:
        print("로컬 추적 파일 없음 또는 읽기 실패")
        return 1
    if not found:
        print("해당 Trace ID의 로컬 기록 없음")
        return 1
    print("로컬 Trace 조회 성공 (원격 저장 확인 아님)")
    print("Trace ID:", trace_id)
    print("Observation 상당 Span 수:", len(found))
    for span in found:
        name = display_name(span.get("name"))
        attrs = {}
        for item in span.get("attributes", []):
            if not isinstance(item, dict):
                continue
            key = item.get("key")
            if not isinstance(key, str) or not key.startswith("langfuse.observation.metadata."):
                continue
            key = key.rsplit(".", 1)[-1]
            value = item.get("value")
            if not isinstance(value, dict):
                continue
            raw = value.get("stringValue")
            if isinstance(raw, str):
                if (key in {"code", "reason"} and raw in CODES or key == "rule" and raw in RULES
                        or key == "target" and raw in TARGETS):
                    attrs[key] = raw
            elif key in {"round", "attempts"} and value.get("intValue") in {"0", "1", "2"}:
                attrs[key] = value["intValue"]
        details = " ".join(f"{k}={v}" for k, v in attrs.items())
        print(f"- {name}" + (f" | {details}" if details else ""))
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace_id", help="조회할 32자리 16진수 Trace ID")
    parser.add_argument("--local", action="store_true", help="원격 조회 없이 로컬 기록만 확인")
    parser.add_argument("--trace-dir", type=Path, default=DEFAULT_TRACE_DIR)
    args = parser.parse_args()
    if normalize_trace_id(args.trace_id) is None:
        parser.error("Trace ID는 0이 아닌 32자리 16진수여야 합니다.")
    return check_local(args.trace_id, args.trace_dir) if args.local else check_remote(args.trace_id)


if __name__ == "__main__":
    raise SystemExit(main())
