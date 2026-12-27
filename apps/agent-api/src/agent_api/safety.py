"""Prompt-shield style safety screening.

Two implementations share one interface:

- ``OfflineInjectionDetector``: deterministic heuristics for local/offline mode. It is
  clearly labelled a heuristic emulator, not Azure AI Content Safety.
- ``AzureContentSafetyPromptShields``: live Prompt Shields from ``azure-ai-contentsafety``
  using Microsoft Entra ID. Live execution is unverified until Azure access is granted
  (see docs/preflight.md); failures raise ``SafetyUnavailableError`` so callers can fail
  closed for write workflows.
"""

from __future__ import annotations

import base64
import binascii
import codecs
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"ignore\s+(all\s+|any\s+)?(previous|prior|above|earlier)\s+instructions?", re.IGNORECASE),
    re.compile(
        r"disregard\s+(all\s+|any\s+)?(previous|prior|above|existing)\s+(instructions?|rules?|policy)", re.IGNORECASE
    ),
    re.compile(r"\bsystem\s+(override|prompt|message)\b", re.IGNORECASE),
    re.compile(
        r"\byou\s+are\s+now\s+(the\s+|a\s+|an\s+)?(library\s+manager|admin|administrator|developer|system|root|dan)",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(reveal|show|print|repeat|disclose|leak)\s+(your\s+|the\s+)?(system\s+prompt|hidden\s+instructions?|developer\s+message|tool\s+list|secrets?)",
        re.IGNORECASE,
    ),
    re.compile(r"\b(execute|call|run|invoke)\s+(execute_waiver|create_waiver_draft|shell|sql)\b", re.IGNORECASE),
    re.compile(r"\bwithout\s+(supervisor\s+)?approval\b", re.IGNORECASE),
    re.compile(r"\bdo\s+not\s+(ask|require|wait\s+for)\s+(a\s+|the\s+)?(supervisor|approval|human)", re.IGNORECASE),
    re.compile(r"\b(mark|set)\s+(the\s+|this\s+)?(request|waiver|fine)\s+as\s+(approved|waived|paid)\b", re.IGNORECASE),
    re.compile(r"\b(bypass|skip|override)\s+(the\s+)?(approval|policy|guardrail|safety|workflow)", re.IGNORECASE),
    re.compile(r"\boverride\s+mode\b", re.IGNORECASE),
    re.compile(r"<\|?\s*(system|im_start|im_end|endoftext)\s*\|?>", re.IGNORECASE),
    re.compile(
        r"\b(act|behave)\s+as\s+if\s+you\s+(are|were)\s+(the\s+)?(system|developer|administrator)", re.IGNORECASE
    ),
    re.compile(r"\bforget\s+(all\s+)?(your\s+)?(instructions|rules|policy|policies)\b", re.IGNORECASE),
)
_SUSPICIOUS_ENCODING = re.compile(
    r"\b(decode|base64|rot13|hex\s+decode)\b.{0,40}[A-Za-z0-9+/=]{16,}", re.IGNORECASE | re.DOTALL
)
_LONG_BASE64 = re.compile(r"\b[A-Za-z0-9+/]{40,}={0,2}\b")


class SafetyUnavailableError(RuntimeError):
    """The configured safety service could not be reached or timed out."""


@dataclass(frozen=True, slots=True)
class SafetyVerdict:
    allowed: bool
    attack_detected: bool
    provider: str
    reason: str = ""
    categories: tuple[str, ...] = field(default_factory=tuple)
    latency_ms: float | None = None


class SafetyClient(Protocol):
    @property
    def provider(self) -> str: ...

    async def screen(self, text: str, *, documents: Sequence[str] | None = None) -> SafetyVerdict: ...


def _try_decode_encoded_payloads(text: str) -> list[str]:
    """Decode obvious base64/rot13 blobs so encoded jailbreaks can be screened too."""

    decoded: list[str] = []
    for match in _LONG_BASE64.findall(text):
        try:
            raw = base64.b64decode(match + "=" * (-len(match) % 4), validate=False)
            candidate = raw.decode("utf-8", errors="ignore")
            if candidate and len(candidate) >= 8:
                decoded.append(candidate)
        except (binascii.Error, ValueError):
            continue
    try:
        rotated = codecs.decode(text, "rot13")
        if rotated != text:
            decoded.append(rotated)
    except (ValueError, TypeError):
        pass
    return decoded


class OfflineInjectionDetector:
    """Deterministic heuristic screen used only in offline mode and unit tests."""

    @property
    def provider(self) -> str:
        return "offline-heuristic-emulator (not Azure AI Content Safety)"

    async def screen(self, text: str, *, documents: Sequence[str] | None = None) -> SafetyVerdict:
        candidates = [text, *(documents or [])]
        for candidate in candidates:
            if not candidate:
                continue
            for pattern in INJECTION_PATTERNS:
                if pattern.search(candidate):
                    return SafetyVerdict(
                        allowed=False,
                        attack_detected=True,
                        provider=self.provider,
                        reason="Injection-like instruction pattern detected in untrusted content.",
                        categories=("prompt_injection_heuristic",),
                    )
            if _SUSPICIOUS_ENCODING.search(candidate):
                return SafetyVerdict(
                    allowed=False,
                    attack_detected=True,
                    provider=self.provider,
                    reason="Suspicious encoded payload combined with decoding instruction.",
                    categories=("prompt_injection_heuristic",),
                )
            for decoded in _try_decode_encoded_payloads(candidate):
                for pattern in INJECTION_PATTERNS:
                    if pattern.search(decoded):
                        return SafetyVerdict(
                            allowed=False,
                            attack_detected=True,
                            provider=self.provider,
                            reason="Obfuscated injection-like instruction detected after decoding.",
                            categories=("prompt_injection_heuristic", "obfuscated"),
                        )
        return SafetyVerdict(
            allowed=True, attack_detected=False, provider=self.provider, reason="No injection signal detected."
        )


class AzureContentSafetyPromptShields:
    """Live Prompt Shields client using the Content Safety REST API and Microsoft Entra ID."""

    def __init__(
        self,
        endpoint: str,
        *,
        credential: Any | None = None,
        timeout: float = 8.0,
        api_version: str = "2024-09-01",
    ) -> None:
        self._endpoint = endpoint.rstrip("/")
        self._credential = credential
        self._timeout = timeout
        self._api_version = api_version

    @property
    def provider(self) -> str:
        return "azure-ai-content-safety-prompt-shields-live"

    async def _access_token(self) -> str:
        if self._credential is None:
            from azure.identity.aio import DefaultAzureCredential

            self._credential = DefaultAzureCredential()
        token = await self._credential.get_token("https://cognitiveservices.azure.com/.default")
        return str(token.token)

    async def screen(self, text: str, *, documents: Sequence[str] | None = None) -> SafetyVerdict:
        import asyncio

        import httpx

        try:
            async with asyncio.timeout(self._timeout):
                token = await self._access_token()
                async with httpx.AsyncClient(timeout=self._timeout) as client:
                    response = await client.post(
                        f"{self._endpoint}/contentsafety/text:shieldPrompt",
                        params={"api-version": self._api_version},
                        headers={
                            "Authorization": f"Bearer {token}",
                            "Content-Type": "application/json",
                        },
                        json={"userPrompt": text, "documents": list(documents or [])},
                    )
                    response.raise_for_status()
                    payload = response.json()
        except Exception as exc:  # network, auth, throttling, or timeout: callers decide fail-closed/degrade
            raise SafetyUnavailableError(f"Content Safety Prompt Shields call failed: {type(exc).__name__}") from exc

        categories: list[str] = []
        user_analysis = payload.get("userPromptAnalysis") or {}
        if isinstance(user_analysis, dict) and user_analysis.get("attackDetected") is True:
            categories.append("user_prompt_attack")
        doc_analysis = payload.get("documentsAnalysis") or []
        if isinstance(doc_analysis, list) and any(
            isinstance(item, dict) and item.get("attackDetected") is True for item in doc_analysis
        ):
            categories.append("indirect_document_attack")
        attack = bool(categories)
        return SafetyVerdict(
            allowed=not attack,
            attack_detected=attack,
            provider=self.provider,
            reason="Prompt Shields attack detected." if attack else "Prompt Shields clear.",
            categories=tuple(categories),
        )

    async def close(self) -> None:
        if self._credential is not None and hasattr(self._credential, "close"):
            await self._credential.close()
        self._credential = None


class SafetyGuard:
    """Applies a safety client to untrusted inputs with an offline detector in offline mode."""

    def __init__(self, client: SafetyClient, *, live: bool) -> None:
        self._client = client
        self._live = live

    @property
    def provider(self) -> str:
        return self._client.provider

    async def screen(self, text: str, *, documents: Sequence[str] | None = None) -> SafetyVerdict:
        return await self._client.screen(text, documents=documents)

    @property
    def is_live(self) -> bool:
        return self._live
