"""Producer profile (DATA_CONTRACTS ProducerProfile): optional, local, never required.

Stored as <user data dir>/profile.json. Every field may be absent; defaults apply.
The execution-mode ceiling lives here so permissions are enforced by the server,
not by instructions given to a model (D15).
"""

from __future__ import annotations

import json
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from aca.paths import user_data_dir

Level = Literal["beginner", "intermediate", "advanced"]
ModeName = Literal["guided", "copilot", "autopilot"]
_ORDER = {"guided": 0, "copilot": 1, "autopilot": 2}


class ProducerProfile(BaseModel):
    model_config = ConfigDict(extra="ignore")
    level: Level | None = None
    mode: ModeName | None = None                  # preferred default mode
    max_mode: ModeName | None = None              # ceiling the server enforces; autopilot only if set here
    allow_substitutions_in_autopilot: bool = False
    favourite_genres: list[str] = []
    workflows: list[str] = []
    equipment: list[str] = []
    plugins: list[str] = []
    sound_map: dict[str, list[str]] = {}
    language: str | None = None
    accessibility: dict[str, Any] = {}
    tool_profile: Literal["essentials", "standard", "full"] | None = None   # which MCP tools to offer (default standard)


def path():
    return user_data_dir() / "profile.json"


def load() -> tuple[ProducerProfile, list[str]]:
    """Profile plus problems found while reading it (a bad file never blocks work)."""
    try:
        raw = json.loads(path().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return ProducerProfile(), []
    except (OSError, ValueError) as e:
        return ProducerProfile(), ["profile.json unreadable (%s); using defaults" % e]
    try:
        return ProducerProfile.model_validate(raw), []
    except ValidationError as e:
        return ProducerProfile(), ["profile.json invalid (%s); using defaults" % e.errors()[0]["msg"]]


def effective_mode(requested: str | None, profile: ProducerProfile) -> tuple[ModeName, list[str]]:
    """The mode the server will apply. A request can make things stricter, never looser
    than the profile's ceiling. Without a ceiling, autopilot is not available."""
    notes: list[str] = []
    ceiling: ModeName = profile.max_mode or "copilot"
    wanted: ModeName = profile.mode or "copilot"
    if requested in _ORDER:
        wanted = requested  # type: ignore[assignment]
    if _ORDER[wanted] > _ORDER[ceiling]:
        notes.append("mode '%s' is above this producer's allowed maximum '%s'; using '%s'" % (wanted, ceiling, ceiling))
        wanted = ceiling
    return wanted, notes
