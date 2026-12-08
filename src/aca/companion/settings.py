"""Companion settings and the producer profile, with revision checks so nothing is overwritten blindly.

Every write takes the revision the screen last read. If the file changed since (another app, the MCP
server, a hand edit), the write is refused and the screen shows the newer content. Creating a file
that already exists needs an explicit `overwrite`.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Dict, Literal, Optional, Tuple

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from aca import profile as profile_mod
from aca.paths import user_data_dir, user_templates_dir


class SettingsError(ValueError):
    def __init__(self, message: str, code: str = "input.invalid", current: Any = None):
        super().__init__(message)
        self.code = code
        self.current = current


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Connection(_Model):
    host: str = "127.0.0.1"
    port: int = Field(default=9877, ge=1024, le=65535)
    timeout_s: float = Field(default=10.0, ge=1, le=120)


class Confirmations(_Model):
    preview_before_build: bool = True        # always show the plan before anything runs
    confirm_destructive: Literal[True] = True  # deleting or replacing content always needs confirmation


class Logging(_Model):
    level: Literal["WARNING", "INFO", "DEBUG"] = "INFO"
    to_file: bool = False


class AIProvider(_Model):
    """Optional. The assistant's engines are model-free (D11); this only records which provider a client uses.
    API keys are never stored here: only the name of the environment variable that holds one."""
    provider: Literal["none", "anthropic", "openai", "other"] = "none"
    model: str = ""
    api_key_env: str = Field(default="", pattern=r"^[A-Z0-9_]*$")


class CompanionSettings(_Model):
    integration: Literal["remote_script"] = "remote_script"
    connection: Connection = Connection()
    confirmations: Confirmations = Confirmations()
    logging: Logging = Logging()
    ai: AIProvider = AIProvider()
    interface_level: Optional[Literal["beginner", "intermediate", "advanced"]] = None   # None: follow the profile
    onboarding_done: bool = False


def settings_path() -> Path:
    return user_data_dir() / "companion.json"


def _revision(text: Optional[str]) -> Optional[str]:
    return None if text is None else hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _read(path: Path) -> Tuple[Optional[str], Optional[str]]:
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None, None
    return text, _revision(text)


def _write_checked(path: Path, data: Dict[str, Any], revision: Optional[str], overwrite: bool) -> str:
    text, current = _read(path)
    if text is not None and revision is None and not overwrite:
        raise SettingsError("%s already exists; load it first (or pass overwrite)" % path.name, "conflict.exists")
    if revision is not None and revision != current:
        raise SettingsError("%s changed since you opened it; review the newer version" % path.name, "conflict.changed")
    path.parent.mkdir(parents=True, exist_ok=True)
    out = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(out, encoding="utf-8")
    tmp.replace(path)
    rev = _revision(out)
    assert rev is not None
    return rev


def load_settings() -> Tuple[CompanionSettings, Optional[str], list[str]]:
    text, rev = _read(settings_path())
    if text is None:
        return CompanionSettings(), None, []
    try:
        return CompanionSettings.model_validate(json.loads(text)), rev, []
    except (ValueError, ValidationError) as e:
        return CompanionSettings(), rev, ["companion.json is invalid (%s); showing defaults, nothing was changed" % e]


def save_settings(data: Dict[str, Any], revision: Optional[str], overwrite: bool = False) -> Tuple[CompanionSettings, str]:
    try:
        s = CompanionSettings.model_validate(data)
    except ValidationError as e:
        raise SettingsError("Invalid settings: %s" % e.errors()[0]["msg"])
    return s, _write_checked(settings_path(), s.model_dump(), revision, overwrite)


def load_profile() -> Tuple[Dict[str, Any], Optional[str], list[str]]:
    prof, problems = profile_mod.load()
    _, rev = _read(profile_mod.path())
    return prof.model_dump(), rev, problems


def save_profile(data: Dict[str, Any], revision: Optional[str], overwrite: bool = False,
                 confirm_ceiling: bool = False) -> Tuple[Dict[str, Any], str]:
    """Save the producer profile. Raising the mode ceiling to autopilot needs confirm_ceiling: it lets plans run
    without asking."""
    try:
        prof = profile_mod.ProducerProfile.model_validate(data)
    except ValidationError as e:
        raise SettingsError("Invalid profile: %s" % e.errors()[0]["msg"])
    current, _ = profile_mod.load()
    if prof.max_mode == "autopilot" and current.max_mode != "autopilot" and not confirm_ceiling:
        raise SettingsError("Allowing autopilot lets plans run without asking first; confirm to enable it",
                            "confirm.required")
    text, _ = _read(profile_mod.path())
    try:
        raw: Dict[str, Any] = dict(json.loads(text)) if text else {}
    except ValueError:
        raw = {}
    merged = {**raw, **prof.model_dump()}                    # fields this version doesn't know are kept
    rev = _write_checked(profile_mod.path(), merged, revision, overwrite)
    return prof.model_dump(), rev


def storage() -> Dict[str, str]:
    from aca.operations.journal import journal_dir
    return {"data": str(user_data_dir()), "templates": str(user_templates_dir()), "exports": str(user_data_dir() / "exports"),
            "journal": str(journal_dir()), "patterns": str(user_data_dir() / "patterns"),
            "styles": str(user_data_dir() / "styles")}


__all__ = ["CompanionSettings", "SettingsError", "load_profile", "load_settings", "save_profile", "save_settings",
           "settings_path", "storage"]
