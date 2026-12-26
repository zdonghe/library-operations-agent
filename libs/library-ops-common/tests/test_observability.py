from collections.abc import Iterator

import pytest

from library_ops_common.observability import (
    configure_observability,
    is_observability_enabled,
    reset_observability_for_tests,
)


@pytest.fixture(autouse=True)
def _reset_guard() -> Iterator[None]:
    reset_observability_for_tests()
    yield
    reset_observability_for_tests()


def test_disabled_without_connection_string() -> None:
    assert is_observability_enabled({}) is False
    assert is_observability_enabled({"APPLICATIONINSIGHTS_CONNECTION_STRING": "   "}) is False
    assert configure_observability("library-test", env={}) is False


def test_configures_azure_monitor_with_service_name(monkeypatch: pytest.MonkeyPatch) -> None:
    import azure.monitor.opentelemetry as azure_monitor

    calls: list[dict[str, object]] = []

    def fake_configure(**kwargs: object) -> None:
        calls.append(kwargs)

    monkeypatch.setattr(azure_monitor, "configure_azure_monitor", fake_configure)
    env = {"APPLICATIONINSIGHTS_CONNECTION_STRING": "InstrumentationKey=00000000-0000-0000-0000-000000000000"}

    assert is_observability_enabled(env) is True
    assert configure_observability("library-test", env=env) is True
    assert configure_observability("library-test", env=env) is True

    assert len(calls) == 1
    assert calls[0]["connection_string"] == env["APPLICATIONINSIGHTS_CONNECTION_STRING"]
    resource = calls[0]["resource"]
    assert getattr(resource, "attributes", {}).get("service.name") == "library-test"


def test_configuration_failure_is_swallowed(monkeypatch: pytest.MonkeyPatch) -> None:
    import azure.monitor.opentelemetry as azure_monitor

    def fail(**_kwargs: object) -> None:
        raise RuntimeError("exporter unavailable")

    monkeypatch.setattr(azure_monitor, "configure_azure_monitor", fail)
    env = {"APPLICATIONINSIGHTS_CONNECTION_STRING": "InstrumentationKey=00000000-0000-0000-0000-000000000000"}

    assert configure_observability("library-test", env=env) is False
