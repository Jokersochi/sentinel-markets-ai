from pathlib import Path

from scripts.check_client_boundary import scan_file, scan_repository, verify_manifest


def test_mobile_scanner_rejects_high_risk_production_patterns(tmp_path: Path) -> None:
    source = tmp_path / "apps" / "android" / "app" / "src" / "main" / "Client.kt"
    source.parent.mkdir(parents=True)
    source.write_text(
        """
        const val API_KEY = "super-secret-provider-key"
        val provider = "https://api.coingecko.com/api/v3/simple/price"
        logger.level = HttpLoggingInterceptor.Level.BODY
        fun simulateLivePrice(): Double = 123.0
        """,
        encoding="utf-8",
    )

    violations = scan_file(source, tmp_path)
    rules = {item.rule for item in violations}

    assert rules == {
        "embedded_service_secret",
        "direct_privileged_provider_host",
        "production_http_body_logging",
        "simulated_or_mock_live_state_in_production_source",
    }


def test_mobile_scanner_ignores_test_and_demo_fixtures(tmp_path: Path) -> None:
    fixture = tmp_path / "apps" / "android" / "app" / "src" / "test" / "FakePrice.kt"
    fixture.parent.mkdir(parents=True)
    fixture.write_text(
        'fun fakePrice() = 123.0\nval provider = "https://api.coingecko.com"\n',
        encoding="utf-8",
    )

    files, violations = scan_repository(tmp_path)

    assert files == []
    assert violations == []


def test_mobile_scanner_allows_public_sentinel_base_url(tmp_path: Path) -> None:
    source = tmp_path / "mobile" / "src" / "main" / "Api.kt"
    source.parent.mkdir(parents=True)
    source.write_text(
        'const val SENTINEL_BASE_URL = "https://sentinel.example.com"\n',
        encoding="utf-8",
    )

    files, violations = scan_repository(tmp_path)

    assert files == [source]
    assert violations == []


def test_current_canonical_boundary_manifest_is_valid() -> None:
    root = Path(__file__).resolve().parents[3]

    assert verify_manifest(root) == []
