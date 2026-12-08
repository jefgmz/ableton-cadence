"""Shared secret between the assistant and the Remote Script (D17).

The installer creates one random token per user, stores it owner-only in the
user data directory (for the server) and next to the Remote Script (for Live).
Every request carries it; the script compares in constant time.
"""

from __future__ import annotations

import os
import secrets
import stat
from pathlib import Path

from aca.paths import env, user_data_dir

TOKEN_FILE_NAME = "bridge_token"   # must match the Remote Script


def server_token_path() -> Path:
    return user_data_dir() / TOKEN_FILE_NAME


def read_bridge_token() -> str | None:
    """Token the server sends. ACA_BRIDGE_TOKEN overrides the file (tests, unusual setups)."""
    override = env("ACA_BRIDGE_TOKEN")
    if override:
        return override
    try:
        return server_token_path().read_text(encoding="utf-8").strip() or None
    except OSError:
        return None


def _write_private(path: Path, token: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(token + "\n", encoding="utf-8")
    try:
        # Owner read/write only. On Windows this only toggles the read-only flag;
        # %APPDATA% and the Documents folder are already per-user.
        os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)
    except OSError:
        pass


def ensure_token(rotate: bool = False) -> str:
    """Return the existing token, or create one (256 bits). rotate=True replaces it."""
    override = env("ACA_BRIDGE_TOKEN")
    if override:
        return override
    path = server_token_path()
    if not rotate:
        try:
            existing = path.read_text(encoding="utf-8").strip()
        except OSError:
            existing = ""
        if existing:
            return existing
    token = secrets.token_hex(32)
    _write_private(path, token)
    return token


def write_script_token(script_dir: Path, token: str) -> Path:
    path = script_dir / TOKEN_FILE_NAME
    _write_private(path, token)
    return path
