"""Optional Application Insights export for Python services.

Offline/local runs leave ``APPLICATIONINSIGHTS_CONNECTION_STRING`` empty, so no
exporter starts and no telemetry leaves the process. Azure Container Apps receive
the connection string from Bicep and export traces/logs/metrics through the
official Azure Monitor OpenTelemetry distro.

Live export itself is verified only after an Azure deployment; this module is
unit-tested for configuration gating and failure handling.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Mapping

LOGGER = logging.getLogger(__name__)

_CONFIGURED_SERVICES: set[str] = set()


def is_observability_enabled(env: Mapping[str, str] | None = None) -> bool:
    """Return True when an Application Insights connection string is configured."""

    values = os.environ if env is None else env
    return bool(values.get("APPLICATIONINSIGHTS_CONNECTION_STRING", "").strip())


def configure_observability(service_name: str, *, env: Mapping[str, str] | None = None) -> bool:
    """Enable Azure Monitor export when configured; return True only when active.

    Configuration failures are logged and swallowed so a telemetry outage cannot
    break the approval workflow or the read-only policy service.
    """

    values = os.environ if env is None else env
    connection_string = values.get("APPLICATIONINSIGHTS_CONNECTION_STRING", "").strip()
    if not connection_string:
        return False
    if service_name in _CONFIGURED_SERVICES:
        return True

    try:
        from azure.monitor.opentelemetry import configure_azure_monitor
        from opentelemetry.sdk.resources import Resource

        logging.getLogger("azure").setLevel(logging.WARNING)
        configure_azure_monitor(
            connection_string=connection_string,
            resource=Resource.create({"service.name": service_name}),
        )
    except Exception:  # pragma: no cover - defensive: SDK/network/config issue must not crash a service
        LOGGER.exception(
            "Application Insights exporter setup failed for %s; continuing without export.",
            service_name,
        )
        return False

    _CONFIGURED_SERVICES.add(service_name)
    LOGGER.info("Application Insights exporter configured for service=%s", service_name)
    return True


def reset_observability_for_tests() -> None:
    """Clear the process-level guard; tests use this to isolate configuration checks."""

    _CONFIGURED_SERVICES.clear()
