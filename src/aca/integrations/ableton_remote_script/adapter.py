"""RemoteScriptAdapter: the DawAdapter for the Python Remote Script bridge (MVP)."""

from __future__ import annotations

import time
from typing import Any, Callable, Sequence

from aca.contracts.daw import (
    DawInfo, ErrorInfo, ObjectRef, Operation, OperationResult, ProbeResult, SceneState, SessionContext,
)

SendFn = Callable[[str, dict[str, Any]], dict[str, Any]]

# OperationId -> bridge command. Arguments pass through (validated by the bridge as well).
_COMMANDS: dict[str, str] = {
    "song.set_properties": "set_song_properties",
    "track.create_midi": "create_midi_track",
    "track.create_audio": "create_audio_track",
    "track.set_properties": "set_track_properties",
    "return.create": "create_return_track",
    "scene.create": "create_scene",
    "scene.set_properties": "set_scene_properties",
    "device.load": "load_item_on_track",
    "device.set_parameters": "set_device_parameters",
    "clip.create_with_notes": "create_clip_with_notes",
    "clip.set_properties": "set_clip_properties",
    "locator.create_batch": "create_locators",
    "track.delete": "delete_track",
    "return.delete": "delete_return_track",
    "scene.delete": "delete_scene",
    "clip.delete": "delete_clip",
    "device.delete": "delete_device",
    "locator.delete_batch": "delete_locators",
    "track.duplicate": "duplicate_track",
    "clip.duplicate": "duplicate_clip_slot",
    "notes.replace": "replace_clip_notes",
    "drums.fit_pads": "get_drum_pads",       # run by the operation engine (read pads, replace notes); listed for capability
    "device.insert_native": "insert_native_device",
    "clip.fire": "fire_clip_slot",
    "scene.fire": "fire_scene",
    "playback.stop": "stop_audition",
    "envelope.set": "set_clip_envelope",
    "envelope.clear": "clear_clip_envelope",
    "arrangement.place_clip": "arrangement_place_clip",
    "arrangement.delete_clip": "arrangement_delete_clip",
}
# Operations that also need an optional Live API feature (reported by api_probe). False = this Live lacks it.
_FEATURES: dict[str, tuple[str, ...]] = {
    "clip.fire": ("clip_fire",), "scene.fire": ("scene_fire",), "playback.stop": ("stop_all_clips",),
    "envelope.set": ("clip_envelopes", "envelope_insert_step"), "envelope.clear": ("clip_envelopes",),
    "arrangement.place_clip": ("arrangement_duplicate", "arrangement_clips"),
    "arrangement.delete_clip": ("arrangement_delete",),
}
_READS = {"session.read": "get_session_info", "inspect": "lom_get", "browser.search": "search_browser",
          "session.overview": "get_overview"}


def classify_error(message: str) -> ErrorInfo:
    text = message.lower()
    if "token" in text:
        return ErrorInfo(code="bridge.auth_failed", category="connection", message=message,
                         alternatives=["Run cadence-install, then restart Live"])
    if "could not connect" in text or "not connected" in text or "connection" in text:
        return ErrorInfo(code="bridge.unreachable", category="connection", message=message, retryable=True,
                         changed_state="unknown",
                         alternatives=["Open Live and select AbletonCreativeAssistant as a Control Surface"])
    if "timeout" in text:
        return ErrorInfo(code="bridge.timeout", category="connection", message=message, retryable=True,
                         changed_state="unknown")
    if "unknown command" in text:
        return ErrorInfo(code="capability.unavailable", category="capability", message=message)
    return ErrorInfo(code="daw.rejected", category="daw", message=message)


class RemoteScriptAdapter:
    name = "ableton_remote_script"

    def __init__(self, send: SendFn):
        self._send = send
        self._commands: set[str] | None = None
        self._features: dict[str, Any] | None = None

    # ── reads ────────────────────────────────────────────────────────────
    def probe(self) -> ProbeResult:
        try:
            info = self._send("get_script_info", {})
        except Exception as e:  # noqa: BLE001 - reported, not raised
            return ProbeResult(adapter=self.name, connected=False, error=str(e))
        self._commands = set(info.get("capabilities") or [])
        daw = DawInfo(version=info.get("live_version"), python=info.get("python_version"),
                      platform=info.get("platform"),
                      bridge="%s %s" % (info.get("name", "?"), info.get("script_version", "?")))
        return ProbeResult(adapter=self.name, connected=True, daw=daw, commands=sorted(self._commands))

    def supported_operations(self) -> set[str]:
        if self._commands is None:
            self.probe()
        commands = self._commands or set()
        ops = {op for op, cmd in _COMMANDS.items() if cmd in commands}
        ops |= {op for op, cmd in _READS.items() if cmd in commands or cmd == "get_session_info"}
        features = self.api_features() if "api_probe" in commands else {}
        for op, needed in _FEATURES.items():
            if op in ops and any(features.get(f) is False for f in needed):
                ops.discard(op)
        return ops

    def api_features(self) -> dict[str, Any]:
        """Optional Live API features (True / False / None = unknown). Empty when the script predates api_probe."""
        if self._features is None:
            try:
                self._features = dict(self._send("api_probe", {}).get("features", {}))
            except Exception:  # noqa: BLE001 - an older script or a failed probe means "unknown", never "available"
                self._features = {}
        return self._features

    def session(self) -> SessionContext:
        info = self._send("get_session_info", {})
        scenes = self._send("get_scenes", {}).get("scenes", [])
        track_count = int(info.get("track_count", 0))
        return_count = int(info.get("return_track_count", 0))
        queries: list[dict[str, Any]] = [{"path": [], "props": ["root_note", "scale_name"]}]
        queries += [{"path": ["tracks", i], "props": ["name"]} for i in range(track_count)]
        queries += [{"path": ["return_tracks", i], "props": ["name"]} for i in range(return_count)]
        answers = self.inspect(queries)
        song_values: dict[str, Any] = answers[0].get("values", {}) if answers and answers[0].get("ok") else {}
        names = [r.get("values", {}).get("name", "") for r in answers[1:]]
        root = song_values.get("root_note")
        return SessionContext(
            tempo=float(info.get("tempo") or 0) or None,
            root_note=int(root) if isinstance(root, (int, float)) else None,
            scale_name=str(song_values["scale_name"]) if song_values.get("scale_name") else None,
            track_names=[str(n) for n in names[:track_count]],
            return_names=[str(n) for n in names[track_count:]],
            scenes=[SceneState(index=int(s["index"]), name=str(s.get("name") or ""),
                               has_clips=bool(s.get("has_clips"))) for s in scenes],
        )

    def overview(self) -> dict[str, Any]:
        return self._send("get_overview", {})

    def clip_notes(self, track_index: int, clip_index: int) -> list[dict[str, Any]]:
        return list(self._send("get_clip_notes", {"track_index": track_index, "clip_index": clip_index}).get("notes", []))

    def track_devices(self, track_kind: str, track_index: int, include_params: bool) -> dict[str, Any]:
        return self._send("get_track_devices", {"track_kind": track_kind, "track_index": track_index,
                                                "include_params": include_params})

    def drum_pads(self, track_index: int) -> dict[str, Any]:
        """{device_index, device_name, pads: [{note, name}]} of the track's first Drum Rack (Remote Script 1.14+)."""
        return self._send("get_drum_pads", {"track_index": track_index})

    def inspect(self, queries: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
        return list(self._send("lom_get", {"queries": list(queries)}).get("results", []))

    def browse(self, query: str, categories: Sequence[str] | None = None, limit: int = 5) -> list[dict[str, Any]]:
        params: dict[str, Any] = {"query": query, "max_results": limit}
        if categories:
            params["categories"] = list(categories)
        return list(self._send("search_browser", params).get("matches", []))

    # ── changes ──────────────────────────────────────────────────────────
    def execute(self, op: Operation) -> OperationResult:
        started = time.monotonic()
        command = _COMMANDS.get(op.op)
        if command is None:
            return OperationResult(op_id=op.op_id, op=op.op, status="failed",
                                   error=ErrorInfo(code="capability.unavailable", category="capability",
                                                   message="Operation %s is not in the catalogue" % op.op))
        try:
            actual = self._send(command, dict(op.args))
        except Exception as e:  # noqa: BLE001 - converted into a structured result
            return OperationResult(op_id=op.op_id, op=op.op, status="failed", error=classify_error(str(e)),
                                   duration_ms=int((time.monotonic() - started) * 1000))
        return OperationResult(op_id=op.op_id, op=op.op, status="succeeded", actual=actual,
                               created=_created_refs(op, actual),
                               duration_ms=int((time.monotonic() - started) * 1000))


def _created_refs(op: Operation, actual: dict[str, Any]) -> list[ObjectRef]:
    a = op.args
    if op.op in ("track.create_midi", "track.create_audio", "track.duplicate") and "index" in actual:
        return [ObjectRef(kind="track", index=int(actual["index"]), name=actual.get("name"))]
    if op.op == "return.create" and "index" in actual:
        return [ObjectRef(kind="return", index=int(actual["index"]), name=actual.get("name"))]
    if op.op == "scene.create" and "index" in actual:
        return [ObjectRef(kind="scene", index=int(actual["index"]), name=actual.get("name"))]
    if op.op == "clip.duplicate":
        return [ObjectRef(kind="clip", index=int(i), track_index=int(a.get("track_index", 0)))
                for i in actual.get("new_slots", [])]
    if op.op == "clip.create_with_notes":
        return [ObjectRef(kind="clip", index=int(a.get("clip_index", 0)), track_index=int(a.get("track_index", 0)),
                          name=a.get("name"))]
    if op.op == "arrangement.place_clip" and actual.get("start_time") is not None:
        return [ObjectRef(kind="arrangement_clip", index=int(actual.get("arrangement_index", 0)),
                          track_index=int(a.get("track_index", 0)), name=actual.get("name"))]
    if op.op in ("device.load", "device.insert_native") and actual.get("new_device_index") is not None:
        return [ObjectRef(kind="device", index=int(actual["new_device_index"]),
                          track_index=int(a.get("track_index", 0)), track_kind=a.get("track_kind", "track"),
                          name=actual.get("item_name"))]
    return []
