"""Deployment-level regression tests for privacy-safe PostHog wiring."""

from pathlib import Path

COMPOSE_FILES = (
    Path("docker-compose.staging.yml"),
    Path("docker-compose.prod.yml"),
)


def test_api_compose_services_receive_posthog_configuration_fail_closed() -> None:
    for compose_file in COMPOSE_FILES:
        content = compose_file.read_text(encoding="utf-8")

        assert "POSTHOG_ENABLED: ${POSTHOG_ENABLED:-false}" in content
        assert "POSTHOG_PROJECT_API_KEY: ${POSTHOG_PROJECT_API_KEY:-}" in content
        assert "POSTHOG_HOST: ${POSTHOG_HOST:-https://us.i.posthog.com}" in content
        assert "POSTHOG_ENABLED: true" not in content
