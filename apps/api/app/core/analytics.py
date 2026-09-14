"""Privacy-preserving server-side analytics and error tracking."""

from collections.abc import Mapping
from typing import Any, Protocol

import structlog
from posthog import Posthog

from app.core.config import Settings

logger = structlog.get_logger(__name__)


class _PostHogClient(Protocol):
    """Small protocol used to keep analytics testable and fail-safe."""

    def capture(self, event: str, **kwargs: Any) -> str | None: ...

    def capture_exception(self, exception: BaseException | None, **kwargs: Any) -> str | None: ...

    def shutdown(self) -> None: ...


class _PostHogAdapter:
    """Typed boundary around the third-party SDK's broader overloads."""

    def __init__(self, client: Posthog) -> None:
        self._client = client

    def capture(self, event: str, **kwargs: Any) -> str | None:
        result = self._client.capture(event, **kwargs)
        return result if isinstance(result, str) else None

    def capture_exception(self, exception: BaseException | None, **kwargs: Any) -> str | None:
        result = self._client.capture_exception(exception, **kwargs)
        return result if isinstance(result, str) else None

    def shutdown(self) -> None:
        self._client.shutdown()


class Analytics:
    """Best-effort observability wrapper that never owns application control flow."""

    def __init__(
        self,
        *,
        client: _PostHogClient | None,
        environment: str,
        version: str,
    ) -> None:
        self._client = client
        self._base_properties: dict[str, object] = {
            "service": "sentinel-api",
            "environment": environment,
            "app_version": version,
            "$process_person_profile": False,
        }

    @classmethod
    def from_settings(cls, settings: Settings) -> "Analytics":
        """Build a disabled or configured analytics client from runtime settings."""

        if not settings.posthog_enabled:
            return cls(client=None, environment=settings.environment, version=settings.version)

        api_key = (settings.posthog_project_api_key or "").strip()
        if not api_key:
            logger.warning("posthog_disabled_missing_project_api_key")
            return cls(client=None, environment=settings.environment, version=settings.version)

        posthog_client = Posthog(
            api_key,
            host=settings.posthog_host,
            disable_geoip=True,
            privacy_mode=True,
            enable_exception_autocapture=False,
            capture_exception_code_variables=False,
        )
        return cls(
            client=_PostHogAdapter(posthog_client),
            environment=settings.environment,
            version=settings.version,
        )

    @property
    def enabled(self) -> bool:
        """Whether event delivery is configured for this process."""

        return self._client is not None

    def _safe_properties(self, properties: Mapping[str, object] | None) -> dict[str, object]:
        """Merge event properties while forcing privacy and service metadata last."""

        event_properties = dict(properties or {})
        event_properties.update(self._base_properties)
        return event_properties

    def capture(
        self,
        event: str,
        *,
        distinct_id: str = "sentinel-api",
        properties: Mapping[str, object] | None = None,
    ) -> None:
        """Capture a non-sensitive server event without affecting the request path."""

        if self._client is None:
            return

        try:
            self._client.capture(
                event,
                distinct_id=distinct_id,
                properties=self._safe_properties(properties),
                disable_geoip=True,
            )
        except Exception:
            logger.exception("posthog_capture_failed", event=event)

    def capture_exception(
        self,
        exception: BaseException,
        *,
        properties: Mapping[str, object] | None = None,
    ) -> None:
        """Capture an unhandled exception without request bodies, query strings, or IPs."""

        if self._client is None:
            return

        try:
            self._client.capture_exception(
                exception,
                distinct_id="sentinel-api",
                properties=self._safe_properties(properties),
                disable_geoip=True,
            )
        except Exception:
            logger.exception("posthog_exception_capture_failed")

    def shutdown(self) -> None:
        """Flush queued telemetry during application shutdown without blocking failure paths."""

        if self._client is None:
            return

        try:
            self._client.shutdown()
        except Exception:
            logger.exception("posthog_shutdown_failed")
