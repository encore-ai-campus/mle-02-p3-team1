"""AI Privacy Navigator의 공식 Streamlit 실행 진입점."""
import sys

if sys.platform == "darwin":
    # 맥에서 시스템 인증서를 쓰지 않으면 Neo4j 연결이 실패할 수 있다.
    try:
        import truststore
    except ImportError:
        pass
    else:
        truststore.inject_into_ssl()

from src.ui.app import main

if __name__ == "__main__":
    main()