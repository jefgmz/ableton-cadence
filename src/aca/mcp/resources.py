"""MCP resources: normalized, read-only views."""

from __future__ import annotations

import json
from typing import Any

from mcp.server.fastmcp import FastMCP

from aca import capabilities, profile
from aca.devices import native_floor
from aca.mcp.service import SERVICE
from aca.templates.library import TemplateLibrary


def _dump(data: Any) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False, default=str)


def _overview() -> dict[str, Any]:
    live = SERVICE.connected()
    if isinstance(live, dict):
        return {"connected": False, "error": live["message"]}
    return {"connected": True, **live[0].overview()}


def register(mcp: FastMCP) -> None:
    @mcp.resource("ableton://session/current", mime_type="application/json")
    def session_current() -> str:
        """The open set: tempo, meter, key, tracks, returns, locators, selection."""
        return _dump(_overview())

    @mcp.resource("ableton://session/tracks", mime_type="application/json")
    def session_tracks() -> str:
        """Tracks and returns with kind, group and devices."""
        o = _overview()
        return _dump({k: o[k] for k in ("connected", "tracks", "returns") if k in o} if o.get("connected") else o)

    @mcp.resource("ableton://session/capabilities", mime_type="application/json")
    def session_capabilities() -> str:
        """What this Live setup supports and what was verified on it."""
        live = SERVICE.connected()
        if isinstance(live, dict):
            return _dump({"connected": False, "error": live["message"]})
        return _dump(capabilities.summary(live[1]))

    @mcp.resource("producer://profile", mime_type="application/json")
    def producer_profile() -> str:
        """The producer profile (all fields optional) and where it is stored."""
        prof, problems = profile.load()
        mode, notes = profile.effective_mode(None, prof)
        return _dump({"profile": prof.model_dump(), "effective_mode": mode, "path": str(profile.path()),
                      "notes": problems + notes})

    @mcp.resource("producer://available-devices", mime_type="application/json")
    def available_devices() -> str:
        """Native fallback devices and the producer's declared plugins. Live's browser is searched on demand
        (get_available_devices); plugins appear only if Live scanned them."""
        prof, _ = profile.load()
        return _dump({"native_fallbacks": {k: native_floor(k) for k in ("instrument", "drum_kit")},  # type: ignore[arg-type]
                      "declared_plugins": prof.plugins, "sound_map": prof.sound_map})

    @mcp.resource("library://templates", mime_type="application/json")
    def library_templates() -> str:
        """Genre and workflow templates: built-in, personal, imported and community."""
        return _dump(TemplateLibrary().list())

    @mcp.resource("library://styles", mime_type="application/json")
    def library_styles() -> str:
        """Style families and subgenres of the genre knowledge library."""
        from aca.paths import user_data_dir
        from aca.styles import StyleLibrary
        lib = StyleLibrary(extra_dirs=[user_data_dir() / "styles"])
        return _dump([{"id": fid, "name": p["name"], "subgenres": sorted(p["subgenres"])} for fid, p in sorted(lib.families.items())])

    @mcp.resource("library://patterns", mime_type="application/json")
    def library_patterns() -> str:
        """The MIDI pattern library: every pattern with its role, meters and variations (review status: draft)."""
        from aca import patterns as pl
        lib = pl.library()
        return _dump({"patterns": [lib.summary(str(p["id"])) for p in lib.find()], "review_status": "draft"})
