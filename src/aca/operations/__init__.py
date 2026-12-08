"""Operation engine (docs/architecture/OPERATION_MODEL.md).

plan_operations: build steps (from the template engine) + session + device
    registry -> ExecutionPlan with typed operations, expectations,
    substitutions and approval requirements.
PlanStore: plans awaiting approval, with TTL and session fingerprint.
execute: run an approved plan through a DawAdapter, verify each operation by
    read-back, and on a fatal failure undo exactly what the plan did.
"""

from __future__ import annotations

import re

import secrets
import time
import threading
from datetime import timedelta
from typing import Any, Sequence

from aca.contracts.daw import (
    ErrorInfo, ExecutionPlan, ExecutionReport, Expectation, Mode, ObjectRef, Operation, OperationResult,
    SessionContext, Substitution, utcnow,
)
from aca.devices import DeviceKind, DeviceRegistry
from aca.integrations.port import DawAdapter
from aca.operations import journal

PLAN_TTL = timedelta(minutes=10)

_COMMAND_TO_OP = {
    "set_song_properties": "song.set_properties",
    "create_return_track": "return.create",
    "set_track_properties": "track.set_properties",
    "create_midi_track": "track.create_midi",
    "create_audio_track": "track.create_audio",
    "create_locators": "locator.create_batch",
    "create_clip_with_notes": "clip.create_with_notes",
    "set_clip_properties": "clip.set_properties",
    "fit_drum_pads": "drums.fit_pads",
}
_FATAL = {"track.create_midi", "track.create_audio", "return.create", "scene.create"}


def _track_path(kind: str, index: int) -> list[str | int]:
    return ["return_tracks" if kind == "return" else "tracks", index]


# ── planning ─────────────────────────────────────────────────────────────

class _Planner:
    def __init__(self, session: SessionContext, registry: DeviceRegistry):
        self.session = session
        self.registry = registry
        self.ops: list[Operation] = []
        self.subs: list[Substitution] = []
        self.unmet: list[str] = []
        self.preview: list[str] = []
        self.scene_count = len(session.scenes)
        self.track_names: dict[tuple[str, int], str] = {}
        self._n = 0

    def add(self, op: str, args: dict[str, Any], label: str, impact: str = "create",
            expect: Expectation | None = None) -> str:
        self._n += 1
        op_id = "op%03d" % self._n
        self.ops.append(Operation(op_id=op_id, op=op, args=args, label=label, impact=impact,  # type: ignore[arg-type]
                                  fatal=op in _FATAL, expect=expect))
        return op_id

    def command(self, step: dict[str, Any]) -> None:
        op = _COMMAND_TO_OP.get(str(step["command"]))
        params: dict[str, Any] = dict(step.get("params") or {})
        label = str(step.get("label", "")).strip()
        if op is None:
            self.unmet.append("unsupported build step: %s" % step["command"])
            return
        expect: Expectation | None = None
        impact = "create"
        if op == "song.set_properties":
            impact = "modify"
            if params.get("tempo") is not None:
                expect = Expectation(path=[], values={"tempo": float(params["tempo"])}, description="song tempo")
        elif op == "track.set_properties":
            kind = str(params.get("track_kind", "track"))
            index = int(params.get("track_index", 0))
            values: dict[str, Any] = {}
            if params.get("name") is not None:
                values["name"] = params["name"]
                self.track_names[(kind, index)] = str(params["name"])
            expect = Expectation(path=_track_path(kind, index), values=values, description="track name") if values else None
        elif op == "clip.create_with_notes":
            path = ["tracks", int(params["track_index"]), "clip_slots", int(params["clip_index"]), "clip"]
            expect = Expectation(path=path, values={"length": float(params.get("length", 4))},  # type: ignore[arg-type]
                                 description="clip exists with length")
        elif op == "clip.set_properties":
            path = ["tracks", int(params["track_index"]), "clip_slots", int(params["clip_index"]), "clip"]
            values = {k: params[k] for k in ("muted", "name", "looping") if k in params}
            expect = Expectation(path=path, values=values, description="clip properties") if values else None  # type: ignore[arg-type]
        elif op in ("track.create_midi", "track.create_audio") and step.get("expect_index") is not None:
            expect = Expectation(path=["tracks", int(step["expect_index"])],
                                 values={"has_midi_input": op == "track.create_midi"}, description="track created")
        elif op == "return.create":
            expect = Expectation(path=["return_tracks", len(self.session.return_names)], values={"name": params.get("name")},
                                 description="return created")
        elif op == "drums.fit_pads":
            impact = "modify"
        self.add(op, params, label, impact=impact, expect=expect)
        self.preview.append(label)

    def scene(self, step: dict[str, Any]) -> None:
        params: dict[str, Any] = dict(step["params"])
        index = int(params["index"])
        while index >= self.scene_count:
            self.add("scene.create", {"index": -1}, "  new scene %d" % self.scene_count)
            self.scene_count += 1
        existing = self.session.scenes[index].name if index < len(self.session.scenes) else None
        impact = "modify" if existing is not None else "create"
        self.add("scene.set_properties", params, str(step.get("label", "")).strip(), impact=impact,
                 expect=Expectation(path=["scenes", index], values={"name": params.get("name")}, description="scene name"))
        self.preview.append(str(step.get("label", "")).strip())

    def device(self, step: dict[str, Any]) -> None:
        device: dict[str, Any] = dict(step["device"])
        target: dict[str, Any] = dict(step["target"])
        raw_candidates: list[Any] = list(device.get("candidates") or [])
        raw_categories: list[Any] = list(device.get("categories") or [])
        candidates = [str(c) for c in raw_candidates]
        categories = [str(c) for c in raw_categories]
        role_kind = "return" if target.get("track_kind") == "return" else "track"
        owner = self.track_names.get((role_kind, int(target.get("track_index", 0))), "track")
        kind: DeviceKind
        if "audio_effects" in categories or "midi_effects" in categories[:1]:
            kind = "audio_effect"
        elif "drums" in categories[:1]:
            kind = "drum_kit"
        else:
            kind = "instrument"
        res = self.registry.resolve(owner, kind, candidates, categories or None)
        sub = res.substitution
        self.subs.append(sub)
        if sub.cls == "missing" or sub.uri is None:
            self.unmet.append("%s: no %s found (%s)" % (owner, kind.replace("_", " "), ", ".join(candidates)))
            self.preview.append("  %s: skipped, nothing found" % owner)
            return
        path = _track_path(str(target.get("track_kind", "track")), int(target.get("track_index", 0)))
        load_id = self.add("device.load", dict(target, uri=sub.uri), "  %s: %s" % (owner, sub.resolved),
                           expect=Expectation(path=path + ["devices", "$new_device_index"],
                                              values={"name": sub.resolved}, description="device loaded"))
        self.preview.append("  %s: %s%s" % (owner, sub.resolved, "" if sub.cls == "exact" else " (%s)" % sub.cls))
        values: dict[str, Any] = dict(device.get("params") or {})
        if values:
            self.add("device.set_parameters",
                     dict(target, device_index={"$from": load_id, "key": "new_device_index"}, values=values),
                     "    parameters")


def plan_operations(title: str, steps: Sequence[dict[str, Any]], session: SessionContext,
                    registry: DeviceRegistry, adapter_name: str, mode: Mode = "copilot",
                    allow_substitutions: bool = False) -> ExecutionPlan:
    p = _Planner(session, registry)
    for step in steps:
        kind = step.get("op")
        if kind == "command":
            p.command(step)
        elif kind == "scene":
            p.scene(step)
        elif kind == "load_device":
            p.device(step)
        elif kind == "noop":
            p.preview.append(str(step.get("label", "")).strip())
    reasons: list[str] = []
    if mode in ("guided", "copilot"):
        reasons.append("%s mode: review the plan before it is built" % mode)
    significant = [s for s in p.subs if s.cls in ("different", "missing")]
    if significant and not allow_substitutions:
        reasons.append("%d sound substitution(s) change the character: %s" % (
            len(significant), "; ".join(s.note for s in significant)))
    destructive = [o for o in p.ops if o.impact == "destructive"]
    return ExecutionPlan(
        plan_id="plan_" + secrets.token_hex(6), title=title, expires_at=utcnow() + PLAN_TTL,
        session_fingerprint=session.fingerprint, adapter=adapter_name, operations=p.ops,
        substitutions=p.subs, unmet=p.unmet, preview=[line for line in p.preview if line],
        requires_approval=bool(reasons), requires_confirm=bool(destructive), approval_reasons=reasons,
    )


# ── approval store ───────────────────────────────────────────────────────

class PlanStore:
    def __init__(self) -> None:
        self._plans: dict[str, tuple[ExecutionPlan, dict[str, Any]]] = {}
        self._lock = threading.Lock()

    def put(self, plan: ExecutionPlan, context: dict[str, Any] | None = None) -> None:
        with self._lock:
            now = utcnow()
            self._plans = {k: v for k, v in self._plans.items() if v[0].expires_at > now}
            self._plans[plan.plan_id] = (plan, dict(context or {}))

    def take(self, plan_id: str) -> tuple[ExecutionPlan, dict[str, Any]] | ErrorInfo:
        with self._lock:
            entry = self._plans.get(plan_id)
            if entry is None:
                return ErrorInfo(code="approval.required", category="approval",
                                 message="Unknown plan_id; preview the plan first")
            if entry[0].expires_at <= utcnow():
                self._plans.pop(plan_id, None)
                return ErrorInfo(code="approval.expired", category="approval",
                                 message="This plan expired; preview it again")
            self._plans.pop(plan_id, None)  # a plan runs at most once
            return entry

    def peek(self, plan_id: str) -> ExecutionPlan | None:
        with self._lock:
            entry = self._plans.get(plan_id)
            return entry[0] if entry and entry[0].expires_at > utcnow() else None


STORE = PlanStore()
_EXECUTION_LOCK = threading.Lock()


# ── execution, verification, recovery ────────────────────────────────────

def _bind(args: dict[str, Any], results: dict[str, OperationResult]) -> dict[str, Any]:
    bound: dict[str, Any] = {}
    for key, value in args.items():
        if isinstance(value, dict) and "$from" in value:
            ref: dict[str, Any] = value  # pyright: ignore[reportUnknownVariableType]
            source = results.get(str(ref["$from"]))
            bound[key] = source.actual.get(str(ref["key"])) if source else None
        elif isinstance(value, dict):                     # one level down (e.g. an envelope target's device_index)
            bound[key] = _bind(value, results)  # pyright: ignore[reportUnknownArgumentType]
        else:
            bound[key] = value
    return bound


def _verify(adapter: DawAdapter, op: Operation, result: OperationResult) -> tuple[bool | None, list[str]]:
    if op.expect is None:
        return None, []
    path: list[Any] = []
    for part in op.expect.path:
        if part in ("$new_device_index", "$index"):
            idx = result.actual.get(part[1:])
            if idx is None:
                return None, ["position not reported"]
            path.append(int(idx))
        else:
            path.append(part)
    props = list(op.expect.values)
    try:
        [answer] = adapter.inspect([{"path": path, "props": props}])
    except Exception as e:  # noqa: BLE001
        return None, ["read-back failed: %s" % e]
    if not answer.get("ok"):
        return False, ["read-back: %s" % answer.get("error")]
    actual: dict[str, Any] = answer.get("values") or {}
    mismatches: list[str] = []
    for key, expected in op.expect.values.items():
        got = actual.get(key)
        if isinstance(expected, float) and isinstance(got, (int, float)):
            same = abs(float(got) - expected) < 1e-3
        elif key == "name" and path[:1] == ["return_tracks"] and isinstance(got, str) and isinstance(expected, str):
            # Live prefixes return names with their letter ("Room" reads back "C-Room"; verified on 11.3.22)
            same = got == expected or re.fullmatch(r"[A-Z]{1,2}-" + re.escape(expected), got) is not None
        else:
            same = got == expected
        if not same:
            mismatches.append("%s: expected %r, Live shows %r" % (key, expected, got))
    return not mismatches, mismatches


def _compensations(plan: ExecutionPlan, done: list[tuple[Operation, OperationResult]],
                   session: SessionContext) -> list[Operation]:
    """Undo exactly what this plan did, newest first; never touch pre-existing objects."""
    undo: list[Operation] = []
    created_tracks: dict[int, str | None] = {}
    created_returns: dict[int, str | None] = {}
    names: dict[tuple[str, int], str] = {}
    for op, res in done:
        for ref in res.created:
            if ref.kind == "track":
                created_tracks[ref.index] = ref.name
            elif ref.kind == "return":
                created_returns[ref.index] = ref.name
        if op.op == "track.set_properties" and op.args.get("name") is not None:
            names[(str(op.args.get("track_kind", "track")), int(op.args.get("track_index", 0)))] = str(op.args["name"])
    by_id = {op.op_id: res for op, res in done}
    for op, res in reversed(done):
        n = len(undo)
        op = op.model_copy(update={"args": _bind(op.args, by_id)})      # undo needs the real indices, not "$from"
        if op.op == "locator.create_batch":
            times = [c["time"] for c in res.actual.get("created", [])]
            if times:
                undo.append(Operation(op_id="undo%03d" % n, op="locator.delete_batch", args={"times": times},
                                      label="remove placed locators", impact="destructive"))
        elif op.op == "clip.create_with_notes" and int(op.args["track_index"]) not in created_tracks:
            undo.append(Operation(op_id="undo%03d" % n, op="clip.delete",
                                  args={"track_index": op.args["track_index"], "clip_index": op.args["clip_index"]},
                                  label="remove clip", impact="destructive"))
        elif op.op == "scene.create":
            for ref in res.created:
                undo.append(Operation(op_id="undo%03d" % n, op="scene.delete", args={"index": ref.index},
                                      label="remove added scene %d" % ref.index, impact="destructive"))
        elif op.op == "scene.set_properties":
            index = int(op.args["index"])
            if index < len(session.scenes):
                undo.append(Operation(op_id="undo%03d" % n, op="scene.set_properties",
                                      args={"index": index, "name": session.scenes[index].name},
                                      label="restore scene %d name" % index, impact="modify"))
        elif op.op == "song.set_properties":
            restore: dict[str, Any] = {}
            if session.tempo and "tempo" in op.args:
                restore["tempo"] = session.tempo
            if session.root_note is not None and "root_note" in op.args:
                restore["root_note"] = session.root_note
            if session.scale_name and "scale_name" in op.args:
                restore["scale_name"] = session.scale_name
            if restore:
                undo.append(Operation(op_id="undo%03d" % n, op="song.set_properties", args=restore,
                                      label="restore %s" % ", ".join(sorted(restore)), impact="modify"))
        elif (op.op in ("device.load", "device.insert_native") and res.actual.get("new_device_index") is not None
              and str(op.args.get("track_kind", "track")) == "track"
              and int(op.args.get("track_index", -1)) not in created_tracks):
            undo.append(Operation(op_id="undo%03d" % n, op="device.delete",
                                  args={"track_index": op.args["track_index"], "track_kind": "track",
                                        "device_index": int(res.actual["new_device_index"])},
                                  label="remove the device this plan loaded", impact="destructive"))
        elif op.op == "envelope.set" and not res.actual.get("replaced"):
            undo.append(Operation(op_id="undo%03d" % n, op="envelope.clear",
                                  args={k: op.args[k] for k in ("track_index", "clip_index", "target")},
                                  label="remove the automation written", impact="destructive"))
        elif op.op == "arrangement.place_clip" and res.actual.get("start_time") is not None:
            undo.append(Operation(op_id="undo%03d" % n, op="arrangement.delete_clip",
                                  args={"track_index": op.args["track_index"], "start_time": res.actual["start_time"],
                                        "expected_name": res.actual.get("name")},
                                  label="remove the Arrangement clip placed at %s" % res.actual["start_time"], impact="destructive"))
        elif op.op == "clip.duplicate":
            for ref in res.created:
                if ref.track_index is not None and ref.track_index not in created_tracks:
                    undo.append(Operation(op_id="undo%03d" % n, op="clip.delete",
                                          args={"track_index": ref.track_index, "clip_index": ref.index},
                                          label="remove duplicated clip", impact="destructive"))
        elif (op.op == "track.set_properties" and op.args.get("name") is not None
              and str(op.args.get("track_kind", "track")) == "track"
              and int(op.args.get("track_index", -1)) not in created_tracks
              and int(op.args.get("track_index", -1)) < len(session.track_names)):
            index = int(op.args["track_index"])
            undo.append(Operation(op_id="undo%03d" % n, op="track.set_properties",
                                  args={"track_kind": "track", "track_index": index, "name": session.track_names[index]},
                                  label="restore track %d name" % index, impact="modify"))
        elif op.op in ("track.create_midi", "track.create_audio", "return.create", "track.duplicate"):
            for ref in res.created:
                kind = "return" if ref.kind == "return" else "track"
                expected = names.get((kind, ref.index), ref.name)
                undo.append(Operation(op_id="undo%03d" % n, op="return.delete" if kind == "return" else "track.delete",
                                      args={"index": ref.index, "expected_name": expected},
                                      label="remove %s '%s'" % (kind, expected), impact="destructive"))
    return undo


def _fit_pads(adapter: DawAdapter, op: Operation) -> OperationResult:
    """drums.fit_pads: read the track's Drum Rack pads, move the General MIDI notes of the given clips onto the
    pads named for each voice, and read the clips back. Device knowledge (pad names), not a musical decision:
    the notes keep their timing and velocity; only the pad they trigger changes."""
    from aca.devices.drum_map import fit, voices_in
    started = time.monotonic()
    track = int(op.args["track_index"])
    slots = [int(i) for i in op.args.get("clip_indexes", [])]

    def done(status: str, actual: dict[str, Any], error: ErrorInfo | None = None) -> OperationResult:
        return OperationResult(op_id=op.op_id, op=op.op, status=status, actual=actual, error=error,  # type: ignore[arg-type]
                               duration_ms=int((time.monotonic() - started) * 1000))
    try:
        found = adapter.drum_pads(track)
    except Exception as e:  # noqa: BLE001 - an older Remote Script: report, never fail the build
        return done("succeeded", {"skipped": "drum pads cannot be read here (%s); notes stay General MIDI" % e,
                                  "readable": False})
    pads: list[dict[str, Any]] = list(found.get("pads") or [])
    if not pads:
        return done("succeeded", {"skipped": "no Drum Rack with loaded pads on this track; notes stay General MIDI",
                                  "readable": True})
    clips = {s: adapter.clip_notes(track, s) for s in slots}
    dmap = fit(pads, voices_in([n for ns in clips.values() for n in ns]), kit=str(found.get("device_name") or ""))
    changed: list[int] = []
    for s, notes in clips.items():
        new = dmap.remap(notes)
        if [n["pitch"] for n in new] == [n["pitch"] for n in notes]:
            continue
        res = adapter.execute(Operation(op_id=op.op_id + "_%d" % s, op="notes.replace",
                                        args={"track_index": track, "clip_index": s, "notes": new}))
        if res.status != "succeeded":
            return done("failed", {"clips_fitted": changed}, res.error)
        changed.append(s)
    return done("succeeded", {"kit": dmap.kit, "voices": dict(dmap.pads), "missing": list(dmap.missing),
                              "clips_fitted": changed, "pad_notes": sorted({int(p["note"]) for p in pads})})


def _verify_fit(adapter: DawAdapter, op: Operation, result: OperationResult) -> tuple[bool | None, list[str]]:
    if result.actual.get("skipped"):               # nothing to fit (True), or pads unreadable here (None)
        return (True if result.actual.get("readable") else None), []
    pad_notes = set(result.actual.get("pad_notes") or [])
    wrong: list[str] = []
    for s in op.args.get("clip_indexes", []):
        off = {int(n["pitch"]) for n in adapter.clip_notes(int(op.args["track_index"]), int(s))} - pad_notes
        if off:
            wrong.append("slot %d still has notes off the kit's pads: %s" % (int(s), sorted(off)))
    return not wrong, wrong


def execute(plan: ExecutionPlan, adapter: DawAdapter) -> ExecutionReport:
    with _EXECUTION_LOCK:
        session = adapter.session()
        if session.fingerprint != plan.session_fingerprint:
            return ExecutionReport(plan_id=plan.plan_id, status="refused", error=ErrorInfo(
                code="session.changed", category="conflict",
                message="The Live set changed since this plan was made; preview it again"))
        journal.record(plan.plan_id, "start", title=plan.title, operations=len(plan.operations))
        report = ExecutionReport(plan_id=plan.plan_id, status="completed")
        results: dict[str, OperationResult] = {}
        done: list[tuple[Operation, OperationResult]] = []
        for op in plan.operations:
            bound = op.model_copy(update={"args": _bind(op.args, results)})
            res = _fit_pads(adapter, bound) if bound.op == "drums.fit_pads" else adapter.execute(bound)
            if res.status == "succeeded":
                verified, mismatches = (_verify_fit(adapter, bound, res) if bound.op == "drums.fit_pads"
                                        else _verify(adapter, bound, res))
                res.verified, res.mismatches = verified, mismatches
                if verified is True:
                    report.verified_count += 1
                else:
                    report.unverified_count += 1
                if mismatches:
                    report.issues.append("%s: %s" % (op.label or op.op, "; ".join(mismatches)))
                done.append((bound, res))
            else:
                report.issues.append("%s: %s" % (op.label or op.op, res.error.message if res.error else "failed"))
            results[op.op_id] = res
            report.results.append(res)
            journal.record(plan.plan_id, "op", op=op.op, op_id=op.op_id, status=res.status,
                           verified=res.verified, args=bound.args,
                           error=res.error.model_dump() if res.error else None,
                           mismatches=res.mismatches or None)
            if res.status != "succeeded" and op.fatal:
                report.error = res.error
                _recover(plan, adapter, done, session, report)
                break
            if res.status == "succeeded" and op.op == "drums.fit_pads":
                if res.actual.get("missing"):
                    report.issues.append("%s has no pad for %s; those hits were left out" % (
                        res.actual.get("kit") or "The kit", ", ".join(str(v).replace("_", " ") for v in res.actual["missing"])))
            if res.status == "succeeded" and op.op == "locator.create_batch":
                for err in res.actual.get("errors", []):
                    report.issues.append("Locator %s at beat %s not placed: %s" % (
                        err.get("name", ""), err.get("time"), err.get("error")))
                unnamed = [c for c in res.actual.get("created", []) if not c.get("named", True)]
                if unnamed:
                    report.issues.append("Locators placed but Live's API cannot name them here: " + ", ".join(
                        "%s = %s" % (c["name"], c.get("wanted_name")) for c in unnamed))
        else:
            report.status = "completed_with_issues" if report.issues else "completed"
        journal.record(plan.plan_id, "end", status=report.status, verified=report.verified_count,
                       unverified=report.unverified_count)
        return report


def _recover(plan: ExecutionPlan, adapter: DawAdapter, done: list[tuple[Operation, OperationResult]],
             session: SessionContext, report: ExecutionReport) -> None:
    for undo in _compensations(plan, done, session):
        res = adapter.execute(undo)
        journal.record(plan.plan_id, "undo", op=undo.op, status=res.status, args=undo.args)
        (report.rolled_back if res.status == "succeeded" else report.left_behind).append(
            undo.label if res.status == "succeeded" else "%s (%s)" % (undo.label, res.error.message if res.error else "failed"))
    if session.root_note is None and any(op.op == "song.set_properties" and "root_note" in op.args for op, _ in done):
        report.issues.append("The song key was changed and could not be restored: the previous key "
                             "was not readable on this setup")
    report.status = "rolled_back" if not report.left_behind else "recovery_incomplete"


__all__ = ["plan_operations", "execute", "PlanStore", "STORE", "ObjectRef"]
