"""API keys in the Windows Credential Manager (ADR-007), through ``keyring``.

One entry per provider, service ``BG3Chronicles``, user name the provider (``anthropic``,
``openai``). Keys never go into ``config.toml``, the logs or an API response: the app only says
whether one is stored. On Windows the Credential Manager backend is chosen directly, so the
frozen app does not depend on keyring finding its backends through package metadata.
"""

from __future__ import annotations

import sys
from typing import Any

SERVICE = "BG3Chronicles"
NEEDS_KEY = ("anthropic", "openai")
MAX_KEY = 512


class SecretError(Exception):
    def __init__(self, code: str, **params: Any) -> None:
        super().__init__(code)
        self.code = code
        self.params = params


_store: Any = None


def store() -> Any:
    """The keyring backend (tests replace it)."""
    global _store
    if _store is None:
        if sys.platform == "win32":
            from keyring.backends.Windows import WinVaultKeyring

            _store = WinVaultKeyring()  # type: ignore[no-untyped-call]
        else:  # pragma: no cover - the app runs on Windows; CI tests replace the store
            import keyring

            _store = keyring.get_keyring()
    return _store


def _provider(provider: str) -> str:
    if provider not in NEEDS_KEY:
        raise SecretError("llm_unknown_provider", provider=provider)
    return provider


def get(provider: str) -> str | None:
    import keyring.errors

    try:
        value = store().get_password(SERVICE, _provider(provider))
    except keyring.errors.KeyringError as err:
        raise SecretError("credential_store_failed", message=str(err)) from err
    return value or None


def has(provider: str) -> bool:
    return get(provider) is not None


def put(provider: str, key: str) -> None:
    import keyring.errors

    key = key.strip()
    if not key or len(key) > MAX_KEY or any(c.isspace() for c in key):
        raise SecretError("llm_key_invalid")
    try:
        store().set_password(SERVICE, _provider(provider), key)
    except keyring.errors.KeyringError as err:
        raise SecretError("credential_store_failed", message=str(err)) from err


def delete(provider: str) -> bool:
    """Remove the key; False when there was none."""
    import keyring.errors

    try:
        store().delete_password(SERVICE, _provider(provider))
    except keyring.errors.PasswordDeleteError:
        return False
    except keyring.errors.KeyringError as err:
        raise SecretError("credential_store_failed", message=str(err)) from err
    return True
