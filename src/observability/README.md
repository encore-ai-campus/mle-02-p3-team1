# Langfuse 실행 추적 — 이전 경로 호환

최신 팀 인터페이스 명세에 따라 구현 위치를 `src/trace/`로 변경했습니다.

- 상세 설치·연동·테스트 가이드: [../trace/README.md](../trace/README.md)
- 기존 두 스크립트는 새 모듈의 호환 호출용이며 중복 구현이나 중복 전송을 하지 않습니다.
- 기존 명령 사용 가능:

```cmd
uv run src/observability/langfuse_trace.py --test
uv run src/observability/langfuse_trace.py --local-demo
uv run src/observability/langfuse_trace.py --demo
uv run src/observability/check_trace.py "출력된_Trace_ID"
```

테스트는 외부 호출이 없으며, --local-demo는 로컬 기록만 생성합니다.
--demo는 기존 .env에 지정된 실제 Langfuse 프로젝트로 모의 실행 기록을 보냅니다.
상세 결과 확인 및 Supervisor 연동 방법은 새 README를 따릅니다.
