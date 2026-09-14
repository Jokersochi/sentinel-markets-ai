from typing import Any

from app.core.analytics import Analytics
from app.core.config import Settings


class FakePostHogClient:
    def __init__(self) -> None:
        self.events: list[tuple[str, dict[str, Any]]] = []
        self.exceptions: list[tuple[BaseException | None, dict[str, Any]]] = []
        self.shutdown_called = False

    def capture(self, event: str, **kwargs: Any) -> str | None:
        self.events.append((event, kwargs))
        return "event-id"

    def capture_exception(self, exception: BaseException | None, **kwargs: Any) -> str | None:
        self.exceptions.append((exception, kwargs))
        return "exception-id"

    def shutdown(self) -> None:
        self.shutdown_called = True


def test_analytics_is_disabled_by_default() -> None:
    analytics = Analytics.from_settings(Settings(environment="test"))

    assert analytics.enabled is False


def test_analytics_can_construct_enabled_sdk_client() -> None:
    analytics = Analytics.from_settings(
        Settings(
            environment="test",
            posthog_enabled=True,
            posthog_project_api_key="phc_test_key",
        )
    )

    try:
        assert analytics.enabled is True
    finally:
        analytics.shutdown()


def test_capture_adds_only_explicit_safe_server_properties() -> None:
    client = FakePostHogClient()
    analytics = Analytics(
        client=client,
        environment="test",
        version="1.2.3",
    )

    analytics.capture("paper report generated", properties={"strategy_version": "v2.8"})

    assert len(client.events) == 1
    event, kwargs = client.events[0]
    assert event == "paper report generated"
    assert kwargs["distinct_id"] == "sentinel-api"
    assert kwargs["disable_geoip"] is True
    assert kwargs["properties"] == {
        "strategy_version": "v2.8",
        "service": "sentinel-api",
        "environment": "test",
        "app_version": "1.2.3",
        "$process_person_profile": False,
    }


def test_capture_cannot_reenable_person_profile_processing() -> None:
    client = FakePostHogClient()
    analytics = Analytics(client=client, environment="test", version="1.2.3")

    analytics.capture(
        "malicious override attempt",
        properties={
            "$process_person_profile": True,
            "service": "untrusted-service",
            "environment": "production",
        },
    )

    _, kwargs = client.events[0]
    assert kwargs["properties"]["$process_person_profile"] is False
    assert kwargs["properties"]["service"] == "sentinel-api"
    assert kwargs["properties"]["environment"] == "test"


def test_capture_exception_does_not_require_request_payloads() -> None:
    client = FakePostHogClient()
    analytics = Analytics(client=client, environment="test", version="1.2.3")
    error = RuntimeError("boom")

    analytics.capture_exception(
        error,
        properties={"request_method": "GET", "request_path": "/api/v1/health"},
    )

    assert len(client.exceptions) == 1
    captured_error, kwargs = client.exceptions[0]
    assert captured_error is error
    assert kwargs["disable_geoip"] is True
    assert kwargs["properties"]["request_path"] == "/api/v1/health"
    assert "query" not in kwargs["properties"]
    assert "body" not in kwargs["properties"]


def test_shutdown_is_best_effort() -> None:
    client = FakePostHogClient()
    analytics = Analytics(client=client, environment="test", version="1.2.3")

    analytics.shutdown()

    assert client.shutdown_called is True
