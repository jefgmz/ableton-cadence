"""Session tools: read-only views of the open set."""

from __future__ import annotations

import sys
import time
from typing import Any

from mcp.server.fastmcp import FastMCP

from aca import capabilities as caps_mod
from aca.integrations.ableton_remote_script.install import EXPECTED_REMOTE_SCRIPT_VERSION, version_advice
from aca.integrations.ableton_remote_script.token import read_bridge_token
from aca.mcp.results import Result, error, read_ok
from aca.mcp.service import SERVICE

NOT_AVAILABLE = {
    "group creation and track reordering": "not exposed by Live's API",
    "arrangement clip contents": "only counts are reported",
    "plugin presets and internal libraries": "not accessible through Live's API",
    "audio content analysis": "not available through the Remote Script API",
}


def overview() -> dict[str, Any] | Result:
    live = SERVICE.connected()
    if isinstance(live, dict):
        return live
    try:
        return {"_ok": True, **live[0].overview()}
    except Exception as e:  # noqa: BLE001
        return error("daw.rejected", "Could not read the session: %s" % e, category="daw", state="failed")


def _failed(o: dict[str, Any]) -> bool:
    return "_ok" not in o


def register(mcp: FastMCP) -> None:
    @mcp.tool()
    def get_session_status() -> Result:
        """Connection health: is Live reachable, Live/Python/OS versions, bridge version match, token, round trip.
        Never assumes Live is running."""
        started = time.monotonic()
        adapter = SERVICE.adapter()
        probe = adapter.probe()
        data: dict[str, Any] = {
            "connected": probe.connected, "round_trip_ms": int((time.monotonic() - started) * 1000) if probe.connected else None,
            "live_version": probe.daw.version, "live_python": probe.daw.python, "live_platform": probe.daw.platform,
            "server_platform": sys.platform, "integration": probe.adapter, "bridge": probe.daw.bridge,
            "expected_bridge_version": EXPECTED_REMOTE_SCRIPT_VERSION, "token_configured": read_bridge_token() is not None}
        if not probe.connected:
            return error("bridge.unreachable", "Ableton Live is not reachable: %s" % (probe.error or "no answer"),
                         category="connection", state="failed", detail=data,
                         alternatives=["Open Live", "Select AbletonCreativeAssistant as a Control Surface",
                                       "Run cadence-install and restart Live"])
        running = (probe.daw.bridge or "").rsplit(" ", 1)[-1] or None
        advice = version_advice(running)
        up_to_date = advice is None
        data["bridge_up_to_date"] = up_to_date
        return read_ok("Connected to Live %s." % probe.daw.version, data,
                       warnings=[] if advice is None else [advice])

    @mcp.tool()
    def get_session_context(capability_details: bool = False) -> Result:
        """Everything needed before planning: the set overview (tracks, devices, clips, scenes, selection), what this
        Live setup supports (with limitations and what is verified on this Live version) and the producer's
        mode and level. capability_details=true adds every operation's entry."""
        o = overview()
        if _failed(o):
            return o
        live = SERVICE.connected()
        mode, notes, prof = SERVICE.mode(None)
        caps = caps_mod.summary(live[1]) if not isinstance(live, dict) else None
        if caps is not None and capability_details and not isinstance(live, dict):
            caps["entries"] = {op: e.model_dump() for op, e in live[1].entries.items()}
        o.pop("_ok", None)
        return read_ok("Session context.", {"session": o, "capabilities": caps,
                                            "producer": {"level": prof.level, "mode": mode, "max_mode": prof.max_mode},
                                            "not_available_through_the_api": NOT_AVAILABLE}, warnings=notes)

    @mcp.tool()
    def get_track_details(track_index: int = -1, track_kind: str = "track", include_parameters: bool = False) -> Result:
        """One track (track_index -1: the selected one): kind, group, devices (origin native/plugin/max_for_live),
        mixer (volume, pan) and each session clip's name, length and activation. include_parameters adds every
        device parameter (name, value, range). track_kind: track | return | master."""
        o = overview()
        if _failed(o):
            return o
        if track_index < 0:
            selected = o["selection"]["track"]
            if not selected:
                return error("input.invalid", "No track is selected in Live; give track_index")
            track_kind, track_index = str(selected["kind"]), int(selected["index"])
        live0 = SERVICE.connected()
        if track_kind == "master" or include_parameters:
            if isinstance(live0, dict):
                return live0
            try:
                devices = live0[0].track_devices(track_kind, track_index, include_parameters)
            except Exception as e:  # noqa: BLE001
                return error("daw.rejected", str(e), category="daw", state="failed")
            if track_kind == "master":
                return read_ok("Master: %d devices." % len(devices.get("devices", [])), devices)
        else:
            devices = None
        pool = o["returns"] if track_kind == "return" else o["tracks"]
        if not 0 <= track_index < len(pool):
            return error("input.invalid", "No %s at index %d (there are %d)." % (track_kind, track_index, len(pool)))
        track = dict(pool[track_index])
        live = SERVICE.connected()
        if isinstance(live, dict):
            return live
        adapter = live[0]
        base: list[Any] = ["return_tracks" if track_kind == "return" else "tracks", track_index]
        mixer = adapter.inspect([{"path": base + ["mixer_device", "volume"], "props": ["value"]},
                                 {"path": base + ["mixer_device", "panning"], "props": ["value"]}])
        track["mixer"] = {"volume": mixer[0].get("values", {}).get("value"), "pan": mixer[1].get("values", {}).get("value")}
        if track_kind != "return" and track.get("clips"):
            answers = adapter.inspect([{"path": base + ["clip_slots", i, "clip"], "props": ["name", "length", "muted", "looping"]}
                                       for i in track["clips"]])
            track["clip_details"] = [dict(a.get("values", {}), slot=i) for i, a in zip(track["clips"], answers)]
        if devices is not None:
            track["devices"] = devices.get("devices", track.get("devices"))
        return read_ok("Track %d: %s." % (track_index, track["name"]), track)

    @mcp.tool()
    def get_selected_clip() -> Result:
        """The highlighted clip slot and, if it holds a MIDI clip, its notes summary (count, pitch and time range)."""
        o = overview()
        if _failed(o):
            return o
        slot = o["selection"]["clip_slot"]
        data: dict[str, Any] = {"clip_slot": slot, "detail_clip": o["selection"].get("detail_clip")}
        if slot and slot.get("has_clip"):
            live = SERVICE.connected()
            if not isinstance(live, dict):
                try:
                    notes = live[0].clip_notes(int(slot["track_index"]), int(slot["slot_index"]))
                    data["notes"] = {"count": len(notes),
                                     "pitch_range": [min(n["pitch"] for n in notes), max(n["pitch"] for n in notes)] if notes else None,
                                     "first_start": min(n["start_time"] for n in notes) if notes else None}
                except Exception:  # noqa: BLE001 - audio clips have no notes
                    data["notes"] = None
        return read_ok("Selected clip slot." if slot else "No clip slot selected.", data)
