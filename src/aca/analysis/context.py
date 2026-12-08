"""Project context: everything the coach and the doctor may know about the open set, read-only.

gather() only calls read methods (overview, inspect, clip_notes). It is given a Reader, never a
full adapter, so analysis cannot change the project even by mistake.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Protocol, Sequence

MAX_CLIPS = 256
_DEFAULT_TRACK = re.compile(r"^\d+[- ](MIDI|Audio)$", re.IGNORECASE)
_ROLE_WORDS = [
    ("drums", ("drum", "kick", "snare", "hat", "perc", "beat", "kit", "clap", "808 kit", "break", "tom", "cymbal", "shaker")),
    ("bass", ("bass", "sub", "808", "low end", "rumble")),
    ("vocal", ("vox", "vocal", "voice", "sing", "rap", "adlib", "ad-lib", "choir")),
    ("pad", ("pad", "string", "atmos", "texture", "drone", "ambience")),
    ("chords", ("chord", "keys", "piano", "rhodes", "organ", "guitar", "skank", "stab", "ep")),
    ("lead", ("lead", "melody", "hook", "synth", "arp", "pluck", "bell", "motif")),
    ("fx", ("fx", "riser", "sweep", "impact", "noise", "foley")),
]


class Reader(Protocol):
    """The read-only part of a DAW adapter."""
    def overview(self) -> dict[str, Any]: ...
    def inspect(self, queries: Sequence[dict[str, Any]]) -> list[dict[str, Any]]: ...
    def clip_notes(self, track_index: int, clip_index: int) -> list[dict[str, Any]]: ...


@dataclass
class Clip:
    slot: int
    name: str = ""
    length: float = 0.0
    is_midi: bool = True
    muted: bool = False
    notes: List[Dict[str, Any]] = field(default_factory=lambda: [])
    notes_read: bool = False


@dataclass
class Track:
    index: int
    name: str
    kind: str
    group: Optional[str]
    mute: bool
    solo: bool
    devices: List[Dict[str, Any]]
    clips: Dict[int, Clip]
    arrangement_clips: Optional[int]
    role: str = "unknown"
    role_source: str = ""

    @property
    def is_default_name(self) -> bool:
        return bool(_DEFAULT_TRACK.match(self.name))

    def has_instrument(self) -> bool:
        return any(d.get("type") in ("instrument", "instrument_rack", "drum_machine") for d in self.devices)


@dataclass
class ProjectContext:
    tempo: float
    time_signature: tuple[int, int]
    root_note: Optional[int]
    scale_name: Optional[str]
    song_length: Optional[float]
    tracks: List[Track]
    returns: List[Dict[str, Any]]
    master_devices: List[Dict[str, Any]]
    scenes: List[str]
    cue_points: List[Dict[str, Any]]
    set_name: Optional[str] = None
    selection: Dict[str, Any] = field(default_factory=lambda: {})
    truncated: bool = False
    read_errors: List[str] = field(default_factory=lambda: [])

    @property
    def bar_beats(self) -> float:
        n, d = self.time_signature
        return n * 4.0 / d

    def track(self, name_or_index: Any) -> Optional[Track]:
        for t in self.tracks:
            if t.index == name_or_index or t.name.lower() == str(name_or_index).lower():
                return t
        return None

    def by_role(self, role: str) -> List[Track]:
        return [t for t in self.tracks if t.role == role]

    def scene_tracks(self, scene: int) -> List[Track]:
        return [t for t in self.tracks if scene in t.clips and not t.clips[scene].muted]

    def used_scenes(self) -> List[int]:
        return sorted({s for t in self.tracks for s in t.clips})


def infer_role(name: str, devices: Sequence[Dict[str, Any]], notes: Sequence[Dict[str, Any]]) -> tuple[str, str]:
    """A track's likely role and why: from its name, then its devices, then its register. A guess."""
    low = name.lower()
    for role, words in _ROLE_WORDS:
        if any(w in low for w in words):
            return role, "name"
    if any(d.get("type") == "drum_machine" or "drum" in str(d.get("class_name", "")).lower() for d in devices):
        return "drums", "device"
    if notes:
        pitches = sorted(int(n["pitch"]) for n in notes)
        median = pitches[len(pitches) // 2]
        starts: Dict[float, int] = {}
        for n in notes:
            starts[round(float(n["start_time"]), 3)] = starts.get(round(float(n["start_time"]), 3), 0) + 1
        chordal = sum(1 for c in starts.values() if c >= 3) >= max(1, len(starts) // 3)
        if median < 52:
            return "bass", "register"
        if chordal:
            return "chords", "register"
        return "lead", "register"
    return "unknown", ""


def gather(reader: Reader, max_clips: int = MAX_CLIPS, with_notes: bool = True) -> ProjectContext:
    o = reader.overview()
    errors: List[str] = []
    raw_tracks: List[Dict[str, Any]] = list(o.get("tracks", []))
    slots: List[tuple[int, int]] = [(int(t["index"]), int(s)) for t in raw_tracks
                                    for s in list(t.get("clips") or [])]  # pyright: ignore[reportUnknownArgumentType, reportUnknownVariableType]
    truncated = len(slots) > max_clips
    slots = slots[:max_clips]
    queries = [{"path": ["tracks", ti, "clip_slots", si, "clip"], "props": ["name", "length", "is_midi_clip", "muted"]}
               for ti, si in slots]
    scene_count = int(o.get("scene_count") or 0)
    queries += [{"path": ["scenes", i], "props": ["name"]} for i in range(scene_count)]
    try:
        answers = reader.inspect(queries) if queries else []
    except Exception as e:  # noqa: BLE001 - a failed read narrows the analysis, it never fails it
        answers = []
        errors.append("clip and scene details could not be read: %s" % e)
    clip_info: Dict[tuple[int, int], Dict[str, Any]] = {}
    for (ti, si), a in zip(slots, answers[: len(slots)]):
        if a.get("ok"):
            values: Dict[str, Any] = dict(a.get("values") or {})
            clip_info[(ti, si)] = values
    scenes: List[str] = []
    for a in answers[len(slots):]:
        values = dict(a.get("values") or {}) if a.get("ok") else {}
        scenes.append(str(values.get("name", "")))
    scenes += [""] * (scene_count - len(scenes))

    tracks: List[Track] = []
    for t in raw_tracks:
        ti = int(t["index"])
        clips: Dict[int, Clip] = {}
        slot_ids: List[int] = [int(x) for x in list(t.get("clips") or [])]  # pyright: ignore[reportUnknownArgumentType, reportUnknownVariableType]
        for si in slot_ids:
            info = clip_info.get((ti, si))
            if info is None:
                continue
            clip = Clip(slot=si, name=str(info.get("name") or ""), length=float(info.get("length") or 0.0),
                        is_midi=bool(info.get("is_midi_clip", t.get("kind") == "midi")), muted=bool(info.get("muted")))
            if with_notes and clip.is_midi:
                try:
                    clip.notes = list(reader.clip_notes(ti, si))
                    clip.notes_read = True
                except Exception as e:  # noqa: BLE001
                    errors.append("notes of track %d slot %d: %s" % (ti, si, e))
            clips[si] = clip
        all_notes = [n for c in clips.values() for n in c.notes]
        devices: List[Dict[str, Any]] = list(t.get("devices") or [])
        role, source = infer_role(str(t["name"]), devices, all_notes)
        tracks.append(Track(index=ti, name=str(t["name"]), kind=str(t.get("kind", "midi")), group=t.get("group"),
                            mute=bool(t.get("mute")), solo=bool(t.get("solo")), devices=devices,
                            clips=clips, arrangement_clips=t.get("arrangement_clips"), role=role, role_source=source))
    sig: List[Any] = list(o.get("time_signature") or [4, 4])
    master: Dict[str, Any] = dict(o.get("master") or {})
    return ProjectContext(
        tempo=float(o.get("tempo") or 120.0), time_signature=(int(sig[0]), int(sig[1])), root_note=o.get("root_note"),
        scale_name=o.get("scale_name"), song_length=o.get("song_length"), tracks=tracks,
        returns=list(o.get("returns") or []), master_devices=list(master.get("devices") or []),
        scenes=scenes, cue_points=list(o.get("cue_points") or []), set_name=o.get("set_name"),
        selection=dict(o.get("selection") or {}), truncated=truncated, read_errors=errors)


def from_dict(data: Dict[str, Any]) -> ProjectContext:
    """Build a context from a plain description (tests, offline examples)."""
    class _Static:
        def overview(self) -> dict[str, Any]:
            return data["overview"]

        def inspect(self, queries: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
            out: list[dict[str, Any]] = []
            for q in queries:
                path = list(q["path"])
                if path[0] == "scenes":
                    names: List[str] = list(data.get("scenes", []))
                    out.append({"ok": True, "values": {"name": names[path[1]] if path[1] < len(names) else ""}})
                else:
                    info = data.get("clips", {}).get("%d/%d" % (path[1], path[3]), {})
                    out.append({"ok": True, "values": {k: v for k, v in info.items() if k != "notes"}})
            return out

        def clip_notes(self, track_index: int, clip_index: int) -> list[dict[str, Any]]:
            return list(data.get("clips", {}).get("%d/%d" % (track_index, clip_index), {}).get("notes", []))
    return gather(_Static())


__all__ = ["Clip", "MAX_CLIPS", "ProjectContext", "Reader", "Track", "from_dict", "gather", "infer_role"]
