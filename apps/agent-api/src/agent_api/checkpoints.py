"""Checkpoint persistence for human-in-the-loop pauses and restart-resume.

Offline mode uses JSON files on local disk (or an in-memory store in tests). Live mode
supports Azure Blob Storage through the official async SDK and DefaultAzureCredential;
the live path is unverified until Azure access is available (docs/preflight.md).
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from pathlib import Path
from typing import Any, Protocol

from agent_api.models import Checkpoint

LOGGER = logging.getLogger("agent_api.checkpoints")


class CheckpointStore(Protocol):
    async def save(self, checkpoint: Checkpoint) -> None: ...

    async def get(self, run_id: str) -> Checkpoint | None: ...

    async def find_by_waiver(self, waiver_id: str) -> Checkpoint | None: ...


class InMemoryCheckpointStore:
    def __init__(self) -> None:
        self._items: dict[str, Checkpoint] = {}

    async def save(self, checkpoint: Checkpoint) -> None:
        self._items[checkpoint.run_id] = checkpoint.model_copy(deep=True)

    async def get(self, run_id: str) -> Checkpoint | None:
        found = self._items.get(run_id)
        return found.model_copy(deep=True) if found else None

    async def find_by_waiver(self, waiver_id: str) -> Checkpoint | None:
        matches = [item for item in self._items.values() if item.waiver_id == waiver_id]
        if not matches:
            return None
        matches.sort(key=lambda item: item.updated_at_epoch, reverse=True)
        return matches[0].model_copy(deep=True)


class FileCheckpointStore:
    """Atomic JSON file checkpoints. Survives BFF process restarts in local deployment."""

    def __init__(self, directory: Path) -> None:
        self._directory = Path(directory)

    def _path(self, run_id: str) -> Path:
        safe = "".join(ch for ch in run_id if ch.isalnum() or ch in {"-", "_"})
        if not safe or safe != run_id:
            raise ValueError("Invalid run id for checkpoint path.")
        return self._directory / f"{safe}.json"

    async def save(self, checkpoint: Checkpoint) -> None:
        await asyncio.to_thread(self._write, checkpoint)

    def _write(self, checkpoint: Checkpoint) -> None:
        self._directory.mkdir(parents=True, exist_ok=True)
        path = self._path(checkpoint.run_id)
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(checkpoint.model_dump_json(indent=2), encoding="utf-8")
        os.replace(tmp, path)

    async def get(self, run_id: str) -> Checkpoint | None:
        return await asyncio.to_thread(self._read, run_id)

    def _read(self, run_id: str) -> Checkpoint | None:
        path = self._path(run_id)
        if not path.is_file():
            return None
        return Checkpoint.model_validate_json(path.read_text(encoding="utf-8"))

    async def find_by_waiver(self, waiver_id: str) -> Checkpoint | None:
        return await asyncio.to_thread(self._find, waiver_id)

    def _find(self, waiver_id: str) -> Checkpoint | None:
        if not self._directory.is_dir():
            return None
        best: Checkpoint | None = None
        for path in self._directory.glob("*.json"):
            try:
                item = Checkpoint.model_validate_json(path.read_text(encoding="utf-8"))
            except (ValueError, OSError):
                continue
            if item.waiver_id == waiver_id and (best is None or item.updated_at_epoch > best.updated_at_epoch):
                best = item
        return best


class BlobCheckpointStore:
    """Azure Blob Storage checkpoints using managed identity (live mode, unverified until Azure access)."""

    def __init__(self, account_url: str, container: str = "workflow-checkpoints") -> None:
        self._account_url = account_url
        self._container = container
        self._container_client: Any = None

    def _get_container_client(self) -> Any:
        if self._container_client is None:
            from azure.identity.aio import DefaultAzureCredential
            from azure.storage.blob.aio import BlobServiceClient

            service = BlobServiceClient(account_url=self._account_url, credential=DefaultAzureCredential())
            self._container_client = service.get_container_client(self._container)
        return self._container_client

    async def save(self, checkpoint: Checkpoint) -> None:
        client = self._get_container_client()
        try:
            await client.create_container()
        except Exception as exc:  # container may already exist; upload below surfaces real failures
            LOGGER.debug("Blob container create skipped: %s", type(exc).__name__)
        blob = client.get_blob_client(f"{checkpoint.run_id}.json")
        await blob.upload_blob(checkpoint.model_dump_json(indent=2), overwrite=True)

    async def get(self, run_id: str) -> Checkpoint | None:
        from azure.core.exceptions import ResourceNotFoundError

        client = self._get_container_client()
        try:
            stream = await client.download_blob(f"{run_id}.json")
            data = await stream.readall()
        except ResourceNotFoundError:
            return None
        return Checkpoint.model_validate(json.loads(data))

    async def find_by_waiver(self, waiver_id: str) -> Checkpoint | None:
        client = self._get_container_client()
        best: Checkpoint | None = None
        async for blob in client.list_blobs(name_starts_with=""):
            try:
                stream = await client.download_blob(blob.name)
                data = await stream.readall()
                item = Checkpoint.model_validate(json.loads(data))
            except Exception as exc:  # skip unreadable checkpoints, keep scanning
                LOGGER.debug("Skipping unreadable checkpoint blob %s: %s", blob.name, type(exc).__name__)
                continue
            if item.waiver_id == waiver_id and (best is None or item.updated_at_epoch > best.updated_at_epoch):
                best = item
        return best
