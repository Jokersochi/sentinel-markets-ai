"""Tests for JWT and password utilities."""

from datetime import timedelta

from app.core.security import create_access_token, decode_token


def test_create_access_token_returns_string() -> None:
    token = create_access_token({"sub": "test-user"})
    assert isinstance(token, str)


def test_decode_token_valid() -> None:
    payload = {"sub": "test-user", "role": "admin"}
    token = create_access_token(payload)
    decoded = decode_token(token)
    assert decoded is not None
    assert decoded["sub"] == "test-user"
    assert decoded["role"] == "admin"


def test_decode_token_invalid() -> None:
    result = decode_token("this.is.garbage")
    assert result is None


def test_decode_token_expired() -> None:
    token = create_access_token({"sub": "test-user"}, timedelta(minutes=-30))
    decoded = decode_token(token)
    assert decoded is None
