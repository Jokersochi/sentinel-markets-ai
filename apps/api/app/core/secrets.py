"""Secrets management with HashiCorp Vault fallback to environment variables."""

import logging
import os
import threading
import time
from typing import Optional

try:
    import hvac  # type: ignore[import-untyped]

    VAULT_AVAILABLE = True
except ImportError:
    VAULT_AVAILABLE = False

logger = logging.getLogger(__name__)

_VAULT_TIMEOUT_SECONDS = 2.0
_VAULT_CACHE_TTL_SECONDS = 60.0

_vault_client: Optional["hvac.Client"] = None
_vault_enabled: bool = False
_vault_cache: dict[str, str] | None = None
_vault_cache_expires_at: float = 0.0
_vault_lock = threading.Lock()


def _init_vault() -> None:
    """Initialize Vault client if configuration is present."""
    global _vault_client, _vault_enabled
    vault_addr = os.getenv("VAULT_ADDR")
    vault_token = os.getenv("VAULT_TOKEN")
    if VAULT_AVAILABLE and vault_addr and vault_token:
        try:
            _vault_client = hvac.Client(
                url=vault_addr,
                token=vault_token,
                timeout=_VAULT_TIMEOUT_SECONDS,
            )
            if _vault_client.is_authenticated():
                _vault_enabled = True
            else:
                logger.warning("Vault authentication check returned false; using env fallback")
        except Exception as exc:
            _vault_enabled = False
            logger.warning(
                "Failed to initialize Vault client (%s); using env fallback", type(exc).__name__
            )


_init_vault()


def _load_vault_secrets() -> dict[str, str] | None:
    """Fetch and cache the Vault KV v2 secret bundle with a bounded TTL."""
    global _vault_cache, _vault_cache_expires_at
    if not (_vault_enabled and _vault_client):
        return None
    now = time.monotonic()
    with _vault_lock:
        if _vault_cache is not None and now < _vault_cache_expires_at:
            return _vault_cache
        try:
            response = _vault_client.secrets.kv.v2.read_secret_version(
                path="sentinel", mount_point="secret"
            )
            raw_data = response.get("data", {}).get("data", {})
            if not isinstance(raw_data, dict):
                logger.warning("Unexpected Vault secret payload type; using env fallback")
                return None
            _vault_cache = {str(k): str(v) for k, v in raw_data.items() if v is not None}
            _vault_cache_expires_at = now + _VAULT_CACHE_TTL_SECONDS
            return _vault_cache
        except Exception as exc:
            logger.warning(
                "Vault secret lookup failed (%s); using env fallback", type(exc).__name__
            )
            return None


def get_secret(key: str) -> str | None:
    """Retrieve a secret, trying Vault first then falling back to environment variables.

    Args:
        key: Name of the secret to retrieve.

    Returns:
        Secret value if found, None otherwise.
    """
    secret_data = _load_vault_secrets()
    if secret_data is not None and key in secret_data:
        return secret_data[key]
    return os.getenv(key)
