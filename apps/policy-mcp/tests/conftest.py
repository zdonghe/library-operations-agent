from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from collections.abc import Iterator
from datetime import date
from pathlib import Path

import httpx
import pytest

from policy_mcp.service import PolicyService, PolicyServiceConfig


def find_repo_root() -> Path:
    current = Path(__file__).resolve()
    for directory in current.parents:
        if (directory / "data" / "policies").is_dir() and (directory / "pyproject.toml").is_file():
            return directory
    raise RuntimeError("Could not locate repository root from tests.")


REPO_ROOT = find_repo_root()
CORPUS_DIR = REPO_ROOT / "data" / "policies"


@pytest.fixture(scope="session")
def repo_root() -> Path:
    return REPO_ROOT


@pytest.fixture(scope="session")
def corpus_dir() -> Path:
    return CORPUS_DIR


@pytest.fixture()
def service() -> PolicyService:
    return PolicyService(
        PolicyServiceConfig(
            mode="offline",
            corpus_dir=CORPUS_DIR,
            as_of_date=date(2026, 12, 25),
        )
    )


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.fixture(scope="session")
def policy_mcp_url() -> Iterator[str]:
    """Start the real policy MCP server process (Streamable HTTP) for protocol tests."""

    port = _free_port()
    env = os.environ.copy()
    env.update(
        {
            "LIBRARY_OPS_MODE": "offline",
            "POLICY_MCP_HOST": "127.0.0.1",
            "POLICY_MCP_PORT": str(port),
            "POLICY_CORPUS_DIR": str(CORPUS_DIR),
            "POLICY_AS_OF_DATE": "2026-12-25",
            "LOG_LEVEL": "WARNING",
        }
    )
    process = subprocess.Popen(
        [sys.executable, "-m", "policy_mcp"],
        cwd=str(REPO_ROOT),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    base_url = f"http://127.0.0.1:{port}"
    deadline = time.monotonic() + 30.0
    try:
        while time.monotonic() < deadline:
            if process.poll() is not None:
                stdout, stderr = process.communicate(timeout=5)
                raise RuntimeError(
                    f"Policy MCP exited early ({process.returncode}).\nSTDOUT:\n{stdout}\nSTDERR:\n{stderr}"
                )
            try:
                response = httpx.get(f"{base_url}/health", timeout=1.0)
                if response.status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            time.sleep(0.15)
        else:
            raise TimeoutError("Policy MCP server did not become healthy in time.")

        yield f"{base_url}/mcp"
    finally:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
