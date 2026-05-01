from pytest import MonkeyPatch

from sentinel_markets_ai.config import Settings


def test_settings_load_from_environment(monkeypatch: MonkeyPatch) -> None:
    monkeypatch.setenv("APP_NAME", "Env Sentinel")
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("APP_DEBUG", "true")
    monkeypatch.setenv("APP_VERSION", "9.9.9")

    settings = Settings()

    assert settings.name == "Env Sentinel"
    assert settings.environment == "test"
    assert settings.debug is True
    assert settings.version == "9.9.9"


def test_settings_can_be_constructed_by_field_name() -> None:
    settings = Settings(
        name="Injected Sentinel",
        environment="test",
        debug=True,
        version="1.2.3",
    )

    assert settings.name == "Injected Sentinel"
    assert settings.environment == "test"
    assert settings.debug is True
    assert settings.version == "1.2.3"
