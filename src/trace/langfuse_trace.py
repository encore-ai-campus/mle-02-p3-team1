# /// script
# requires-python = ">=3.10"
# dependencies = ["python-dotenv>=1,<2", "truststore>=0.10,<1; sys_platform == 'win32'"]
# ///
"""요청 단위 Langfuse 추적. 팀 Services.record_event의 연결점과 호환."""
from __future__ import annotations

import base64
import json
import os
import re
import secrets
import ssl
import sys
import time
import uuid
from collections.abc import Mapping
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, HTTPSHandler, HTTPRedirectHandler
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_TRACE_DIR = ROOT / ".local"
FALLBACK_NAME = "langfuse_fallback.jsonl"
TRACE_NAME = "ai-privacy-navigator"
STAGES = frozenset({
    "input_guard", "supervisor", "retrieve.vector", "retrieve.graph",
    "retrieve.merge", "reason", "verify", "generate", "cite_check", "output_guard",
})
MODES = frozenset({"vector", "graph", "hybrid"})
TARGETS = frozenset({"search", "assessment", "response", "__end__"})
RULES = frozenset(f"S{i:02d}" for i in range(1, 14))
CODES = frozenset({
    "ok", "error", "unknown", "empty", "partial", "off_topic", "personal_info",
    "unsafe", "ungrounded", "insufficient_evidence", "conflicting_evidence",
    "answered", "hold", "refused", "clarify", "system_error", "db_unavailable",
    "query_error", "guard_error", "bad_params", "input_blocked", "out_of_scope",
    "ambiguous_target", "multiple_intents", "citation_failed", "output_blocked",
    "sufficient", "insufficient", "conflict", "supported", "unchecked",
    "generation_failed", "initial", "fallback", "supplement", "passed", "blocked",
    "graph→vector",
})
FAILURE_CODES = frozenset({
    "error", "system_error", "db_unavailable", "query_error", "guard_error",
    "bad_params", "generation_failed", "citation_failed",
})
EVIDENCE_ID = re.compile(
    r"(?:DEC|GUIDE|FAQ)_\d{3}_C\d{3,6}|(?:S|F|B|L|G|N)\d{1,4}[A-Z]?",
    re.ASCII,
)
DOC_ID = re.compile(r"(?:DEC|GUIDE|FAQ)_\d{3}", re.ASCII)
QUESTION_ID = re.compile(r"[A-Z][A-Z0-9_-]{0,31}", re.ASCII)
TRACE_ID = re.compile(r"[0-9a-fA-F]{32}", re.ASCII)


def normalize_trace_id(value):
    """허용되는 실제 OTel ID만 사용하고 영 ID/원문은 허용하지 않음."""
    return value.lower() if isinstance(value, str) and TRACE_ID.fullmatch(value) and int(value, 16) else None


def safe_code(value):
    return value if isinstance(value, str) and value in CODES else "unknown"


def _rows(path):
    with path.open(encoding="utf-8-sig") as handle:
        for line in handle:
            if line.strip():
                row = json.loads(line)
                if not isinstance(row, dict):
                    raise ValueError("invalid_ledger")
                yield row


def load_evidence_ids(root=ROOT):
    """확정 출처 원장의 문서 길이 + 800/100 청킹 규칙, spans에서 허용 ID 생성.

    원문/구절 자체는 저장하거나 전송하지 않음. 원장 없거나 잘못되면 ID 기록을 생략.
    """
    try:
        documents = {}
        for row in _rows(Path(root) / "data/sources.jsonl"):
            if row.get("use") not in {"graph", "search"}:
                continue
            doc, length = row["doc_id"], row["text_length"]
            if (not isinstance(doc, str) or not DOC_ID.fullmatch(doc) or doc in documents
                    or type(length) is not int or not 0 < length <= 10_000_000):
                raise ValueError("invalid_source")
            documents[doc] = length
        ids = set()
        for doc, length in documents.items():
            count = 1 + (max(0, length - 800) + 699) // 700
            ids.update(f"{doc}_C{i:03d}" for i in range(1, count + 1))
        # span 원장 누락 시 청크 ID만 기록. 잘못된 행은 span 기록 자체를 하지 않음.
        try:
            spans = set()
            for row in _rows(Path(root) / "data/spans.jsonl"):
                sid = row.get("span_id")
                if row.get("doc_id") not in documents or not isinstance(sid, str) or not EVIDENCE_ID.fullmatch(sid):
                    raise ValueError("invalid_span")
                spans.add(sid)
            ids.update(spans)
        except (OSError, ValueError, TypeError, KeyError):
            pass
        return frozenset(ids)
    except (OSError, ValueError, TypeError, KeyError):
        return frozenset()


def load_question_ids(root=ROOT):
    """평가 원장에 등록된 ID만 기록. 사용자 질문 문자열은 절대 기록하지 않음."""
    ids = set()
    for path in ("eval/questions_dev.jsonl", "eval/questions_eval.jsonl",
                 "data/evaluation/questions_ev12.jsonl", "data/evaluation/guardrails_cases.jsonl"):
        try:
            for row in _rows(Path(root) / path):
                qid = row.get("question_id") or row.get("case_id")
                if isinstance(qid, str) and QUESTION_ID.fullmatch(qid):
                    ids.add(qid)
        except (OSError, ValueError, TypeError):
            continue
    return frozenset(ids)


def _int(value, lower, upper):
    return type(value) is int and lower <= value <= upper


def attribute(key, value):
    if isinstance(value, list):
        encoded = {"arrayValue": {"values": [{"stringValue": item} for item in value]}}
    elif type(value) is int:
        encoded = {"intValue": str(value)}
    else:
        encoded = {"stringValue": str(value)}
    return {"key": key, "value": encoded}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class TraceRecorder:
    """하나의 사용자 실행에 하나의 인스턴스. 이전 step/close 계약도 지원."""

    def __init__(self, fallback_path=None, *, trace_id=None, question_id=None, trace_dir=None):
        self.trace_id = normalize_trace_id(trace_id) or uuid.uuid4().hex
        self.root_id = secrets.token_hex(8)
        self.started = time.time_ns()
        self.clock = time.perf_counter_ns()
        self.spans = []
        self.delivery = None
        self.allowed_evidence_ids = load_evidence_ids()
        self.question_id = question_id if isinstance(question_id, str) and question_id in load_question_ids() else None
        self.fallback_path = Path(fallback_path) if fallback_path is not None else Path(
            trace_dir if trace_dir is not None else DEFAULT_TRACE_DIR
        ) / FALLBACK_NAME

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        self.close("error" if exc_type else "ok")
        return False

    def _span(self, name, span_id, started, elapsed, metadata, parent=None):
        attrs = [attribute("langfuse.trace.name", TRACE_NAME)]
        attrs.extend(attribute(f"langfuse.observation.metadata.{key}", value)
                     for key, value in metadata.items())
        span = {
            "traceId": self.trace_id, "spanId": span_id, "name": name, "kind": 1,
            "startTimeUnixNano": str(started), "endTimeUnixNano": str(started + elapsed),
            "attributes": attrs,
            "status": {"code": 2 if metadata["code"] in FAILURE_CODES else 1},
        }
        if parent:
            span["parentSpanId"] = parent
        return span

    def _metadata(self, event):
        meta = {"code": safe_code(event.get("code", "ok"))}
        mode = event.get("mode")
        if isinstance(mode, str) and mode in MODES:
            meta["mode"] = mode
        for key, maximum in (("round", 2), ("attempts", 2), ("count", 1_000_000),
                             ("elapsed_ms", 86_400_000)):
            value = event.get(key)
            if _int(value, 0, maximum):
                meta[key] = value
        if "reason" in event:
            meta["reason"] = safe_code(event.get("reason"))
        if event.get("fallback") == "graph→vector":
            meta["fallback"] = "graph→vector"
        # Decision에는 rule/target/round/reason만 포함. 임의 문자열은 기록하지 않음.
        rule, target = event.get("rule"), event.get("target")
        if isinstance(rule, str) and rule in RULES and isinstance(target, str) and target in TARGETS:
            meta.update(rule=rule, target=target)
        for name in ("evidence_ids", "accepted_evidence_ids", "rejected_evidence_ids"):
            values = event.get(name)
            if isinstance(values, (list, tuple)):
                meta[name] = list(dict.fromkeys(v for v in values[:500]
                    if isinstance(v, str) and v in self.allowed_evidence_ids))
        return meta

    def _record(self, event, started=None, elapsed=None):
        """실행 단계/Decision을 안전한 하위 Span으로 변환. 예외는 외부로 보내지 않음."""
        try:
            if self.delivery is not None or not isinstance(event, Mapping):
                return False
            if "trace_id" in event and normalize_trace_id(event["trace_id"]) != self.trace_id:
                return False
            stage = event.get("stage")
            if stage is None:  # 명세에 정의된 Decision 그대로 받아도 됨
                if not (isinstance(event.get("rule"), str) and event["rule"] in RULES
                        and isinstance(event.get("target"), str) and event["target"] in TARGETS):
                    return False
                stage = "supervisor"
            if not isinstance(stage, str) or stage not in STAGES:
                return False
            metadata = self._metadata(event)
            if started is None or elapsed is None:
                now = time.time_ns()
                started = max(self.started, now - metadata.get("elapsed_ms", 0) * 1_000_000)
                elapsed = max(0, now - started)
            metadata["event_index"] = len(self.spans) + 1
            self.spans.append(self._span(stage, secrets.token_hex(8), started, elapsed, metadata, self.root_id))
            return True
        except Exception:
            return False

    def record_event(self, event):
        """Services.record_event에 넘기는 콜백. 지원 형식: Decision 또는 단계 이벤트."""
        return self._record(event)

    @contextmanager
    def step(self, stage, mode=None):
        """기존 API 호환: 단계의 실제 시간을 측정하되 추적 오류로 업무를 중단하지 않음."""
        started, clock = time.time_ns(), time.perf_counter_ns()
        result = {"code": "ok"}
        try:
            yield result
        except BaseException:
            result["code"] = "error"
            raise
        finally:
            try:
                elapsed = max(0, time.perf_counter_ns() - clock)
                event = {**result, "stage": stage, "elapsed_ms": elapsed // 1_000_000}
                if mode is not None:
                    event["mode"] = mode
                self._record(event, started, elapsed)
            except Exception:
                pass

    def _payload(self, code, reason=None, rounds=None):
        elapsed = max(0, time.perf_counter_ns() - self.clock)
        metadata = {"code": safe_code(code), "elapsed_ms": elapsed // 1_000_000}
        if reason is not None:
            metadata["reason"] = safe_code(reason)
        if _int(rounds, 0, 2):
            metadata["round"] = rounds
        if self.question_id is not None:
            metadata["question_id"] = self.question_id
        root_span = self._span(TRACE_NAME, self.root_id, self.started, elapsed, metadata)
        return {"resourceSpans": [{"resource": {"attributes": [attribute("service.name", TRACE_NAME)]},
                 "scopeSpans": [{"scope": {"name": TRACE_NAME}, "spans": [root_span, *self.spans]}]}]}

    def _send(self, payload):
        config = {**dotenv_values(ROOT / ".env"), **os.environ}

        public_key = config.get("LANGFUSE_PUBLIC_KEY")
        secret_key = config.get("LANGFUSE_SECRET_KEY")
        base_url = (
            config.get("LANGFUSE_BASE_URL")
            or config.get("LANGFUSE_HOST")
        )

        if not all((public_key, secret_key, base_url)):
            raise RuntimeError("Missing Langfuse configuration")

        url = urlsplit(base_url)

        if (
            url.scheme != "https"
            or not url.hostname
            or url.username
            or url.password
            or url.query
            or url.fragment
        ):
            raise ValueError("Invalid Langfuse HTTPS URL")

        endpoint = base_url.rstrip("/") + "/api/public/otel/v1/traces"

        auth = base64.b64encode(
            f"{public_key}:{secret_key}".encode()
        ).decode()

        request = Request(
            endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Basic {auth}",
                "x-langfuse-ingestion-version": "4",
            },
            method="POST",
        )

        if sys.platform == "win32":
            import truststore
            context = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        else:
            context = ssl.create_default_context()

        opener = build_opener(
            HTTPSHandler(context=context),
            NoRedirect(),
        )

        with opener.open(request, timeout=5) as response:
            body = json.loads(response.read() or b"{}")

            rejected = body.get(
                "partialSuccess", {}
            ).get("rejectedSpans", 0)

            if int(rejected):
                raise RuntimeError("Some spans were rejected")

    def close(self, code="ok", *, reason=None, rounds=None, local_only=False):
        """한 번만 전송. 네트워크/파일 오류 모두 응답에 영향을 주지 않음."""
        if self.delivery is not None:
            return self.delivery
        try:
            payload = self._payload(code, reason, rounds)
        except Exception:
            self.delivery = "lost"
            return self.delivery
        if not local_only:
            try:
                self._send(payload)
                self.delivery = "langfuse"
                return self.delivery
            except Exception:
                pass
        try:
            self.fallback_path.parent.mkdir(parents=True, exist_ok=True)
            with self.fallback_path.open("a", encoding="utf-8") as file:
                file.write(json.dumps(payload, ensure_ascii=False) + "\n")
            self.delivery = "local"
        except Exception:
            self.delivery = "lost"
        return self.delivery


def disable_automatic_tracing():
    """앱 초기화 시 (모델 SDK 생성 전) 호출. 자동 입출력 추적 비활성화."""
    os.environ["LANGSMITH_TRACING"] = "false"
    os.environ["LANGCHAIN_TRACING_V2"] = "false"


def demo(*, local=False, trace_dir=None):
    """모의 단계와 Decision을 기록. 검색/LLM 호출 없음."""
    trace = TraceRecorder(trace_dir=trace_dir, question_id="EV01")
    with trace:
        trace.record_event({"stage": "input_guard", "code": "ok", "elapsed_ms": 1})
        trace.record_event({"rule": "S03", "target": "search", "reason": "initial", "round": 0})
        trace.record_event({"stage": "retrieve.graph", "mode": "graph", "round": 1, "code": "partial",
                            "evidence_ids": ["S20", "S23"], "count": 2, "elapsed_ms": 2})
        trace.record_event({"rule": "S04", "target": "assessment", "reason": "partial", "round": 1})
        trace.record_event({"stage": "reason", "round": 1, "code": "ok"})
        trace.record_event({"stage": "verify", "round": 1, "code": "partial",
                            "accepted_evidence_ids": ["S20"], "rejected_evidence_ids": ["S23"]})
        trace.record_event({"rule": "S12", "target": "search", "reason": "supplement", "round": 1})
        trace.record_event({"stage": "retrieve.vector", "mode": "vector", "round": 2, "code": "ok",
                            "evidence_ids": ["DEC_004_C020"], "count": 1, "elapsed_ms": 2})
        trace.record_event({"stage": "retrieve.merge", "mode": "hybrid", "round": 2,
                            "code": "ok", "evidence_ids": ["S20", "S23", "DEC_004_C020"]})
        trace.record_event({"rule": "S04", "target": "assessment", "reason": "ok", "round": 2})
        trace.record_event({"stage": "reason", "round": 2, "code": "ok"})
        trace.record_event({"stage": "verify", "round": 2, "code": "sufficient",
                            "accepted_evidence_ids": ["S20", "S23", "DEC_004_C020"]})
        trace.record_event({"rule": "S10", "target": "response", "reason": "sufficient", "round": 2})
        trace.record_event({"stage": "generate", "attempts": 1, "code": "ok"})
        trace.record_event({"stage": "cite_check", "code": "ok"})
        trace.record_event({"stage": "output_guard", "code": "ok"})
        trace.record_event({"rule": "S13", "target": "__end__", "reason": "answered", "round": 2})
        trace.close("answered", rounds=2, local_only=local)
    return {"trace_id": trace.trace_id, "stage_count": len(trace.spans), "delivery": trace.delivery}


def run_tests():
    import unittest
    suite = unittest.defaultTestLoader.discover(str(ROOT / "tests"), pattern="test_trace.py")
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--demo", action="store_true", help="모의 실행 기록을 실제 Langfuse로 전송")
    group.add_argument("--local-demo", action="store_true", help="모의 실행 기록을 로컬 파일에만 저장")
    group.add_argument("--test", action="store_true", help="외부 호출 없는 단위 테스트")
    parser.add_argument("--trace-dir", type=Path)
    args = parser.parse_args()
    if args.test:
        return run_tests()
    value = demo(local=args.local_demo, trace_dir=args.trace_dir)
    print(json.dumps(value, indent=2))
    return int(value["delivery"] == "lost")


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    raise SystemExit(main())
