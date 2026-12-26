"""Runtime settings for the agent BFF (offline by default, live Azure only when explicitly configured)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Literal


def find_repo_root() -> Path:
    """Locate the repository root from the package location or current directory."""

    for start in (Path(__file__).resolve(), Path.cwd().resolve()):
        current = start if start.is_dir() else start.parent
        for directory in (current, *current.parents):
            if (directory / "data" / "policies").is_dir() and (directory / "pyproject.toml").is_file():
                return directory
    return Path.cwd().resolve()


def _env_flag(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _parse_as_of() -> date:
    raw = os.environ.get("AGENT_AS_OF_DATE") or os.environ.get("POLICY_AS_OF_DATE")
    if raw:
        return date.fromisoformat(raw.strip())
    return date.today()


@dataclass(frozen=True, slots=True)
class Settings:
    """All tunables for the BFF and workflow guardrails.

    Offline mode uses deterministic stub responders and local file checkpoints. It never
    calls Azure or presents stubs as Azure services.
    """

    mode: Literal["offline", "live"] = "offline"
    as_of_date: date = field(default_factory=_parse_as_of)
    policy_mcp_url: str = "http://127.0.0.1:8091/mcp"
    ops_api_url: str = "http://127.0.0.1:8092"
    ops_mcp_url: str = "http://127.0.0.1:8092/mcp"
    policy_corpus_dir: Path = field(default_factory=lambda: find_repo_root() / "data" / "policies")
    checkpoint_dir: Path = field(default_factory=lambda: find_repo_root() / ".local-state" / "checkpoints")
    web_origins: tuple[str, ...] = ("http://localhost:5173", "http://127.0.0.1:5173")

    # Guardrail budgets
    max_message_chars: int = 4000
    max_tool_calls_per_run: int = 14
    max_model_calls_per_run: int = 12
    max_workflow_seconds: float = 90.0
    tool_timeout_seconds: float = 8.0
    tool_max_retries: int = 1
    max_retries: int = 1
    rate_limit_requests: int = 60
    rate_limit_window_seconds: int = 60

    # Live Azure configuration (unused in offline mode; values are endpoints/names only, never secrets)
    foundry_project_endpoint: str = ""
    foundry_chat_model: str = ""
    foundry_policy_agent_name: str = "library-policy-qa"
    content_safety_endpoint: str = ""
    azure_storage_account_url: str = ""
    checkpoint_container: str = "workflow-checkpoints"

    @property
    def is_live(self) -> bool:
        return self.mode == "live"

    @classmethod
    def from_env(cls) -> Settings:
        raw_mode = os.environ.get("LIBRARY_OPS_MODE", "offline").strip().lower()
        if raw_mode not in {"offline", "live"}:
            raise RuntimeError(f"LIBRARY_OPS_MODE must be 'offline' or 'live', got {raw_mode!r}.")
        mode: Literal["offline", "live"] = "live" if raw_mode == "live" else "offline"
        ops_api_url = os.environ.get("OPS_API_URL", "http://127.0.0.1:8092").rstrip("/")
        policy_mcp_url = os.environ.get("POLICY_MCP_URL", "http://127.0.0.1:8091/mcp")
        ops_mcp_url = os.environ.get("OPS_MCP_URL", f"{ops_api_url}/mcp")
        origins_raw = os.environ.get("WEB_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")
        origins = tuple(item.strip() for item in origins_raw.split(",") if item.strip())
        corpus_dir = (
            Path(os.environ.get("POLICY_CORPUS_DIR", str(find_repo_root() / "data" / "policies")))
            .expanduser()
            .resolve()
        )
        checkpoint_dir = (
            Path(os.environ.get("CHECKPOINT_DIR", str(find_repo_root() / ".local-state" / "checkpoints")))
            .expanduser()
            .resolve()
        )

        settings = cls(
            mode=mode,
            as_of_date=_parse_as_of(),
            policy_mcp_url=policy_mcp_url,
            ops_api_url=ops_api_url,
            ops_mcp_url=ops_mcp_url,
            policy_corpus_dir=corpus_dir,
            checkpoint_dir=checkpoint_dir,
            web_origins=origins,
            max_message_chars=int(os.environ.get("MAX_MESSAGE_CHARS", "4000")),
            max_tool_calls_per_run=int(os.environ.get("MAX_TOOL_CALLS_PER_RUN", "14")),
            max_model_calls_per_run=int(os.environ.get("MAX_MODEL_CALLS_PER_RUN", "12")),
            max_workflow_seconds=float(os.environ.get("MAX_WORKFLOW_SECONDS", "90")),
            tool_timeout_seconds=float(os.environ.get("TOOL_TIMEOUT_SECONDS", "8")),
            tool_max_retries=int(os.environ.get("TOOL_MAX_RETRIES", "1")),
            max_retries=int(os.environ.get("MAX_RETRIES", "1")),
            rate_limit_requests=int(os.environ.get("RATE_LIMIT_REQUESTS", "60")),
            rate_limit_window_seconds=int(os.environ.get("RATE_LIMIT_WINDOW_SECONDS", "60")),
            foundry_project_endpoint=os.environ.get("FOUNDRY_PROJECT_ENDPOINT", ""),
            foundry_chat_model=os.environ.get("FOUNDRY_CHAT_MODEL", ""),
            foundry_policy_agent_name=os.environ.get("FOUNDRY_POLICY_AGENT_NAME", "library-policy-qa"),
            content_safety_endpoint=os.environ.get("AZURE_CONTENT_SAFETY_ENDPOINT", ""),
            azure_storage_account_url=os.environ.get("AZURE_STORAGE_ACCOUNT_URL", ""),
            checkpoint_container=os.environ.get("AZURE_STORAGE_CHECKPOINT_CONTAINER", "workflow-checkpoints"),
        )
        if mode == "live":
            missing = [
                name
                for name, value in (
                    ("FOUNDRY_PROJECT_ENDPOINT", settings.foundry_project_endpoint),
                    ("FOUNDRY_CHAT_MODEL", settings.foundry_chat_model),
                    ("AZURE_CONTENT_SAFETY_ENDPOINT", settings.content_safety_endpoint),
                )
                if not value
            ]
            if missing:
                raise RuntimeError(f"Live mode is missing required environment variables: {', '.join(missing)}")
        if _env_flag("AGENT_DEBUG_RESPONSES"):
            raise RuntimeError(
                "AGENT_DEBUG_RESPONSES is not supported: raw prompts and model responses are never exposed."
            )
        return settings
