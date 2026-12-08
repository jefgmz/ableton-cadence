"""Per-user locations for Ableton Creative Assistant data and configuration.

Platform rules live here and nowhere else (SYSTEM_ARCHITECTURE §3, rule 1 of
the owner's rules: no platform assumptions in universal modules).
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

APP_DIR_NAME = "AbletonCreativeAssistant"
LEGACY_DIR = Path.home() / ".ableton-mcp"   # upstream fork location, migrated once


def env(name: str, legacy: str | None = None, default: str | None = None) -> str | None:
    """Read ACA_* settings, accepting the pre-rename variable as a fallback."""
    value = os.environ.get(name)
    if value is None and legacy:
        value = os.environ.get(legacy)
    return default if value is None or value == "" else value


def user_data_dir() -> Path:
    override = env("ACA_DATA_DIR")
    if override:
        return Path(override).expanduser()
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_DIR_NAME
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming")) / APP_DIR_NAME
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / APP_DIR_NAME


def user_templates_dir() -> Path:
    override = env("ACA_TEMPLATES_DIR", legacy="ABLETON_MCP_TEMPLATES_DIR")
    if override:
        return Path(override).expanduser()
    target = user_data_dir() / "templates"
    _migrate_legacy_templates(target)
    return target


def backups_dir() -> Path:
    return user_data_dir() / "backups"


def _migrate_legacy_templates(target: Path) -> None:
    """Copy templates saved under ~/.ableton-mcp/templates once. Never overwrites."""
    legacy = LEGACY_DIR / "templates"
    if not legacy.is_dir():
        return
    try:
        target.mkdir(parents=True, exist_ok=True)
        for src in legacy.glob("*.json"):
            dest = target / src.name
            if not dest.exists():
                shutil.copy2(src, dest)
    except OSError:
        pass  # a failed copy leaves the legacy files in place; nothing is lost
