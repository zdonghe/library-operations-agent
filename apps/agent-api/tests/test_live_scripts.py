"""Offline tests for live provisioning helpers (no Azure calls)."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
PROVISION_SCRIPT = REPO_ROOT / "scripts" / "provision-agents" / "provision_foundry_agent.py"


def _load_provision_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location("provision_foundry_agent_for_test", PROVISION_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _fake_project(connections: list[Any]) -> SimpleNamespace:
    return SimpleNamespace(connections=SimpleNamespace(list=lambda *, connection_type: connections))


def test_dry_run_reports_auto_connection_resolution(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    module = _load_provision_module()
    for name in (
        "FOUNDRY_PROJECT_ENDPOINT",
        "FOUNDRY_CHAT_MODEL",
        "FOUNDRY_POLICY_AGENT_NAME",
        "AZURE_AI_SEARCH_INDEX",
        "AZURE_AI_SEARCH_PROJECT_CONNECTION_ID",
        "AZURE_AI_SEARCH_ENDPOINT",
    ):
        monkeypatch.delenv(name, raising=False)

    assert module.main(["--dry-run"]) == 0
    plan = json.loads(capsys.readouterr().out)
    assert plan["searchConnectionResolution"] == "project-connections-list"
    assert plan["searchConnectionConfigured"] is False
    assert plan["hasWriteTools"] is False


def test_resolves_single_matching_search_connection() -> None:
    module = _load_provision_module()
    connection = SimpleNamespace(
        name="library-policy-search",
        id="/subscriptions/sub/resourceGroups/rg/providers/Microsoft.CognitiveServices/accounts/acct/projects/proj/connections/library-policy-search",
        target="https://loa-search.search.windows.net/",
    )
    project = _fake_project([connection])

    resolved = module._resolve_search_connection_id(project, "https://loa-search.search.windows.net")

    assert resolved == connection.id


def test_missing_search_connection_fails_with_actionable_message() -> None:
    module = _load_provision_module()
    project = _fake_project([])

    with pytest.raises(RuntimeError, match="No Foundry project connection"):
        module._resolve_search_connection_id(project, "https://loa-search.search.windows.net")


def test_multiple_search_connections_require_explicit_id() -> None:
    module = _load_provision_module()
    project = _fake_project(
        [
            SimpleNamespace(name="search-a", id="id-a", target="https://loa-search.search.windows.net"),
            SimpleNamespace(name="search-b", id="id-b", target="https://loa-search.search.windows.net"),
        ]
    )

    with pytest.raises(RuntimeError, match="AZURE_AI_SEARCH_PROJECT_CONNECTION_ID"):
        module._resolve_search_connection_id(project, "https://loa-search.search.windows.net")
