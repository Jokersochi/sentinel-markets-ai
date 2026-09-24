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


def test_staging_workflow_syncs_exact_commit_and_keeps_telemetry_opt_in() -> None:
    content = Path(".github/workflows/deploy-staging.yml").read_text(encoding="utf-8")

    assert 'branches: ["develop"]' in content
    assert "workflow_dispatch:" in content
    assert 'git fetch origin develop' in content
    assert 'git reset --hard "$DEPLOY_SHA"' in content
    assert "POSTHOG_ENABLED: ${{ secrets.STAGING_POSTHOG_ENABLED }}" in content
    assert (
        "POSTHOG_PROJECT_API_KEY: ${{ secrets.STAGING_POSTHOG_PROJECT_API_KEY }}" in content
    )
    assert 'export POSTHOG_ENABLED="${POSTHOG_ENABLED:-false}"' in content
