"""Deterministic note editing and variations (no Live). Times in beats, pitches 0-127."""

from __future__ import annotations

import random
from typing import Any, Dict, List, Optional

Note = Dict[str, Any]
_KEYS = ("pitch", "start_time", "duration", "velocity", "mute", "probability", "velocity_deviation", "release_velocity")


def clean(notes: List[Note]) -> List[Note]:
    """Keep only note fields Live accepts, clamp ranges, sort by time then pitch."""
    out: List[Note] = []
    for n in notes:
        note: Note = {k: n[k] for k in _KEYS if k in n and n[k] is not None}
        note["pitch"] = max(0, min(127, int(round(float(note.get("pitch", 60))))))
        note["start_time"] = round(max(0.0, float(note.get("start_time", 0.0))), 6)
        note["duration"] = round(max(1e-3, float(note.get("duration", 0.25))), 6)
        note["velocity"] = max(1.0, min(127.0, float(note.get("velocity", 100))))
        note["mute"] = bool(note.get("mute", False))
        out.append(note)
    return sorted(out, key=lambda n: (n["start_time"], n["pitch"]))


def matches(note: Note, flt: Optional[Dict[str, Any]]) -> bool:
    if not flt:
        return True
    if "pitch_min" in flt and note["pitch"] < int(flt["pitch_min"]):
        return False
    if "pitch_max" in flt and note["pitch"] > int(flt["pitch_max"]):
        return False
    if "start_min" in flt and note["start_time"] < float(flt["start_min"]):
        return False
    if "start_max" in flt and note["start_time"] >= float(flt["start_max"]):
        return False
    return True


def modify(notes: List[Note], flt: Optional[Dict[str, Any]] = None, transpose: int = 0, velocity_scale: float = 1.0,
           velocity_set: Optional[float] = None, shift_beats: float = 0.0, quantize_beats: Optional[float] = None,
           duration_scale: float = 1.0, mute: Optional[bool] = None) -> List[Note]:
    out: List[Note] = []
    for n in clean(notes):
        if matches(n, flt):
            n = dict(n)
            n["pitch"] = n["pitch"] + transpose
            n["velocity"] = velocity_set if velocity_set is not None else n["velocity"] * velocity_scale
            n["start_time"] = n["start_time"] + shift_beats
            if quantize_beats:
                n["start_time"] = round(n["start_time"] / quantize_beats) * quantize_beats
            n["duration"] = n["duration"] * duration_scale
            if mute is not None:
                n["mute"] = mute
        out.append(n)
    return clean(out)


def delete(notes: List[Note], flt: Optional[Dict[str, Any]]) -> tuple[List[Note], int]:
    kept = [n for n in clean(notes) if not matches(n, flt)]
    return kept, len(notes) - len(kept)


VARIATIONS = ("octave_up", "octave_down", "transpose_fifth", "half_density", "humanize", "invert", "retrograde")


def variation(notes: List[Note], kind: str, length: float, seed: int = 0) -> List[Note]:
    base = clean(notes)
    if kind == "octave_up":
        return modify(base, transpose=12)
    if kind == "octave_down":
        return modify(base, transpose=-12)
    if kind == "transpose_fifth":
        return modify(base, transpose=7)
    if kind == "half_density":
        return [n for i, n in enumerate(base) if i % 2 == 0]
    if kind == "humanize":
        rng = random.Random(seed)
        return clean([dict(n, start_time=max(0.0, n["start_time"] + rng.uniform(-0.02, 0.02)) if n["start_time"] else 0.0,
                           velocity=n["velocity"] + rng.uniform(-12, 12)) for n in base])
    if kind == "invert" and base:
        axis = base[0]["pitch"]
        return clean([dict(n, pitch=2 * axis - n["pitch"]) for n in base])
    if kind == "retrograde":
        return clean([dict(n, start_time=max(0.0, length - n["start_time"] - n["duration"])) for n in base])
    raise ValueError("Unknown variation '%s' (known: %s)" % (kind, ", ".join(VARIATIONS)))
