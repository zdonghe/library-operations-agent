"""Export the FastAPI OpenAPI contract to contracts/openapi/agent-api.openapi.json.

Usage (repository root): uv run python scripts/export-openapi/export_agent_api_openapi.py
"""

from __future__ import annotations

import json

from agent_api.app import create_app
from agent_api.config import Settings, find_repo_root


def main() -> int:
    root = find_repo_root()
    settings = Settings(
        mode="offline",
        policy_corpus_dir=root / "data" / "policies",
        checkpoint_dir=root / ".local-state" / "openapi-export",
    )
    app = create_app(settings=settings)
    output = root / "contracts" / "openapi" / "agent-api.openapi.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    schema = app.openapi()
    output.write_text(json.dumps(schema, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
