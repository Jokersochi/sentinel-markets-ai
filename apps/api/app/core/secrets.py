"""Secrets management with HashiCorp Vault fallback to environment variables."""

import os
from typing import Optional

try:
    import hvac  # type: ignore[import-untyped]

    VAULT_AVAILABLE = True
except ImportError:
    VAULT_AVAILABLE = False

_vault_client: Optional["hvac.Client"] = None
_vault_enabled: bool = False


def _init_vault() -> None:
    """Initialize Vault client if configuration is present."""
    global _vault_client, _vault_enabled
    vault_addr = os.getenv("VAULT_ADDR")
    vault_token = os.getenv("VAULT_TOKEN")
    if VAULT_AVAILABLE and vault_addr and vault_token:
        try:
            _vault_client = hvac.Client(url=vault_addr, token=vault_token)
            if _vault_client.is_authenticated():
                _vault_enabled = True
        except Exception:
            _vault_enabled = False


_init_vault()


def get_secret(key: str) -> str | None:
    """Retrieve a secret, trying Vault first then falling back to environment variables.

    Args:
        key: Name of the secret to retrieve.

    Returns:
        Secret value if found, None otherwise.
    """
    if _vault_enabled and _vault_client:
        try:
            response = _vault_client.secrets.kv.v2.read_secret_version(
                path="sentinel", mount_point="secret"
            )
            secret_data = response["data"]["data"]
            if key in secret_data:
                return str(secret_data[key])
        except Exception:
            pass
    return os.getenv(key)
