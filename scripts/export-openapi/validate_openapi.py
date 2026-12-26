"""Validate committed OpenAPI 3.x documents under contracts/openapi."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from openapi_spec_validator import validate


def find_repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def main() -> int:
    root = find_repo_root()
    files = sorted((root / "contracts" / "openapi").glob("*.json"))
    if not files:
        print("No OpenAPI documents found.", file=sys.stderr)
        return 1
    failed = 0
    for path in files:
        document = json.loads(path.read_text(encoding="utf-8"))
        try:
            validate(document)
        except Exception as exc:
            failed += 1
            print(f"INVALID {path.name}: {type(exc).__name__}: {str(exc).splitlines()[0]}")
        else:
            operations = sum(
                1
                for item in document.get("paths", {}).values()
                for method in item
                if method.lower() in {"get", "post", "put", "patch", "delete"}
            )
            print(
                f"VALID   {path.name}: openapi={document.get('openapi')} paths={len(document.get('paths', {}))} operations={operations}"
            )
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
