
# /// script
# requires-python = ">=3.10"
# dependencies = [
#     "langfuse>=4.7,<6",
#     "python-dotenv>=1,<2",
#     "truststore>=0.10,<1; sys_platform == 'win32'",
# ]
# ///

import argparse
import re
import sys
from pathlib import Path
from datetime import datetime, timedelta, timezone
from dotenv import load_dotenv

# 조회할 Trace ID는 명령행 인자로 전달 (실제 ID를 저장소에 기록하지 않음)
parser = argparse.ArgumentParser(description="Langfuse Trace 저장 여부 확인")
parser.add_argument("trace_id", help="조회할 32자리 16진수 Trace ID")
args = parser.parse_args()
if not re.fullmatch(r"[0-9a-fA-F]{32}", args.trace_id):
    parser.error("Trace ID는 32자리 16진수여야 합니다.")
trace_id = args.trace_id.lower()

# Windows 인증서 설정
if sys.platform == "win32":
    import truststore
    truststore.inject_into_ssl()

# 프로젝트 루트의 .env 불러오기
ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")

from langfuse import get_client

langfuse = get_client()

# 인증 확인
if not langfuse.auth_check():
    print("인증 실패")
    sys.exit(1)

print("인증 성공")

# 최근 7일간의 기록 조회
end_time = datetime.now(timezone.utc)
start_time = end_time - timedelta(days=7)

observations = []
cursor = None

while True:
    result = langfuse.api.observations.get_many(
        trace_id=trace_id,
        from_start_time=start_time,
        to_start_time=end_time,
        fields="core,basic",
        limit=100,
        cursor=cursor,
    )

    observations.extend(result.data)

    cursor = getattr(result.meta, "cursor", None)

    if not cursor:
        break

print(f"Trace ID: {trace_id}")
print(f"Observation 수: {len(observations)}")

if observations:
    print("Trace 조회 성공")

    for obs in observations:
        print(f"- {obs.name} ({obs.type})")
else:
    print("해당 Trace ID의 실행 기록을 찾을 수 없습니다.")
