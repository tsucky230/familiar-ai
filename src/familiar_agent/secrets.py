"""Secure credential storage via the OS keychain (macOS Keychain / Windows Credential Manager).

Sensitive env vars are stored here instead of plaintext in .env.
The rest of the codebase reads from os.environ as usual — inject_keychain_secrets()
fills in any missing values from the keychain before the app starts.

Usage:
    familiar-ai secret set API_KEY        # prompts securely
    familiar-ai secret list               # show what is stored
    familiar-ai secret delete API_KEY
"""

from __future__ import annotations

import os

_SERVICE = "familiar-ai"

# Keys that should live in the keychain, not in .env
SENSITIVE_KEYS: list[str] = [
    "API_KEY",
    "ELEVENLABS_API_KEY",
    "CAMERA_PASSWORD",
    "TUYA_API_KEY",
    "TUYA_API_SECRET",
]

# Values that indicate a placeholder (not a real secret)
_PLACEHOLDERS = {"", "your_key_here", "dummy_key_12345", "changeme", "xxx"}


def get_secret(key: str) -> str | None:
    """Return the secret for *key* from the keychain, or None if not stored."""
    try:
        import keyring
        return keyring.get_password(_SERVICE, key) or None
    except Exception:
        return None


def set_secret(key: str, value: str) -> None:
    """Store *value* for *key* in the keychain."""
    import keyring
    keyring.set_password(_SERVICE, key, value)


def delete_secret(key: str) -> bool:
    """Delete *key* from the keychain. Returns True if it existed."""
    try:
        import keyring
        from keyring.errors import PasswordDeleteError
        keyring.delete_password(_SERVICE, key)
        return True
    except Exception:
        return False


def list_secrets() -> dict[str, bool]:
    """Return {key: is_stored} for every known sensitive key."""
    return {key: get_secret(key) is not None for key in SENSITIVE_KEYS}


def inject_keychain_secrets() -> None:
    """Overlay keychain values onto os.environ for any sensitive key that is
    missing or contains a known placeholder in the current environment.

    Call this once at startup after load_dotenv().
    """
    for key in SENSITIVE_KEYS:
        current = os.environ.get(key, "").strip()
        if current.lower() in _PLACEHOLDERS:
            value = get_secret(key)
            if value:
                os.environ[key] = value
