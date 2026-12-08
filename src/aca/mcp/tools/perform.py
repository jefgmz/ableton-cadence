"""Audition, transition automation and scenes-to-Arrangement.

Audition only changes playback (never the set) and reads the playing state back. Everything else is
a plan: previewed, approved per mode, verified by read-back and undoable. Each tool is available only
when this Live reports the API it needs (api_probe), and says so when it isn't.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from mcp.server.fastmcp import FastMCP

from aca.contracts.daw import Operation
from aca.integrations.port import DawAdapter
from aca.mcp.results import Result, error, read_ok
from aca.mcp.service import SERVICE
from aca.mcp.tools.creative import MODE

TRANSITIONS = ("filter_sweep_up", "filter_sweep_down", "fade_in", "fade_out")
FILTER_NAMES = ("auto filter",)


def _vals(answer: Dict[str, Any]) -> Dict[str, Any]:
    raw: Any = answer.get("values") or {}
    return dict(raw)


def _live() -> tuple[DawAdapter, Any] | Result:
    return SERVICE.connected()


def _unavailable(caps: Any, op: str, what: str) -> Optional[Result]:
    if caps.available(op):
        return None
    entry = caps.entries.get(op)
    reason = entry.reason if entry and entry.reason else "this Live does not report the API it needs"
    return error("capability.unavailable", "%s is not available here: %s" % (what, reason), category="capability",
                 alternatives=["Update the Remote Script (cadence-install) and reload Live",
                               "get_capabilities shows what this setup supports"])


def _clip_info(adapter: DawAdapter, track_index: int, clip_index: int) -> Dict[str, Any] | Result:
    try:
        [info] = adapter.inspect([{"path": ["tracks", track_index, "clip_slots", clip_index, "clip"],
                                   "props": ["name", "length", "is_midi_clip"]}])
    except Exception as e:  # noqa: BLE001
        return error("input.invalid", "Could not read that clip: %s" % e)
    if not info.get("ok"):
        return error("input.invalid", "No clip at track %d, slot %d (%s)" % (track_index, clip_index, info.get("error")))
    return _vals(info)


def register(mcp: FastMCP) -> None:
    # ── audition ─────────────────────────────────────────────────────────
    @mcp.tool()
    def audition(track_index: int = -1, clip_index: int = -1, scene_index: int = -1) -> Result:
        """Listen before approving: launch one clip (track_index + clip_index) or a whole scene (scene_index).
        Changes playback only; nothing in the set is modified. Stop with stop_audition."""
        live = _live()
        if isinstance(live, dict):
            return live
        adapter, caps = live
        if scene_index >= 0:
            blocked = _unavailable(caps, "scene.fire", "Launching scenes")
            if blocked:
                return blocked
            op = Operation(op_id="aud001", op="scene.fire", args={"index": scene_index}, label="launch scene", impact="modify")
        elif track_index >= 0 and clip_index >= 0:
            blocked = _unavailable(caps, "clip.fire", "Launching clips")
            if blocked:
                return blocked
            op = Operation(op_id="aud001", op="clip.fire", args={"track_index": track_index, "clip_index": clip_index},
                           label="launch clip", impact="modify")
        else:
            return error("input.invalid", "Give scene_index, or track_index and clip_index")
        res = adapter.execute(op)
        if res.status != "succeeded":
            return error(res.error.code if res.error else "daw.rejected", res.error.message if res.error else "failed",
                         category="daw")
        state: Dict[str, Any] = {}
        if op.op == "clip.fire":
            try:
                [back] = adapter.inspect([{"path": ["tracks", track_index, "clip_slots", clip_index, "clip"],
                                           "props": ["is_playing", "is_triggered"]}])
                state = _vals(back)
            except Exception:  # noqa: BLE001
                state = {}
        verified = bool(state.get("is_playing") or state.get("is_triggered")) if state else None
        msg = "Launched; it starts at the next quantization point. Nothing in the set changed."
        return read_ok(msg, {"fired": res.actual, "playing_state": state, "verified": verified})

    @mcp.tool()
    def stop_audition(stop_transport: bool = True) -> Result:
        """Stop the clips launched for listening (and the transport). Changes playback only."""
        live = _live()
        if isinstance(live, dict):
            return live
        adapter, caps = live
        blocked = _unavailable(caps, "playback.stop", "Stopping playback")
        if blocked:
            return blocked
        res = adapter.execute(Operation(op_id="aud002", op="playback.stop", args={"stop_transport": stop_transport},
                                        label="stop", impact="modify"))
        if res.status != "succeeded":
            return error("daw.rejected", res.error.message if res.error else "failed", category="daw")
        return read_ok("Stopped.", res.actual)

    # ── transition automation ────────────────────────────────────────────
    @mcp.tool(description="Automation for a transition, written as a clip envelope on one Session clip: filter_sweep_up / "
              "filter_sweep_down (adds an Auto Filter to the track if it has none) or fade_in / fade_out (track volume). "
              "start_beat / end_beat inside the clip (default: the whole clip). Planned, approved, verified and undoable. "
              "Session clip envelopes only; Arrangement automation is not available through Live's API. " + MODE)
    def add_transition_automation(kind: str, track_index: int, clip_index: int, start_beat: float = 0.0,
                                  end_beat: float = -1.0, replace: bool = False, mode: Optional[str] = None) -> Result:
        if kind not in TRANSITIONS:
            return error("input.invalid", "kind must be one of %s" % ", ".join(TRANSITIONS))
        live = _live()
        if isinstance(live, dict):
            return live
        adapter, caps = live
        blocked = _unavailable(caps, "envelope.set", "Clip automation")
        if blocked:
            return blocked
        info = _clip_info(adapter, track_index, clip_index)
        if "success" in info:
            return info
        length = float(info.get("length") or 4.0)
        end = length if end_beat < 0 else min(length, end_beat)
        if not 0 <= start_beat < end:
            return error("input.invalid", "start_beat must be before end_beat, inside the clip (0-%g beats)" % length)
        requests: List[Dict[str, Any]] = []
        if kind.startswith("filter"):
            devices = adapter.track_devices("track", track_index, False).get("devices", [])
            found = next((d for d in devices if str(d.get("name", "")).lower() in FILTER_NAMES), None)
            if found is not None:
                device_index: Any = int(found["index"])
            else:
                requests.append({"op": "device.load", "args": {"track_index": track_index, "name": "Auto Filter",
                                                               "category": "audio_effects"}})
                device_index = {"$from": "op001", "key": "new_device_index"}
            target: Dict[str, Any] = {"kind": "device", "device_index": device_index, "parameter": "Frequency"}
            values = ("15%", "95%") if kind == "filter_sweep_up" else ("95%", "15%")
        else:
            try:
                [vol] = adapter.inspect([{"path": ["tracks", track_index, "mixer_device", "volume"], "props": ["value"]}])
                level = float(_vals(vol).get("value", 0.85))
            except Exception:  # noqa: BLE001
                level = 0.85
            target = {"kind": "mixer", "param": "volume"}
            values = (0.0, level) if kind == "fade_in" else (level, 0.0)
        points = [[start_beat, values[0]], [end, values[1]]]
        requests.append({"op": "envelope.set", "args": {"track_index": track_index, "clip_index": clip_index,
                                                         "target": target, "points": points, "replace": replace}})
        out = SERVICE.change(requests, mode, title="%s on '%s'" % (kind.replace("_", " "), info.get("name") or "clip"))
        out["data"] = dict(out.get("data") or {}, automation={"kind": kind, "points": points, "target": target,
                                                              "note": "Ramps are written as small steps"})
        if replace:
            out["warnings"] = list(out.get("warnings", [])) + ["replace=true overwrites existing automation for that "
                                                               "parameter; undo cannot bring the old automation back"]
        return out

    # ── scenes to Arrangement ────────────────────────────────────────────
    @mcp.tool(description="Lay your scenes out in the Arrangement in order, one section per scene, with a locator per "
              "section. Each section is as long as its longest clip; shorter clips repeat to fill it. Starts after any "
              "existing Arrangement content (never overlaps it). scenes: indices in the order you want (default: every "
              "scene with clips). Planned, approved, verified and undoable. " + MODE)
    def arrange_scenes(scenes: Optional[List[int]] = None, start_bar: int = -1, add_locators: bool = True,
                       mode: Optional[str] = None) -> Result:
        live = _live()
        if isinstance(live, dict):
            return live
        adapter, caps = live
        blocked = _unavailable(caps, "arrangement.place_clip", "Placing clips in the Arrangement")
        if blocked:
            return blocked
        o = adapter.overview()
        tracks: List[Dict[str, Any]] = list(o.get("tracks", []))
        sig = list(o.get("time_signature") or [4, 4])
        bar = int(sig[0]) * 4.0 / int(sig[1])
        used = sorted({int(s) for t in tracks for s in t.get("clips", [])})
        order = list(scenes) if scenes else used
        missing = [s for s in order if s not in used]
        if missing or not order:
            return error("input.invalid", "No clips in scene(s) %s" % (missing or "any"), alternatives=["Scenes with clips: %s" % used])
        queries: List[Dict[str, Any]] = []
        slots: List[tuple[int, int]] = []
        for t in tracks:
            for s in t.get("clips", []):
                if int(s) in order:
                    slots.append((int(t["index"]), int(s)))
                    queries.append({"path": ["tracks", int(t["index"]), "clip_slots", int(s), "clip"], "props": ["length", "name"]})
        arr_q = [(int(t["index"]), k) for t in tracks for k in range(int(t.get("arrangement_clips") or 0))]
        queries += [{"path": ["tracks", ti, "arrangement_clips", k], "props": ["end_time"]} for ti, k in arr_q]
        answers = adapter.inspect(queries)
        lengths = {slot: float(_vals(a).get("length") or 0) for slot, a in zip(slots, answers[: len(slots)])}
        names = {slot: str(_vals(a).get("name") or "") for slot, a in zip(slots, answers[: len(slots)])}
        existing_end = max([float(_vals(a).get("end_time") or 0) for a in answers[len(slots):]] + [0.0])
        if start_bar >= 0:
            cursor = start_bar * bar
            if cursor < existing_end - 1e-6:
                return error("input.invalid", "Bar %d is inside existing Arrangement material (it ends at bar %d)" % (
                    start_bar + 1, int(existing_end // bar) + 1), alternatives=["Leave start_bar out to start after it"])
        else:
            cursor = float(-(-existing_end // bar) * bar)            # next bar line after existing content
        scene_names: List[str] = []
        try:
            answers2 = adapter.inspect([{"path": ["scenes", s], "props": ["name"]} for s in order])
            scene_names = [str(_vals(a).get("name") or "") for a in answers2]
        except Exception:  # noqa: BLE001
            scene_names = ["" for _ in order]
        requests: List[Dict[str, Any]] = []
        layout: List[Dict[str, Any]] = []
        locators: List[Dict[str, Any]] = []
        for s, sname in zip(order, scene_names):
            in_scene = [(ti, si) for ti, si in slots if si == s and lengths.get((ti, si), 0) > 0]
            section = max(lengths[x] for x in in_scene)
            section = float(-(-section // bar) * bar)
            for ti, si in in_scene:
                t = 0.0
                while t < section - 1e-6:
                    requests.append({"op": "arrangement.place_clip", "args": {"track_index": ti, "clip_index": si, "time": cursor + t}})
                    t += lengths[(ti, si)]
            label = sname.strip() or "Scene %d" % (s + 1)
            layout.append({"scene": s, "name": label, "start_bar": int(cursor // bar) + 1, "bars": int(section // bar),
                           "tracks": [names.get(x) or "track %d" % x[0] for x in in_scene]})
            locators.append({"name": label, "time": cursor})
            cursor += section
        if len(requests) > 190:
            return error("input.invalid", "That is %d clip placements; arrange fewer scenes at a time (max about 190)" % len(requests))
        if add_locators:
            requests.append({"op": "locator.create_batch", "args": {"locators": locators}})
        out = SERVICE.change(requests, mode, title="arrange %d scene(s)" % len(order))
        out["data"] = dict(out.get("data") or {}, arrangement={"sections": layout, "ends_at_bar": int(cursor // bar) + 1})
        out["warnings"] = list(out.get("warnings", [])) + (
            ["On Live 11, locators are numbered; Live's API cannot name them there"] if add_locators else [])
        return out
