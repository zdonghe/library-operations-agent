"""Entry point: `python -m policy_mcp` runs the Streamable HTTP MCP server."""

from __future__ import annotations

import argparse
import logging
import os

import uvicorn

from library_ops_common.observability import configure_observability
from policy_mcp.server import create_app


def main() -> None:
    parser = argparse.ArgumentParser(description="Library Policy MCP server (Streamable HTTP)")
    parser.add_argument("--host", default=os.environ.get("POLICY_MCP_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("POLICY_MCP_PORT", "8091")))
    args = parser.parse_args()

    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO").upper(),
        format='{"level":"%(levelname)s","logger":"%(name)s","message":"%(message)s"}',
    )
    configure_observability("library-policy-mcp")
    app = create_app()
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning", access_log=False)


if __name__ == "__main__":
    main()
