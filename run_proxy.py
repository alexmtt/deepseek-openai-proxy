import os
import sys
from pathlib import Path

import uvicorn
from dotenv import load_dotenv

from openai_proxy import app


def main() -> None:
    if getattr(sys, "frozen", False):
        base_dir = Path(sys.executable).resolve().parent
    else:
        base_dir = Path(__file__).resolve().parent

    load_dotenv(base_dir / ".env", override=True)

    host = os.getenv("OPENAI_PROXY_HOST", "127.0.0.1")
    port = int(os.getenv("OPENAI_PROXY_PORT", "8010"))
    log_level = os.getenv("OPENAI_PROXY_LOG_LEVEL", "info")

    uvicorn.run(
        app,
        host=host,
        port=port,
        reload=False,
        log_level=log_level,
    )


if __name__ == "__main__":
    main()
