"""FakeAdapter: an in-memory Live set for tests and engine development (A11).

It simulates only behaviour verified in real Live (docs/LIVE_API_NOTES.md):
- instruments are inserted at the front of a device chain, effects at the end;
- locator names cannot be set on Live 11 (cues are numbered);
- deleting a track/return checks the expected name, like the Remote Script.
Failures can be injected per operation to exercise rollback.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Sequence

from aca.contracts.daw import (
    DawInfo, ErrorInfo, ObjectRef, Operation, OperationResult, ProbeResult, SceneState, SessionContext,
)


@dataclass
class FakeDevice:
    name: str
    type: int                                   # 1 instrument, 2 audio effect
    params: dict[str, float] = field(default_factory=lambda: {"Dry/Wet": 0.5})
    pads: list[dict[str, Any]] | None = None    # a Drum Rack's pads: [{note, name}]


@dataclass
class FakeClip:
    name: str
    length: float
    notes: int
    muted: bool = False
    note_list: list[dict[str, Any]] = field(default_factory=lambda: [])
    envelopes: dict[str, list[tuple[float, float]]] = field(default_factory=lambda: {})   # target key -> points


@dataclass
class FakeTrack:
    name: str
    kind: str = "midi"
    devices: list[FakeDevice] = field(default_factory=lambda: [])
    clips: dict[int, FakeClip] = field(default_factory=lambda: {})
    volume: float = 0.85
    arrangement: list[dict[str, Any]] = field(default_factory=lambda: [])   # {start, end, name}


# Pad layouts the fake reports for kits loaded by name (shaped like Live's Core kits: 16 pads from C1).
FAKE_KITS: dict[str, list[dict[str, Any]]] = {
    "Percussion Core Kit": [{"note": 36 + i, "name": n} for i, n in enumerate(
        ["Conga Low", "Clave", "Conga High", "Cowbell", "Conga Mute", "Egg Shaker", "Cabasa", "Bongo Low",
         "Triangle Mute", "Bongo High", "Triangle Open", "Wood Block", "Tamb Open", "Tamb Shake", "Vibra Slap", "Chimes"])],
    "808 Core Kit": [{"note": 36 + i, "name": n} for i, n in enumerate(          # as read on Live 11.3.22
        ["Bass Drum", "Rim Shot", "Snare Drum", "Hand Clap", "Low Conga", "Mid Conga", "Closed Hi Hat", "Hi Conga",
         "Low Tom", "Mid Tom", "Open Hi Hat", "Hi Tom", "Maracas", "Cymbal", "Cow Bell", "Claves"])],
}

DEFAULT_BROWSER: dict[str, int] = {     # name -> device type (1 instrument/kit, 2 effect)
    "Drift": 1, "Simpler": 1, "Operator": 1, "Drum Rack": 1, "808 Core Kit.adg": 1,
    "Reverb": 2, "Echo": 2, "Delay": 2, "EQ Eight": 2, "Compressor": 2, "Glue Compressor": 2,
    "Auto Filter": 2, "Saturator": 2,
}


class FakeAdapter:
    name = "fake"

    def __init__(self, browser: dict[str, int] | None = None, live_version: str = "11.3.22"):
        self.browser = dict(DEFAULT_BROWSER if browser is None else browser)
        self.live_version = live_version
        self.tracks: list[FakeTrack] = [FakeTrack("1-MIDI"), FakeTrack("2-MIDI"),
                                        FakeTrack("3-Audio", "audio"), FakeTrack("4-Audio", "audio")]
        self.returns: list[FakeTrack] = [FakeTrack("A-Reverb", "return", [FakeDevice("Reverb", 2)]),
                                         FakeTrack("B-Delay", "return", [FakeDevice("Delay", 2)])]
        self.scenes: list[str] = [""] * 8
        self.locators: list[tuple[float, str]] = []
        self.tempo = 120.0
        self.root_note = 0
        self.scale_name = "Major"
        self.song_length = 232.0                # beats; verified: no locator beyond this
        self.fail_ops: dict[str, int] = {}      # op -> fail on the Nth call (1-based)
        self.calls: list[str] = []
        self.misreport: set[str] = set()        # ops that report success but do nothing
        self.features: dict[str, bool | None] = {"clip_fire": True, "scene_fire": True, "stop_all_clips": True,
                                                 "clip_envelopes": True, "envelope_insert_step": True,
                                                 "arrangement_duplicate": True, "arrangement_delete": True,
                                                 "arrangement_clips": True}
        self.playing: dict[str, Any] = {"clips": [], "scene": None, "transport": False}

    # ── helpers ──────────────────────────────────────────────────────────
    def _track(self, kind: str, index: int) -> FakeTrack:
        pool = self.returns if kind == "return" else self.tracks
        if index < 0 or index >= len(pool):
            raise IndexError("%s index %d out of range" % (kind, index))
        return pool[index]

    def _scene_has_clips(self, index: int) -> bool:
        return any(index in t.clips for t in self.tracks)

    # ── DawAdapter ───────────────────────────────────────────────────────
    def probe(self) -> ProbeResult:
        return ProbeResult(adapter=self.name, connected=True,
                           daw=DawInfo(version=self.live_version, python="3.7.0", platform="darwin",
                                       bridge="FakeAdapter"),
                           commands=[])

    def supported_operations(self) -> set[str]:
        from aca.integrations.ableton_remote_script.adapter import _FEATURES  # pyright: ignore[reportPrivateUsage]
        from aca.integrations.port import OPERATIONS
        ops = set(OPERATIONS)
        return {op for op in ops if not any(self.features.get(f) is False for f in _FEATURES.get(op, ()))}

    def api_features(self) -> dict[str, Any]:
        return dict(self.features)

    def session(self) -> SessionContext:
        return SessionContext(tempo=self.tempo, root_note=self.root_note, scale_name=self.scale_name,
                              track_names=[t.name for t in self.tracks],
                              return_names=[r.name for r in self.returns],
                              scenes=[SceneState(index=i, name=n, has_clips=self._scene_has_clips(i))
                                      for i, n in enumerate(self.scenes)])

    def browse(self, query: str, categories: Sequence[str] | None = None, limit: int = 5) -> list[dict[str, Any]]:
        q = query.lower()
        hits: list[dict[str, Any]] = []
        for name in self.browser:
            base = name.rsplit(".", 1)[0].lower() if name.endswith((".adg", ".adv")) else name.lower()
            score = 3 if base == q else (2 if base.startswith(q) else (1 if q in base else 0))
            if score:
                hits.append({"name": name, "uri": "fake:" + name, "score": score})
        hits.sort(key=lambda h: -int(h["score"]))
        return hits[:limit]

    def overview(self) -> dict[str, Any]:
        def dev(i: int, d: FakeDevice) -> dict[str, Any]:
            return {"index": i, "name": d.name, "class_name": d.name, "type": "instrument" if d.type == 1 else "audio_effect",
                    "origin": "native", "parameter_count": len(d.params) + 1}
        def track(i: int, t: FakeTrack, kind: str) -> dict[str, Any]:
            return {"index": i, "name": t.name, "kind": kind if kind == "return" else t.kind, "is_grouped": False,
                    "group": None, "mute": False, "solo": False, "color_index": None,
                    "devices": [dev(j, d) for j, d in enumerate(t.devices)], "clips": sorted(t.clips),
                    "arrangement_clips": len(t.arrangement)}
        return {"set_name": None, "saved": False, "tempo": self.tempo, "time_signature": [4, 4],
                "root_note": self.root_note, "scale_name": self.scale_name, "is_playing": False,
                "song_length": self.song_length, "loop": {"on": False, "start": 0.0, "length": 16.0},
                "tracks": [track(i, t, "track") for i, t in enumerate(self.tracks)],
                "returns": [track(i, t, "return") for i, t in enumerate(self.returns)],
                "master": {"devices": []}, "scene_count": len(self.scenes),
                "cue_points": [{"name": n, "time": t} for t, n in self.locators],
                "selection": {"track": {"kind": "track", "index": 0, "name": self.tracks[0].name} if self.tracks else None,
                              "scene": 0, "clip_slot": None, "detail_clip": None}}

    def clip_notes(self, track_index: int, clip_index: int) -> list[dict[str, Any]]:
        return [dict(n) for n in self._track("track", track_index).clips[clip_index].note_list]

    def track_devices(self, track_kind: str, track_index: int, include_params: bool) -> dict[str, Any]:
        t = self._track(track_kind, track_index)
        devices: list[dict[str, Any]] = []
        for i, d in enumerate(t.devices):
            entry: dict[str, Any] = {"index": i, "name": d.name, "class_name": d.name,
                                     "type": "instrument" if d.type == 1 else "audio_effect"}
            if include_params:
                entry["parameters"] = [{"index": 0, "name": "Device On", "value": 1.0, "min": 0.0, "max": 1.0}] + [
                    {"index": j + 1, "name": k, "value": v, "min": 0.0, "max": 1.0} for j, (k, v) in enumerate(d.params.items())]
            devices.append(entry)
        return {"track_name": t.name, "devices": devices}

    def drum_pads(self, track_index: int) -> dict[str, Any]:
        t = self._track("track", track_index)
        for i, d in enumerate(t.devices):
            pads = d.pads if d.pads is not None else FAKE_KITS.get(d.name.rsplit(".", 1)[0])
            if pads is not None:
                return {"track_name": t.name, "device_index": i, "device_name": d.name, "pads": list(pads)}
        return {"track_name": t.name, "device_index": None, "pads": []}

    def inspect(self, queries: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
        return [self._inspect_one(q) for q in queries]

    def _inspect_one(self, query: dict[str, Any]) -> dict[str, Any]:
        path = list(query.get("path") or [])
        try:
            values: dict[str, Any] = {}
            if path[:1] in (["tracks"], ["return_tracks"]):
                track = self._track("return" if path[0] == "return_tracks" else "track", int(path[1]))
                if len(path) == 2:
                    values = {"name": track.name, "count:devices": len(track.devices), "has_midi_input": track.kind == "midi"}
                elif path[2] == "devices":
                    d = track.devices[int(path[3])]
                    values = {"name": d.name, "type": d.type}
                elif path[2] == "clip_slots":
                    clip = track.clips.get(int(path[3]))
                    if clip is None:
                        values = {"has_clip": False}
                    else:
                        values = {"has_clip": True, "name": clip.name, "length": clip.length,
                                  "muted": clip.muted, "count:notes": clip.notes, "has_envelopes": bool(clip.envelopes),
                                  "is_playing": [int(path[1]), int(path[3])] in self.playing["clips"]}
                elif path[2] == "arrangement_clips":
                    ac = track.arrangement[int(path[3])]
                    values = {"name": ac["name"], "start_time": ac["start"], "end_time": ac["end"]}
            elif path[:1] == ["scenes"]:
                values = {"name": self.scenes[int(path[1])]}
            elif path == []:
                values = {"tempo": self.tempo, "count:tracks": len(self.tracks),
                          "count:return_tracks": len(self.returns), "count:scenes": len(self.scenes),
                          "count:cue_points": len(self.locators)}
            wanted_props: list[str] = list(query.get("props") or [])
            wanted_counts: list[str] = list(query.get("counts") or [])
            props = set(wanted_props) | {"count:" + c for c in wanted_counts}
            if props:
                values = {k: v for k, v in values.items() if k in props}
            return {"ok": True, "values": values}
        except (IndexError, KeyError, ValueError) as e:
            return {"ok": False, "error": str(e)}

    def execute(self, op: Operation) -> OperationResult:
        started = time.monotonic()
        self.calls.append(op.op)
        n = self.calls.count(op.op)
        if self.fail_ops.get(op.op) == n:
            return OperationResult(op_id=op.op_id, op=op.op, status="failed",
                                   error=ErrorInfo(code="daw.rejected", category="daw",
                                                   message="injected failure on %s #%d" % (op.op, n)))
        if op.op in self.misreport:
            return OperationResult(op_id=op.op_id, op=op.op, status="succeeded", actual={})
        try:
            actual, created = self._apply(op.op, dict(op.args))
        except Exception as e:  # noqa: BLE001
            return OperationResult(op_id=op.op_id, op=op.op, status="failed",
                                   error=ErrorInfo(code="daw.rejected", category="daw", message=str(e)))
        return OperationResult(op_id=op.op_id, op=op.op, status="succeeded", actual=actual, created=created,
                               duration_ms=int((time.monotonic() - started) * 1000))

    def _apply_112(self, op: str, a: dict[str, Any]) -> tuple[dict[str, Any], list[ObjectRef]]:
        """Audition, clip envelopes and Arrangement placement, as the 1.12 Remote Script does them."""
        if op == "scene.fire":
            i = int(a.get("index", 0))
            self.playing = {"clips": [[ti, i] for ti, t in enumerate(self.tracks) if i in t.clips], "scene": i, "transport": True}
            return {"fired": i, "name": self.scenes[i]}, []
        if op == "playback.stop":
            self.playing = {"clips": [], "scene": None, "transport": False}
            return {"stopped": True}, []
        t = self._track("track", int(a["track_index"]))
        if op == "arrangement.delete_clip":
            for k, c in enumerate(t.arrangement):
                if abs(c["start"] - float(a["start_time"])) < 1e-6:
                    if a.get("expected_name") is not None and c["name"] != a["expected_name"]:
                        raise ValueError("not the expected clip")
                    t.arrangement.pop(k)
                    return {"deleted": True}, []
            raise ValueError("No Arrangement clip starts there")
        clip = t.clips.get(int(a["clip_index"]))
        if clip is None:
            raise ValueError("No clip in slot %s" % a["clip_index"])
        if op == "clip.fire":
            self.playing["clips"] = [c for c in self.playing["clips"] if c[0] != int(a["track_index"])] + [
                [int(a["track_index"]), int(a["clip_index"])]]
            self.playing["transport"] = True
            return {"fired": True, "clip": clip.name}, []
        key = repr(sorted(dict(a.get("target") or {}).items()))
        if op == "envelope.set":
            replaced = key in clip.envelopes
            if replaced and not a.get("replace"):
                raise ValueError("The clip already has automation for that parameter")
            clip.envelopes[key] = [(float(p[0]), float(str(p[1]).rstrip("%"))) for p in a["points"]]
            return {"parameter": key, "steps": len(a["points"]), "replaced": replaced}, []
        if op == "envelope.clear":
            existed = clip.envelopes.pop(key, None) is not None
            return {"cleared": existed}, []
        start = float(a["time"])
        end = start + clip.length
        for c in t.arrangement:
            if c["start"] < end - 1e-6 and c["end"] > start + 1e-6:
                raise ValueError("Arrangement already has '%s' there; nothing was placed" % c["name"])
        t.arrangement.append({"start": start, "end": end, "name": clip.name})
        t.arrangement.sort(key=lambda c: float(c["start"]))
        index = next(k for k, c in enumerate(t.arrangement) if c["start"] == start)
        self.song_length = max(self.song_length, end)
        return ({"index": index, "arrangement_index": index, "name": clip.name, "start_time": start, "end_time": end},
                [ObjectRef(kind="arrangement_clip", index=index, track_index=int(a["track_index"]), name=clip.name)])

    def _apply(self, op: str, a: dict[str, Any]) -> tuple[dict[str, Any], list[ObjectRef]]:
        if op == "song.set_properties":
            self.tempo = float(a.get("tempo", self.tempo))
            self.root_note = int(a.get("root_note", self.root_note))
            self.scale_name = str(a.get("scale_name", self.scale_name))
            return {"tempo": self.tempo, "root_note": self.root_note, "scale_name": self.scale_name}, []
        if op in ("track.create_midi", "track.create_audio"):
            t = FakeTrack("%d-%s" % (len(self.tracks) + 1, "MIDI" if op.endswith("midi") else "Audio"),
                          "midi" if op.endswith("midi") else "audio")
            self.tracks.append(t)
            i = len(self.tracks) - 1
            return {"index": i, "name": t.name}, [ObjectRef(kind="track", index=i, name=t.name)]
        if op == "return.create":
            t = FakeTrack(str(a.get("name") or "Return"), "return")
            self.returns.append(t)
            i = len(self.returns) - 1
            return {"index": i, "name": t.name}, [ObjectRef(kind="return", index=i, name=t.name)]
        if op == "track.set_properties":
            t = self._track(str(a.get("track_kind", "track")), int(a.get("track_index", 0)))
            if a.get("name") is not None:
                t.name = str(a["name"])
            if a.get("volume") is not None:
                t.volume = float(a["volume"])
            return {"name": t.name, "volume": t.volume}, []
        if op == "scene.create":
            self.scenes.append(str(a.get("name") or ""))
            i = len(self.scenes) - 1
            return {"index": i, "name": self.scenes[i]}, [ObjectRef(kind="scene", index=i, name=self.scenes[i])]
        if op == "scene.set_properties":
            i = int(a["index"])
            if a.get("name") is not None:
                self.scenes[i] = str(a["name"])
            return {"index": i, "name": self.scenes[i]}, []
        if op == "device.load":
            t = self._track(str(a.get("track_kind", "track")), int(a.get("track_index", 0)))
            name = str(a["uri"]).split(":", 1)[-1]
            kind = self.browser.get(name)
            if kind is None:
                raise ValueError("Browser item with URI '%s' not found" % a["uri"])
            before = len(t.devices)
            device = FakeDevice(name.rsplit(".", 1)[0] if name.endswith((".adg", ".adv")) else name, kind)
            index = 0 if kind == 1 else before            # verified: instruments go to the front
            t.devices.insert(index, device)
            return ({"loaded": True, "item_name": name, "devices_before": before, "new_device_index": index},
                    [ObjectRef(kind="device", index=index, track_index=int(a.get("track_index", 0)),
                               track_kind=a.get("track_kind", "track"), name=device.name)])
        if op == "device.set_parameters":
            t = self._track(str(a.get("track_kind", "track")), int(a.get("track_index", 0)))
            d = t.devices[int(a.get("device_index", 0))]
            values: dict[str, Any] = dict(a.get("values") or {})
            missing = [k for k in values if k not in d.params]
            return {"device": d.name, "missing": missing, "applied": [k for k in values if k in d.params]}, []
        if op == "clip.create_with_notes":
            t = self._track("track", int(a["track_index"]))
            i = int(a["clip_index"])
            while i >= len(self.scenes):
                self.scenes.append("")
            if i in t.clips and not a.get("replace"):
                raise ValueError("Clip slot already has a clip")
            raw_notes: list[dict[str, Any]] = list(a.get("notes") or [])
            given = [dict(n) for n in raw_notes]
            t.clips[i] = FakeClip(str(a.get("name") or ""), float(a.get("length", 4)), len(given), note_list=given)
            return ({"clip_index": i, "length": t.clips[i].length, "note_count": t.clips[i].notes},
                    [ObjectRef(kind="clip", index=i, track_index=int(a["track_index"]), name=t.clips[i].name)])
        if op == "clip.set_properties":
            clip = self._track("track", int(a["track_index"])).clips[int(a["clip_index"])]
            if a.get("muted") is not None:
                clip.muted = bool(a["muted"])
            return {"muted": clip.muted}, []
        if op == "locator.create_batch":
            created: list[dict[str, Any]] = []
            errors: list[dict[str, Any]] = []
            locators: list[dict[str, Any]] = list(a.get("locators") or [])
            for loc in locators:
                if float(loc["time"]) > self.song_length:
                    errors.append({"time": float(loc["time"]), "name": loc["name"],
                                   "error": "beyond the end of the Arrangement"})
                    continue
                number = str(len(self.locators) + 1)
                self.locators.append((float(loc["time"]), number))
                named = not self.live_version.startswith("11.")
                created.append({"name": loc["name"] if named else number, "time": float(loc["time"]),
                                "wanted_name": loc["name"], "named": named})
            return {"created": created, "errors": errors}, []
        if op == "track.duplicate":
            i = int(a["index"])
            if a.get("expected_name") is not None and self.tracks[i].name != a["expected_name"]:
                raise ValueError("Track %d is '%s', not '%s'; not duplicated" % (i, self.tracks[i].name, a["expected_name"]))
            src = self.tracks[i]
            copy = FakeTrack(src.name, src.kind, [FakeDevice(d.name, d.type) for d in src.devices],
                             {k: FakeClip(c.name, c.length, c.notes, c.muted) for k, c in src.clips.items()})
            self.tracks.insert(i + 1, copy)
            return {"index": i + 1, "name": copy.name}, [ObjectRef(kind="track", index=i + 1, name=copy.name)]
        if op == "clip.duplicate":
            t = self._track("track", int(a["track_index"]))
            i = int(a["clip_index"])
            target = i + 1
            while target in t.clips:
                target += 1
            while target >= len(self.scenes):
                self.scenes.append("")
            c = t.clips[i]
            t.clips[target] = FakeClip(c.name, c.length, c.notes, c.muted)
            return {"new_slots": [target]}, [ObjectRef(kind="clip", index=target, track_index=int(a["track_index"]))]
        if op in ("clip.fire", "scene.fire", "playback.stop", "envelope.set", "envelope.clear",
                  "arrangement.place_clip", "arrangement.delete_clip"):
            return self._apply_112(op, a)
        if op == "notes.replace":
            clip = self._track("track", int(a["track_index"])).clips[int(a["clip_index"])]
            new_notes: list[dict[str, Any]] = list(a.get("notes") or [])
            clip.note_list = [dict(n) for n in new_notes]
            clip.notes = len(clip.note_list)
            return {"note_count": clip.notes, "api": "extended"}, []
        if op == "device.insert_native":
            if not self.live_version.startswith("12."):
                raise ValueError("insert_device requires Live 12.3 or later")
            t = self._track(str(a.get("track_kind", "track")), int(a.get("track_index", 0)))
            t.devices.append(FakeDevice(str(a["name"]), 2))
            return {"new_device_index": len(t.devices) - 1}, []
        if op == "locator.delete_batch":
            raw_times: list[Any] = list(a.get("times") or [])
            times = {float(t) for t in raw_times}
            before = len(self.locators)
            self.locators = [loc for loc in self.locators if loc[0] not in times]
            return {"deleted": [{"time": t} for t in sorted(times)][: before - len(self.locators)], "errors": []}, []
        if op in ("track.delete", "return.delete"):
            pool = self.returns if op == "return.delete" else self.tracks
            i = int(a["index"])
            if a.get("expected_name") is not None and pool[i].name != a["expected_name"]:
                raise ValueError("%d is '%s', not '%s'; not deleted" % (i, pool[i].name, a["expected_name"]))
            pool.pop(i)
            return {"deleted": True}, []
        if op == "scene.delete":
            self.scenes.pop(int(a["index"]))
            for t in self.tracks:
                t.clips = {(k if k < int(a["index"]) else k - 1): v for k, v in t.clips.items() if k != int(a["index"])}
            return {"deleted": True}, []
        if op == "clip.delete":
            self._track("track", int(a["track_index"])).clips.pop(int(a["clip_index"]))
            return {"deleted": True}, []
        if op == "device.delete":
            t = self._track(str(a.get("track_kind", "track")), int(a.get("track_index", 0)))
            t.devices.pop(int(a["device_index"]))
            return {"deleted": True}, []
        raise ValueError("FakeAdapter does not implement %s" % op)
