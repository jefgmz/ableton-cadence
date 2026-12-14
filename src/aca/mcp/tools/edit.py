"""Change tools: tracks, MIDI, arrangement, devices. All go through SERVICE (plan → approve → verify)."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from mcp.server.fastmcp import FastMCP

from aca.contracts.daw import Expectation, Operation, Substitution
from aca.devices import DeviceKind, DeviceRegistry, native_floor
from aca.mcp.results import Result, error, read_ok
from aca.mcp.service import SERVICE
from aca.midi import edit as notes_edit
from aca.operations.requests import NOTE_FIELDS, validate
from aca.templates import engine
from aca.theory.core import LIVE_SCALE_NAMES, bar_length_beats, normalize_scale, note_to_pc



def _clip_notes(track_index: int, clip_index: int) -> List[Dict[str, Any]] | Result:
    live = SERVICE.connected()
    if isinstance(live, dict):
        return live
    try:
        return live[0].clip_notes(track_index, clip_index)
    except Exception as e:  # noqa: BLE001
        return error("input.invalid", "No MIDI clip at track %d, slot %d (%s)." % (track_index, clip_index, e))


def _replace(track_index: int, clip_index: int, old: List[Dict[str, Any]], new: List[Dict[str, Any]],
             title: str, mode: Optional[str]) -> Result:
    problems = validate([{"op": "notes.replace", "args": {"track_index": track_index, "clip_index": clip_index,
                                                          "notes": new}}])
    if problems:
        return error("input.invalid", "; ".join(problems))
    op = Operation(op_id="op001", op="notes.replace", label=title, impact="modify",
                   args={"track_index": track_index, "clip_index": clip_index, "notes": new})
    preview = ["%s: %d notes before, %d after (previous notes kept for undo_last_operation)" % (title, len(old), len(new))]
    return SERVICE.submit_ops(title, [op], preview, mode, context={
        "mode": mode, "restore_notes": [{"track_index": track_index, "clip_index": clip_index, "notes": old}]})


def register(mcp: FastMCP) -> None:
    # ── tracks ───────────────────────────────────────────────────────────
    @mcp.tool()
    def create_track(kind: str = "midi", name: str = "", mode: Optional[str] = None) -> Result:
        """Add a MIDI or audio track at the end of the set, optionally named. 
        mode: guided | copilot | autopilot, capped by the producer profile (autopilot only if allowed there)."""
        if kind not in ("midi", "audio"):
            return error("input.invalid", "kind must be 'midi' or 'audio'")
        live = SERVICE.connected()
        if isinstance(live, dict):
            return live
        index = len(live[0].session().track_names)
        ops: List[Dict[str, Any]] = [{"op": "track.create_%s" % kind, "args": {}}]
        if name:
            ops.append({"op": "track.set_properties", "args": {"track_index": index, "name": name}})
        return SERVICE.change(ops, mode, title="create %s track" % kind)

    @mcp.tool()
    def rename_track(track_index: int, name: str, track_kind: str = "track", mode: Optional[str] = None) -> Result:
        """Rename one track (track_kind "track") or return track ("return"); the master cannot be renamed. Returns
        a plan to approve; undo restores the old name. mode: guided | copilot | autopilot, capped by the producer profile (autopilot only if allowed there)."""
        return SERVICE.change([{"op": "track.set_properties",
                                "args": {"track_index": track_index, "track_kind": track_kind, "name": name}}],
                              mode, title="rename track %d" % track_index)

    @mcp.tool()
    def delete_track(track_index: int, expected_name: str) -> Result:
        """Delete a track. Destructive: always needs approval with confirm=true. expected_name must match the
        track's current name, so the wrong track is never deleted."""
        return SERVICE.change([{"op": "track.delete", "args": {"index": track_index, "expected_name": expected_name}}],
                              None, title="delete track %d" % track_index)

    @mcp.tool()
    def duplicate_track(track_index: int, expected_name: str, mode: Optional[str] = None) -> Result:
        """Duplicate a track (the copy lands right after it). expected_name guards against index drift. 
        mode: guided | copilot | autopilot, capped by the producer profile (autopilot only if allowed there)."""
        return SERVICE.change([{"op": "track.duplicate", "args": {"index": track_index, "expected_name": expected_name}}],
                              mode, title="duplicate track %d" % track_index)

    # ── MIDI ─────────────────────────────────────────────────────────────
    @mcp.tool()
    def create_midi_clip(track_index: int, clip_index: int, length_beats: float = 4.0, name: str = "",
                         notes: Optional[List[Dict[str, Any]]] = None, mode: Optional[str] = None) -> Result:
        """Create a Session View MIDI clip (empty slot only), optionally with notes. Times in beats (quarter notes).
        Note: {pitch 0-127, start_time, duration, velocity 1-127, mute, probability, velocity_deviation}. 
        mode: guided | copilot | autopilot, capped by the producer profile (autopilot only if allowed there)."""
        args: Dict[str, Any] = {"track_index": track_index, "clip_index": clip_index, "length": length_beats,
                                "notes": notes_edit.clean(notes or [])}
        if name:
            args["name"] = name
        return SERVICE.change([{"op": "clip.create_with_notes", "args": args}], mode, title="create MIDI clip")

    @mcp.tool()
    def add_midi_notes(track_index: int, clip_index: int, notes: List[Dict[str, Any]], mode: Optional[str] = None) -> Result:
        """Add notes to an existing MIDI clip, keeping its current notes (undoable). 
        mode: guided | copilot | autopilot, capped by the producer profile (autopilot only if allowed there)."""
        bad = [str(k) for n in notes for k in n if k not in NOTE_FIELDS]
        if bad:
            return error("input.invalid", "Unknown note fields: %s" % ", ".join(sorted(set(bad))))
        old = _clip_notes(track_index, clip_index)
        if isinstance(old, dict):
            return old
        return _replace(track_index, clip_index, old, notes_edit.clean(old + notes), "add %d notes" % len(notes), mode)

    @mcp.tool()
    def modify_midi_notes(track_index: int, clip_index: int, transpose: int = 0, velocity_scale: float = 1.0,
                          velocity_set: Optional[float] = None, shift_beats: float = 0.0,
                          quantize_beats: Optional[float] = None, duration_scale: float = 1.0,
                          mute: Optional[bool] = None, filter: Optional[Dict[str, Any]] = None,
                          delete: bool = False, mode: Optional[str] = None) -> Result:
        """Change notes of a MIDI clip: transpose (semitones), velocity scale/set, shift and quantize (beats),
        duration scale, mute; or delete=true to remove the notes matching filter. filter limits which notes:
        {pitch_min, pitch_max, start_min, start_max} (required to delete). Previous notes are kept for
        undo_last_operation. 
        mode: guided | copilot | autopilot, capped by the producer profile (autopilot only if allowed there)."""
        if delete:
            return _delete_notes(track_index, clip_index, filter or {}, mode)
        if not -48 <= transpose <= 48 or not 0 < velocity_scale <= 4 or not 0 < duration_scale <= 16:
            return error("input.invalid", "transpose -48..48, velocity_scale 0..4, duration_scale 0..16")
        old = _clip_notes(track_index, clip_index)
        if isinstance(old, dict):
            return old
        new = notes_edit.modify(old, filter, transpose, velocity_scale, velocity_set, shift_beats, quantize_beats,
                                duration_scale, mute)
        return _replace(track_index, clip_index, old, new, "modify notes", mode)

    def _delete_notes(track_index: int, clip_index: int, filter: Dict[str, Any], mode: Optional[str]) -> Result:
        if not filter or not set(filter) <= {"pitch_min", "pitch_max", "start_min", "start_max"}:
            return error("input.invalid", "filter needs pitch_min/pitch_max/start_min/start_max (to delete everything, "
                         "say so explicitly with pitch_min=0)")
        old = _clip_notes(track_index, clip_index)
        if isinstance(old, dict):
            return old
        kept, removed = notes_edit.delete(old, filter)
        if removed == 0:
            return read_ok("No notes matched; nothing to delete.", {"matched": 0})
        return _replace(track_index, clip_index, old, kept, "delete %d notes" % removed, mode)

    @mcp.tool()
    def duplicate_clip(track_index: int, clip_index: int, mode: Optional[str] = None) -> Result:
        """Copy a Session clip into the slot below it on the same track, like Live's Duplicate (the original stays).
        Returns a plan to approve; undo removes the copy. To change notes on the copy use vary_clip or
        modify_midi_notes. mode: guided | copilot | autopilot, capped by the producer profile (autopilot only if allowed there)."""
        return SERVICE.change([{"op": "clip.duplicate", "args": {"track_index": track_index, "clip_index": clip_index}}],
                              mode, title="duplicate clip")

    # ── song and arrangement ─────────────────────────────────────────────
    @mcp.tool()
    def set_song(tempo: Optional[float] = None, numerator: Optional[int] = None, denominator: Optional[int] = None,
                 key: str = "", scale: str = "", mode: Optional[str] = None) -> Result:
        """Set the song's tempo (20-999 BPM), time signature (numerator / denominator 1, 2, 4, 8 or 16) and/or
        Live's key and scale (e.g. key "A", scale "minor"). Only what you pass changes; undo restores it.
        mode: guided | copilot | autopilot, capped by the producer profile."""
        args: Dict[str, Any] = {}
        if tempo is not None:
            args["tempo"] = tempo
        if (numerator is None) != (denominator is None):
            return error("input.invalid", "give both numerator and denominator")
        if numerator is not None:
            args.update(signature_numerator=numerator, signature_denominator=denominator)
        if key:
            try:
                args["root_note"] = note_to_pc(key)
                args["scale_name"] = LIVE_SCALE_NAMES.get(normalize_scale(scale or "major"), "Major")
            except ValueError as e:
                return error("input.invalid", str(e))
        if not args:
            return error("input.invalid", "give tempo, numerator and denominator, or key")
        return SERVICE.change([{"op": "song.set_properties", "args": args}], mode, title="set song")

    @mcp.tool()
    def add_arrangement_marker(name: str, bar: Optional[float] = None, beat: Optional[float] = None,
                               mode: Optional[str] = None) -> Result:
        """Add one Arrangement locator at a bar (1-based, using the song's time signature) or a beat; give exactly
        one of them. Live 11 numbers locators instead of naming them and cannot place one past the end of the
        Arrangement; the result says when either happened. Returns a plan to approve. For many sections at once
        use create_song_structure. mode: guided | copilot | autopilot, capped by the producer profile (autopilot only if allowed there)."""
        if (bar is None) == (beat is None):
            return error("input.invalid", "give exactly one of bar (1-based) or beat")
        if beat is None:
            o = SERVICE.connected()
            if isinstance(o, dict):
                return o
            sig = o[0].overview().get("time_signature", [4, 4])
            beat = (float(bar or 1) - 1) * bar_length_beats(int(sig[0]), int(sig[1]))
        return SERVICE.change([{"op": "locator.create_batch", "args": {"locators": [{"name": name, "time": beat}]}}],
                              mode, title="add marker")

    @mcp.tool()
    def create_song_structure(sections: List[Dict[str, Any]], locators: bool = True, mode: Optional[str] = None) -> Result:
        """Name scenes after song sections (placed after the last scene in use) and place Arrangement locators.
        sections: [{"name": "Intro", "bars": 8}, ...]. Creates no tracks or clips. 
        mode: guided | copilot | autopilot, capped by the producer profile (autopilot only if allowed there)."""
        spec = {"name": "song structure", "sections": sections, "tracks": [], "returns": [], "locators": locators}
        try:
            engine.validate_spec(spec)
        except engine.TemplateError as e:
            return error("input.invalid", str(e))
        def steps(state: Dict[str, Any]) -> List[Dict[str, Any]]:
            built: List[Dict[str, Any]] = engine.plan_build(spec, state)["steps"]
            return [s for s in built if s.get("command") != "set_song_properties"]
        return SERVICE.build("song structure", steps, mode)

    # ── devices ──────────────────────────────────────────────────────────
    @mcp.tool()
    def get_available_devices(query: str = "", category: str = "", limit: int = 20) -> Result:
        """Find loadable devices and presets in Live's browser (query + optional category: instruments, drums,
        sounds, audio_effects, midi_effects, plugins, user_library, packs). Without a query, lists the native
        fallback devices. Plugins appear only if Live has scanned them; their internal presets never do."""
        if not query:
            catalogue = {k: native_floor(k) for k in ("instrument", "drum_kit")}  # type: ignore[arg-type]
            return read_ok("Native fallback devices (give a query to search this Live's browser).",
                           {"native_fallbacks": catalogue})
        live = SERVICE.connected()
        if isinstance(live, dict):
            return live
        matches = live[0].browse(query, [category] if category else None, max(1, min(limit, 50)))
        for m in matches:
            m["origin"] = "plugin" if category == "plugins" or "plugins" in str(m.get("path", "")) else \
                ("max_for_live" if str(m.get("name", "")).endswith(".amxd") else "native_or_library")
        return read_ok("%d matches for '%s'." % (len(matches), query), {"matches": matches})

    @mcp.tool()
    def get_device_parameters(track_index: int, device_index: int, track_kind: str = "track") -> Result:
        """Read-only: every parameter of one device, with its name, current value, min and max, so
        set_device_parameter can be given a valid name and value. Find device_index with get_track_details.
        Most native parameters are normalized 0..1; is_quantized marks switches and mode selectors."""
        live = SERVICE.connected()
        if isinstance(live, dict):
            return live
        devices = live[0].track_devices(track_kind, track_index, True).get("devices", [])
        if not 0 <= device_index < len(devices):
            return error("input.invalid", "No device %d on that track (it has %d)." % (device_index, len(devices)))
        return read_ok("%s parameters." % devices[device_index]["name"], devices[device_index])

    @mcp.tool()
    def set_device_parameter(track_index: int, device_index: int, parameter: str, value: Any,
                             track_kind: str = "track", mode: Optional[str] = None) -> Result:
        """Set one parameter by name; value is a number in the parameter's range or "NN%" of the range. 
        mode: guided | copilot | autopilot, capped by the producer profile (autopilot only if allowed there)."""
        return SERVICE.change([{"op": "device.set_parameters", "args": {
            "track_index": track_index, "device_index": device_index, "track_kind": track_kind,
            "values": {parameter: value}}}], mode, title="set %s" % parameter)

    @mcp.tool()
    def insert_device(track_index: int, name: str = "", category: str = "",
                      devices: Optional[List[Dict[str, Any]]] = None, track_kind: str = "track",
                      mode: Optional[str] = None) -> Result:
        """Load a device or preset by name from Live's browser (category: instruments, drums, audio_effects, ...),
        or several in order with devices=[{"name": "Drift", "category": "instruments"}, {"name": "Reverb",
        "category": "audio_effects", "params": {"Dry/Wet": "30%"}}]. Substitutions and missing devices are listed
        before anything is built. 
        mode: guided | copilot | autopilot, capped by the producer profile (autopilot only if allowed there)."""
        if devices is None:
            if not name:
                return error("input.invalid", "give a device name, or devices")
            devices = [{"name": name, "category": category}]
        if not devices or len(devices) > 8:
            return error("input.invalid", "give 1 to 8 devices")
        live = SERVICE.connected()
        if isinstance(live, dict):
            return live
        adapter = live[0]
        registry = DeviceRegistry(lambda q, c: adapter.browse(q, c))
        ops: List[Operation] = []
        preview: List[str] = []
        subs: List[Substitution] = []
        unmet: List[str] = []
        for i, spec in enumerate(devices):
            name = str(spec.get("name") or "")
            category = str(spec.get("category") or "")
            if not name:
                return error("input.invalid", "device %d has no name" % i)
            kind: DeviceKind = "audio_effect" if category == "audio_effects" else ("drum_kit" if category == "drums" else "instrument")
            res = registry.resolve("track %d" % track_index, kind, [name], [category] if category else None)
            subs.append(res.substitution)
            if res.substitution.uri is None:
                unmet.append("%s not found" % name)
                continue
            target = {"track_index": track_index, "track_kind": track_kind}
            load_id = "op%03d" % (len(ops) + 1)
            path: List[str | int] = ["return_tracks" if track_kind == "return" else "tracks", track_index,
                                     "devices", "$new_device_index"]
            ops.append(Operation(op_id=load_id, op="device.load", args=dict(target, uri=res.substitution.uri),
                                 label="load %s" % res.substitution.resolved, fatal=True,
                                 expect=Expectation(path=path, values={"name": res.substitution.resolved})))
            preview.append("load %s%s" % (res.substitution.resolved,
                                          "" if res.substitution.cls == "exact" else " (%s)" % res.substitution.cls))
            params: Dict[str, Any] = dict(spec.get("params") or {})
            if params:
                ops.append(Operation(op_id="op%03d" % (len(ops) + 1), op="device.set_parameters", impact="modify",
                                     args=dict(target, device_index={"$from": load_id, "key": "new_device_index"},
                                               values=params), label="  parameters"))
        if not ops:
            return error("device.not_found", "None of the devices were found: %s" % "; ".join(unmet), category="capability")
        return SERVICE.submit_ops("insert %s" % ", ".join(str(d.get("name")) for d in devices), ops, preview, mode, subs, unmet,
                                 context={"mode": mode})
