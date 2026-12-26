"""Entry point: `python -m agent_api` runs the FastAPI BFF with uvicorn."""

from __future__ import annotations

import logging
import os

import uvicorn

from agent_api.app import create_app
from library_ops_common.observability import configure_observability


def main() -> None:
    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO").upper(),
        format='{"level":"%(levelname)s","logger":"%(name)s","message":"%(message)s"}',
    )
    configure_observability("library-agent-api")
    app = create_app()
    host = os.environ.get("AGENT_API_HOST", "127.0.0.1")
    port = int(os.environ.get("AGENT_API_PORT", "8080"))
    uvicorn.run(app, host=host, port=port, log_level="warning", access_log=False)


if __name__ == "__main__":
    main()
