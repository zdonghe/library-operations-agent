"""Composition root: builds the live/offline orchestrator from settings."""

from __future__ import annotations

import logging
from pathlib import Path

from agent_api.agents import build_agents
from agent_api.checkpoints import BlobCheckpointStore, CheckpointStore, FileCheckpointStore
from agent_api.config import Settings
from agent_api.mcp_tools import DEFAULT_STAGE_ALLOWLISTS, McpToolClient
from agent_api.ops_api import OpsApiClient
from agent_api.orchestrator import Orchestrator
from agent_api.policy_qa import build_policy_qa
from agent_api.safety import AzureContentSafetyPromptShields, OfflineInjectionDetector, SafetyGuard

LOGGER = logging.getLogger("agent_api.runtime")


def build_checkpoint_store(settings: Settings) -> CheckpointStore:
    if settings.mode == "live" and settings.azure_storage_account_url:
        return BlobCheckpointStore(settings.azure_storage_account_url, settings.checkpoint_container)
    if settings.mode == "live":
        LOGGER.warning(
            "Live mode is using local file checkpoints because AZURE_STORAGE_ACCOUNT_URL is not configured. "
            "Container Apps replicas would not share these files; configure Azure Blob Storage for deployed mode."
        )
    return FileCheckpointStore(Path(settings.checkpoint_dir))


def build_orchestrator(settings: Settings | None = None) -> Orchestrator:
    resolved = settings or Settings.from_env()
    agents = build_agents(resolved)
    ops_api = OpsApiClient(resolved.ops_api_url)
    ops_tools = McpToolClient(
        server_name="library-ops-mcp",
        url=resolved.ops_mcp_url,
        stage_allowlists=DEFAULT_STAGE_ALLOWLISTS,
        timeout_seconds=resolved.tool_timeout_seconds,
        max_retries=resolved.tool_max_retries,
    )
    policy_tools = McpToolClient(
        server_name="library-policy-mcp",
        url=resolved.policy_mcp_url,
        stage_allowlists=DEFAULT_STAGE_ALLOWLISTS,
        timeout_seconds=resolved.tool_timeout_seconds,
        max_retries=resolved.tool_max_retries,
    )
    policy_qa = build_policy_qa(
        mode=resolved.mode,
        corpus_dir=resolved.policy_corpus_dir,
        as_of=resolved.as_of_date,
        foundry_project_endpoint=resolved.foundry_project_endpoint,
        policy_agent_name=resolved.foundry_policy_agent_name,
    )
    if resolved.mode == "live":
        safety = SafetyGuard(AzureContentSafetyPromptShields(resolved.content_safety_endpoint), live=True)
    else:
        safety = SafetyGuard(OfflineInjectionDetector(), live=False)
    return Orchestrator(
        settings=resolved,
        agents=agents,
        ops_api=ops_api,
        ops_tools=ops_tools,
        policy_tools=policy_tools,
        policy_qa=policy_qa,
        checkpoints=build_checkpoint_store(resolved),
        safety=safety,
    )
