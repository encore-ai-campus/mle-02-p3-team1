# /// script
# requires-python = ">=3.10"
# dependencies = ["python-dotenv>=1,<2", "truststore>=0.10,<1; sys_platform == 'win32'"]
# ///
"""기존 실행 경로 호환용. 실제 구현은 src/trace/langfuse_trace.py."""
from pathlib import Path
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.trace.langfuse_trace import TraceRecorder, disable_automatic_tracing, demo, run_tests, main

__all__ = ["TraceRecorder", "disable_automatic_tracing", "demo", "run_tests", "main"]

if __name__ == "__main__":
    raise SystemExit(main())
