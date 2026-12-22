# /// script
# requires-python = ">=3.10"
# dependencies = ["langfuse==5.2.0", "python-dotenv>=1,<2", "truststore>=0.10,<1; sys_platform == 'win32'"]
# ///
"""이전 실행 경로 호환용. 실제 조회는 src/trace/check_trace.py."""
from pathlib import Path
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.trace.check_trace import main

if __name__ == "__main__":
    raise SystemExit(main())
