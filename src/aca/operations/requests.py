"""Validate explicit change requests and turn them into an ExecutionPlan.

Used by plan_changes: a client asks for concrete operations ("rename track 2",
"delete track 5", "replace the notes of this clip"). Every request is checked
against a schema before planning; nothing unvalidated reaches Live, and no
operation outside the catalogue can be requested (no arbitrary code).
"""

from __future__ import annotations

import secrets
from typing import Any, Callable, Sequence, cast

from aca.contracts.daw import (
    AdapterCapabilities, ExecutionPlan, Expectation, ImpactLevel, Mode, Operation, SessionContext, Substitution,
    utcnow,
)
from aca.devices import DeviceKind, DeviceRegistry

Check = Callable[[Any], bool]


def _int(lo: int, hi: int) -> Check:
    return lambda v: isinstance(v, int) and not isinstance(v, bool) and lo <= v <= hi


def _num(lo: float, hi: float) -> Check:
    return lambda v: isinstance(v, (int, float)) and not isinstance(v, bool) and lo <= float(v) <= hi


def _str(max_len: int = 200) -> Check:
    return lambda v: isinstance(v, str) and 0 < len(v) <= max_len


def _nonempty_list(v: Any) -> bool:
    return isinstance(v, list) and len(cast("list[Any]", v)) > 0


_BOOL: Check = lambda v: isinstance(v, bool)  # noqa: E731
_KIND: Check = lambda v: v in ("track", "return", "master")  # noqa: E731
_TRACK = _int(0, 999)
_SLOT = _int(0, 999)


def _TARGET(v: Any) -> bool:
    """Envelope target: {kind: mixer, param: volume|panning} | {kind: send, index} | {kind: device, device_index, parameter}."""
    if not isinstance(v, dict):
        return False
    t = cast("dict[str, Any]", v)
    kind = t.get("kind")
    if kind == "mixer":
        return t.get("param") in ("volume", "panning")
    if kind == "send":
        return _int(0, 11)(t.get("index"))
    if kind == "device":
        dev = t.get("device_index")
        return (_int(0, 99)(dev) or isinstance(dev, dict)) and _str(80)(t.get("parameter"))
    return False


def _POINTS(v: Any) -> bool:
    if not isinstance(v, list) or not 2 <= len(cast("list[Any]", v)) <= 64:
        return False
    for p in cast("list[Any]", v):
        if not isinstance(p, (list, tuple)) or len(cast("list[Any]", p)) != 2:
            return False
        t, val = cast("list[Any]", p)
        if not _num(0, 100000)(t):
            return False
        if not (_num(-1e6, 1e6)(val) or (isinstance(val, str) and val.strip().endswith("%"))):
            return False
    return True

NOTE_FIELDS: dict[str, Check] = {
    "pitch": _int(0, 127), "start_time": _num(0, 100000), "duration": _num(1e-4, 100000),
    "velocity": _num(1, 127), "mute": _BOOL, "probability": _num(0, 1),
    "velocity_deviation": _num(-127, 127), "release_velocity": _num(0, 127),
}

# op -> (required fields, optional fields, impact)
def _int_list(v: Any) -> bool:
    return isinstance(v, list) and all(isinstance(i, int) for i in v)  # pyright: ignore[reportUnknownVariableType]


SCHEMAS: dict[str, tuple[dict[str, Check], dict[str, Check], ImpactLevel]] = {
    "song.set_properties": ({}, {"tempo": _num(20, 999), "signature_numerator": _int(1, 99),
                                 "signature_denominator": lambda v: v in (1, 2, 4, 8, 16),
                                 "root_note": _int(0, 11), "scale_name": _str(40)}, "modify"),
    "track.create_midi": ({}, {"index": _int(-1, 999)}, "create"),
    "track.create_audio": ({}, {"index": _int(-1, 999)}, "create"),
    "track.set_properties": ({"track_index": _TRACK}, {"track_kind": _KIND, "name": _str(), "color_index": _int(0, 69),
                                                       "volume": _num(0, 1), "panning": _num(-1, 1), "mute": _BOOL,
                                                       "solo": _BOOL, "arm": _BOOL}, "modify"),
    "track.duplicate": ({"index": _TRACK, "expected_name": _str()}, {}, "create"),
    "track.delete": ({"index": _TRACK, "expected_name": _str()}, {}, "destructive"),
    "scene.create": ({}, {"index": _int(-1, 999), "name": _str(), "tempo": _num(20, 999)}, "create"),
    "scene.set_properties": ({"index": _SLOT}, {"name": _str(), "tempo": _num(20, 999), "color_index": _int(0, 69)}, "modify"),
    "scene.delete": ({"index": _SLOT}, {}, "destructive"),
    "clip.create_with_notes": ({"track_index": _TRACK, "clip_index": _SLOT, "length": _num(0.25, 4096)},
                               {"notes": lambda v: isinstance(v, list), "name": _str()}, "create"),
    "clip.set_properties": ({"track_index": _TRACK, "clip_index": _SLOT},
                            {"name": _str(), "looping": _BOOL, "loop_start": _num(0, 100000), "loop_end": _num(0, 100000),
                             "muted": _BOOL, "color_index": _int(0, 69), "launch_mode": _int(0, 3)}, "modify"),
    "clip.duplicate": ({"track_index": _TRACK, "clip_index": _SLOT}, {}, "create"),
    "envelope.set": ({"track_index": _TRACK, "clip_index": _SLOT, "target": _TARGET, "points": _POINTS},
                     {"replace": _BOOL, "resolution": _num(1 / 16, 4)}, "modify"),
    "envelope.clear": ({"track_index": _TRACK, "clip_index": _SLOT, "target": _TARGET}, {}, "destructive"),
    "arrangement.place_clip": ({"track_index": _TRACK, "clip_index": _SLOT, "time": _num(0, 1e6)}, {}, "create"),
    "arrangement.delete_clip": ({"track_index": _TRACK, "start_time": _num(0, 1e6)}, {"expected_name": lambda v: isinstance(v, str)},
                                "destructive"),
    "clip.delete": ({"track_index": _TRACK, "clip_index": _SLOT}, {}, "destructive"),
    "notes.replace": ({"track_index": _TRACK, "clip_index": _SLOT, "notes": lambda v: isinstance(v, list)}, {}, "destructive"),
    "drums.fit_pads": ({"track_index": _TRACK, "clip_indexes": _int_list}, {}, "modify"),
    "device.load": ({"track_index": _TRACK, "name": _str()}, {"track_kind": _KIND, "category": _str(40)}, "create"),
    "device.insert_native": ({"track_index": _TRACK, "name": _str()}, {"track_kind": _KIND, "index": _int(0, 99)}, "create"),
    "device.set_parameters": ({"track_index": _TRACK, "device_index": _int(0, 99), "values": lambda v: isinstance(v, dict)},
                              {"track_kind": _KIND}, "modify"),
    "device.delete": ({"track_index": _TRACK, "device_index": _int(0, 99)}, {"track_kind": _KIND}, "destructive"),
    "locator.create_batch": ({"locators": _nonempty_list}, {}, "create"),
    "locator.delete_batch": ({"times": _nonempty_list}, {}, "destructive"),
}


def validate(requests: Sequence[dict[str, Any]]) -> list[str]:
    errors: list[str] = []
    if not requests:
        return ["no operations requested"]
    if len(requests) > 200:
        errors.append("too many operations in one plan (max 200)")
    for i, req in enumerate(requests):
        op = req.get("op")
        args: dict[str, Any] = dict(req.get("args") or {})
        if op not in SCHEMAS:
            errors.append("#%d: unknown operation %r (allowed: %s)" % (i, op, ", ".join(sorted(SCHEMAS))))
            continue
        required, optional, _ = SCHEMAS[str(op)]
        for key, check in required.items():
            if key not in args:
                errors.append("#%d %s: missing %s" % (i, op, key))
            elif not check(args[key]):
                errors.append("#%d %s: invalid %s=%r" % (i, op, key, args[key]))
        for key, value in args.items():
            if key in required:
                continue
            if key not in optional:
                errors.append("#%d %s: unexpected field %s" % (i, op, key))
            elif not optional[key](value):
                errors.append("#%d %s: invalid %s=%r" % (i, op, key, value))
        notes: list[Any] = list(args.get("notes") or [])
        for j, note in enumerate(notes):
            if not isinstance(note, dict):
                errors.append("#%d %s: note %d is not an object" % (i, op, j))
                continue
            note_d: dict[str, Any] = note  # pyright: ignore[reportUnknownVariableType]
            for key in ("pitch", "start_time", "duration"):
                if key not in note_d:
                    errors.append("#%d %s: note %d missing %s" % (i, op, j, key))
            for key, value in note_d.items():
                check = NOTE_FIELDS.get(str(key))
                if check is None:
                    errors.append("#%d %s: note %d unexpected field %s" % (i, op, j, key))
                elif not check(value):
                    errors.append("#%d %s: note %d invalid %s=%r" % (i, op, j, key, value))
    return errors


def _expect(op: str, args: dict[str, Any]) -> Expectation | None:
    kind = str(args.get("track_kind", "track"))
    base: list[str | int] = ["return_tracks" if kind == "return" else "tracks", int(args.get("track_index", args.get("index", 0)))]
    if op in ("track.create_midi", "track.create_audio", "track.duplicate"):
        return Expectation(path=["tracks", "$index"], description="track exists where Live reports it")
    if op == "track.set_properties" and "name" in args:
        return Expectation(path=base, values={"name": args["name"]}, description="track renamed")
    if op == "scene.set_properties" and "name" in args:
        return Expectation(path=["scenes", int(args["index"])], values={"name": args["name"]}, description="scene renamed")
    if op == "song.set_properties" and "tempo" in args:
        return Expectation(path=[], values={"tempo": float(args["tempo"])}, description="tempo")
    if op == "clip.create_with_notes":
        return Expectation(path=["tracks", int(args["track_index"]), "clip_slots", int(args["clip_index"]), "clip"],
                           values={"length": float(args["length"])}, description="clip created")
    if op == "envelope.set":
        return Expectation(path=["tracks", int(args["track_index"]), "clip_slots", int(args["clip_index"]), "clip"],
                           values={"has_envelopes": True}, description="clip has automation")
    if op == "arrangement.place_clip":
        return Expectation(path=["tracks", int(args["track_index"]), "arrangement_clips", "$index"],
                           values={"start_time": float(args["time"])}, description="clip placed in the Arrangement")
    if op == "clip.set_properties":
        values = {k: args[k] for k in ("name", "muted", "looping") if k in args}
        if values:
            return Expectation(path=["tracks", int(args["track_index"]), "clip_slots", int(args["clip_index"]), "clip"],
                               values=values, description="clip properties")
    return None


def plan_requests(requests: Sequence[dict[str, Any]], session: SessionContext, caps: AdapterCapabilities,
                  registry: DeviceRegistry, adapter_name: str, mode: Mode = "copilot") -> ExecutionPlan | list[str]:
    """Validated plan, or a list of problems (nothing planned)."""
    problems = validate(requests)
    for i, req in enumerate(requests):
        entry = caps.entries.get(str(req.get("op")))
        if req.get("op") in SCHEMAS and (entry is None or not entry.available):
            problems.append("#%d %s is not available here: %s" % (i, req.get("op"), entry.reason if entry else "unknown"))
    if problems:
        return problems
    ops: list[Operation] = []
    preview: list[str] = []
    subs: list[Substitution] = []
    unmet: list[str] = []
    for i, req in enumerate(requests):
        op = str(req["op"])
        args: dict[str, Any] = dict(req.get("args") or {})
        impact = SCHEMAS[op][2]
        label = "%s %s" % (op, ", ".join("%s=%s" % (k, v) for k, v in args.items() if k not in ("notes", "values", "locators")))
        if op == "device.load":
            kind: DeviceKind = "audio_effect" if args.get("category") == "audio_effects" else "instrument"
            if args.get("category") == "drums":
                kind = "drum_kit"
            res = registry.resolve("track %s" % args["track_index"], kind, [str(args["name"])],
                                   [str(args["category"])] if args.get("category") else None)
            subs.append(res.substitution)
            if res.substitution.uri is None:
                unmet.append("%s: %s not found" % (label, args["name"]))
                continue
            args = {"track_index": args["track_index"], "track_kind": args.get("track_kind", "track"),
                    "uri": res.substitution.uri}
            label = "load %s on track %s" % (res.substitution.resolved, args["track_index"])
            ops.append(Operation(op_id="op%03d" % (i + 1), op=op, args=args, label=label, impact=impact, fatal=True,
                                 expect=Expectation(path=["return_tracks" if args["track_kind"] == "return" else "tracks",
                                                          int(args["track_index"]), "devices", "$new_device_index"],
                                                    values={"name": res.substitution.resolved},
                                                    description="device loaded")))
            preview.append(("[%s] " % impact) + label)
            continue
        ops.append(Operation(op_id="op%03d" % (i + 1), op=op, args=args, label=label, impact=impact,
                             fatal=True, expect=_expect(op, args)))
        preview.append(("[%s] " % impact) + label + (" (cannot be undone automatically)" if impact == "destructive" else ""))
    return finalize_plan("requested changes", ops, preview, subs, unmet, session, adapter_name, mode)


def finalize_plan(title: str, ops: list[Operation], preview: list[str], subs: list[Substitution], unmet: list[str],
                  session: SessionContext, adapter_name: str, mode: Mode,
                  allow_substitutions: bool = False) -> ExecutionPlan:
    """Approval rules (D15) applied by the server, whatever the client asked for."""
    destructive = [o for o in ops if o.impact == "destructive"]
    reasons: list[str] = []
    if mode in ("guided", "copilot"):
        reasons.append("%s mode: review the changes first" % mode)
    if destructive:
        reasons.append("%d destructive change(s): approve with confirm=true" % len(destructive))
    if any(s.cls in ("different", "missing") for s in subs) and not allow_substitutions:
        reasons.append("some requested sounds or devices were not found exactly")
    return ExecutionPlan(
        plan_id="plan_" + secrets.token_hex(6), title=title, expires_at=utcnow() + _ttl(),
        session_fingerprint=session.fingerprint, adapter=adapter_name, operations=ops, substitutions=subs,
        unmet=unmet, preview=preview, requires_approval=bool(reasons), requires_confirm=bool(destructive),
        approval_reasons=reasons)


def _ttl():  # same TTL as generated plans
    from aca.operations import PLAN_TTL
    return PLAN_TTL
