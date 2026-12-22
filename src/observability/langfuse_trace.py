
# /// script
# requires-python = ">=3.10"
# dependencies = [
#     "python-dotenv>=1,<2",
#     "truststore>=0.10,<1; sys_platform == 'win32'",
# ]
# ///

"""Privacy-safe execution tracing for AI Privacy Navigator."""

import base64
import json
import os
import re
import secrets
import ssl
import sys
import time
import uuid

from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import (
    Request, build_opener, HTTPSHandler, HTTPRedirectHandler
)

from dotenv import dotenv_values


ROOT = Path(__file__).resolve().parents[2]

STAGES = {
    "input_guard", "supervisor",
    "retrieve.vector", "retrieve.graph", "retrieve.merge",
    "reason", "verify", "generate",
    "cite_check", "output_guard",
}

MODES = {"vector", "graph", "hybrid"}

CODES = {
    "ok", "error", "unknown", "empty", "partial",
    "off_topic", "personal_info", "unsafe",
    "ungrounded", "insufficient_evidence",
    "conflicting_evidence", "answered", "hold",
    "refused", "clarify", "system_error",
    "db_unavailable", "query_error", "guard_error",
}

EVIDENCE_ID = re.compile(
    r"(?:DEC|GUIDE|FAQ)_\d{3}_C\d{3,6}"
    r"|(?:S|F|B|L|G)\d{1,4}",
    re.ASCII,
)


def safe_code(value):
    return value if isinstance(value, str) and value in CODES else "unknown"


def attribute(key, value):
    if isinstance(value, list):
        encoded = {
            "arrayValue": {
                "values": [{"stringValue": item} for item in value]
            }
        }
    elif isinstance(value, int):
        encoded = {"intValue": str(value)}
    else:
        encoded = {"stringValue": str(value)}

    return {"key": key, "value": encoded}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class TraceRecorder:

    def __init__(self, fallback_path=None):
        self.trace_id = uuid.uuid4().hex
        self.root_id = secrets.token_hex(8)
        self.started = time.time_ns()
        self.clock = time.perf_counter_ns()
        self.spans = []
        self.delivery = None

        self.fallback_path = Path(
            fallback_path or ROOT / ".local" / "langfuse_fallback.jsonl"
        )

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        self.close("error" if exc_type else "ok")
        return False

    def _span(self, name, span_id, started, elapsed, metadata,
              parent=None):

        attrs = [
            attribute("langfuse.trace.name", "ai-privacy-navigator")
        ]

        attrs.extend(
            attribute(f"langfuse.observation.metadata.{key}", value)
            for key, value in metadata.items()
        )

        span = {
            "traceId": self.trace_id,
            "spanId": span_id,
            "name": name,
            "kind": 1,
            "startTimeUnixNano": str(started),
            "endTimeUnixNano": str(started + elapsed),
            "attributes": attrs,
            "status": {
                "code": 2 if metadata["code"] == "error" else 1
            },
        }

        if parent:
            span["parentSpanId"] = parent

        return span

    @contextmanager
    def step(self, stage, mode=None):

        if stage not in STAGES:
            raise ValueError("Unknown tracing stage")

        if self.delivery is not None:
            raise RuntimeError("Trace already closed")

        started = time.time_ns()
        clock = time.perf_counter_ns()
        result = {"code": "ok"}

        try:
            yield result
        except BaseException:
            result["code"] = "error"
            raise
        finally:
            elapsed = time.perf_counter_ns() - clock

            metadata = {
                "code": safe_code(result.get("code")),
                "elapsed_ms": elapsed // 1_000_000,
            }

            if isinstance(mode, str) and mode in MODES:
                metadata["mode"] = mode

            ids = result.get("evidence_ids", [])

            if isinstance(ids, (list, tuple)):
                metadata["evidence_ids"] = list(dict.fromkeys(
                    item for item in ids[:500]
                    if isinstance(item, str)
                    and EVIDENCE_ID.fullmatch(item)
                ))

            count = result.get("count")

            if type(count) is int and 0 <= count <= 1_000_000:
                metadata["count"] = count

            self.spans.append(self._span(
                stage, secrets.token_hex(8),
                started, elapsed, metadata, self.root_id
            ))

    def _payload(self, code):
        elapsed = time.perf_counter_ns() - self.clock

        root_span = self._span(
            "ai-privacy-navigator", self.root_id,
            self.started, elapsed,
            {
                "code": safe_code(code),
                "elapsed_ms": elapsed // 1_000_000,
            }
        )

        return {
            "resourceSpans": [{
                "resource": {
                    "attributes": [
                        attribute("service.name", "ai-privacy-navigator")
                    ]
                },
                "scopeSpans": [{
                    "scope": {"name": "ai-privacy-navigator"},
                    "spans": [root_span, *self.spans],
                }],
            }]
        }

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

    def close(self, code="ok"):

        if self.delivery is not None:
            return self.delivery

        payload = self._payload(code)

        try:
            self._send(payload)
            self.delivery = "langfuse"
        except Exception:
            try:
                self.fallback_path.parent.mkdir(
                    parents=True, exist_ok=True
                )

                with self.fallback_path.open(
                    "a", encoding="utf-8"
                ) as file:
                    file.write(json.dumps(payload) + "\n")

                self.delivery = "local"
            except OSError:
                self.delivery = "lost"

        return self.delivery


def demo():
    trace = TraceRecorder()

    with trace:
        with trace.step("input_guard"):
            pass

        with trace.step("supervisor", mode="vector"):
            pass

        with trace.step("retrieve.vector", mode="vector") as result:
            result["evidence_ids"] = ["S01", "S02"]
            result["count"] = 2

        with trace.step("generate"):
            pass

        with trace.step("output_guard"):
            pass

    print(json.dumps({
        "trace_id": trace.trace_id,
        "stage_count": len(trace.spans),
        "delivery": trace.delivery,
    }, indent=2))


def run_tests():
    import tempfile
    import unittest

    from unittest.mock import patch

    class TraceTests(unittest.TestCase):

        def test_trace_id(self):
            trace = TraceRecorder()
            self.assertRegex(trace.trace_id, r"^[0-9a-f]{32}$")

        def test_stage_recording(self):
            trace = TraceRecorder()

            with trace.step("retrieve.vector", mode="vector") as result:
                result["count"] = 2
                result["evidence_ids"] = ["S01", "S02"]

            self.assertEqual(len(trace.spans), 1)
            self.assertEqual(trace.spans[0]["name"], "retrieve.vector")
            self.assertEqual(
                trace.spans[0]["parentSpanId"], trace.root_id
            )

        def test_privacy(self):
            trace = TraceRecorder()

            with trace.step("input_guard") as result:
                result["question"] = "PRIVATE_QUESTION"
                result["code"] = "PRIVATE_SECRET"
                result["evidence_ids"] = ["S01", "PRIVATE_EMAIL"]

            payload = json.dumps(trace._payload("ok"))

            self.assertNotIn("PRIVATE_", payload)
            self.assertIn("S01", payload)

        def test_success(self):
            trace = TraceRecorder()

            with patch.object(trace, "_send") as send:
                self.assertEqual(trace.close(), "langfuse")
                self.assertEqual(trace.close(), "langfuse")
                send.assert_called_once()

        def test_fallback(self):
            with tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "fallback.jsonl"
                trace = TraceRecorder(path)

                with patch.object(
                    trace, "_send", side_effect=TimeoutError
                ):
                    self.assertEqual(trace.close(), "local")

                self.assertTrue(path.exists())
                self.assertIn(
                    trace.trace_id, path.read_text(encoding="utf-8")
                )

        def test_business_exception(self):
            trace = TraceRecorder()

            with self.assertRaises(RuntimeError):
                with trace.step("generate"):
                    raise RuntimeError("PRIVATE_EXCEPTION")

            payload = json.dumps(trace._payload("error"))

            self.assertNotIn("PRIVATE_EXCEPTION", payload)
            self.assertEqual(trace.spans[0]["status"]["code"], 2)

    suite = unittest.defaultTestLoader.loadTestsFromTestCase(TraceTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--demo", action="store_true")
    group.add_argument("--test", action="store_true")
    args = parser.parse_args()

    if args.test:
        sys.exit(run_tests())

    demo()
