"""Musical reading of MIDI content: key estimate, chords per bar, rhythm and register facts.

These read notes, not sound. A key "estimate" comes from pitch-class durations (Krumhansl-Kessler
profiles) and says how sure it is; a chord name is the best triad or seventh for the notes that
sound in a bar. Drum tracks are left out of harmony.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Tuple

from aca.theory.core import NOTE_NAMES, note_to_pc
from aca.theory.harmony import QUALITIES

Note = Dict[str, Any]
_MAJOR = [6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88]
_MINOR = [6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17]
_CHORD_QUALITIES = ("maj", "min", "7", "maj7", "m7", "dim", "sus4", "sus2", "m7b5")
_SUFFIX = {"maj": "", "min": "m", "7": "7", "maj7": "maj7", "m7": "m7", "dim": "dim", "sus4": "sus4", "sus2": "sus2",
           "m7b5": "m7b5"}
MAJOR_SCALE = [0, 2, 4, 5, 7, 9, 11]
MINOR_SCALE = [0, 2, 3, 5, 7, 8, 10]
_ROMAN = ["I", "II", "III", "IV", "V", "VI", "VII"]


def _corr(a: Sequence[float], b: Sequence[float]) -> float:
    ma, mb = sum(a) / len(a), sum(b) / len(b)
    num = sum((x - ma) * (y - mb) for x, y in zip(a, b))
    den = (sum((x - ma) ** 2 for x in a) * sum((y - mb) ** 2 for y in b)) ** 0.5
    return num / den if den else 0.0


def pitch_class_weights(notes: Sequence[Note]) -> List[float]:
    w = [0.0] * 12
    for n in notes:
        if not n.get("mute"):
            w[int(n["pitch"]) % 12] += float(n.get("duration", 0.25)) * (0.5 + float(n.get("velocity", 100)) / 254)
    return w


def estimate_key(notes: Sequence[Note]) -> Optional[Dict[str, Any]]:
    """{'root', 'scale', 'score', 'confidence', 'runner_up'} or None when there is too little to judge."""
    w = pitch_class_weights(notes)
    if sum(1 for x in w if x > 0) < 3 or len(notes) < 8:
        return None
    scores: List[Tuple[float, int, str]] = []
    for root in range(12):
        rotated = w[root:] + w[:root]
        scores.append((_corr(rotated, _MAJOR), root, "major"))
        scores.append((_corr(rotated, _MINOR), root, "minor"))
    scores.sort(reverse=True)
    best, second = scores[0], scores[1]
    gap = best[0] - second[0]
    relative = (second[2] != best[2] and (second[1] - best[1]) % 12 in (3, 9))
    # Relative keys share their notes; the first bass note is the usual tie-breaker for the tonic.
    first = min(float(n["start_time"]) for n in notes)
    opening = [n for n in notes if float(n["start_time"]) - first < 0.01]
    hint = min(int(n["pitch"]) for n in opening) % 12
    tonic_hint = False
    # Keys that fit the notes almost equally well (relatives, neighbours on the circle of fifths) are told
    # apart by the opening bass note, the usual sign of the tonic.
    close = [s for i, s in enumerate(scores[1:4]) if s[1] == hint and best[1] != hint
             and (best[0] - s[0] < 0.07 or (i == 0 and relative))]
    if close:
        second, best = best, close[0]
        relative = relative or (best[2] != second[2] and (best[1] - second[1]) % 12 in (3, 9))
        tonic_hint = True
    confidence = "high" if best[0] > 0.8 and gap > 0.08 else ("medium" if best[0] > 0.6 and gap > 0.03 else "low")
    if relative or tonic_hint:
        confidence = "low" if gap < 0.05 and not tonic_hint else ("medium" if confidence == "high" else confidence)
        if tonic_hint and confidence == "low":
            confidence = "medium"
    total = sum(w) or 1.0
    thirds = (w[(best[1] + 3) % 12] + w[(best[1] + 4) % 12]) / total
    mode_unclear = thirds < 0.02
    if mode_unclear:
        confidence = "low"
    return {"root": NOTE_NAMES[best[1]], "pc": best[1], "scale": best[2], "score": round(best[0], 3), "mode_unclear": mode_unclear,
            "confidence": confidence, "runner_up": "%s %s" % (NOTE_NAMES[second[1]], second[2]),
            "relative_ambiguity": relative, "tonic_from_opening_bass": tonic_hint}


def outside_key(notes: Sequence[Note], root_pc: int, scale: str) -> float:
    steps = MAJOR_SCALE if scale == "major" else MINOR_SCALE
    pcs = {(root_pc + s) % 12 for s in steps}
    total = sum(float(n.get("duration", 0.25)) for n in notes)
    out = sum(float(n.get("duration", 0.25)) for n in notes if int(n["pitch"]) % 12 not in pcs)
    return round(out / total, 3) if total else 0.0


def name_chord(pcs_weights: Dict[int, float], bass_pc: Optional[int] = None) -> Optional[Tuple[str, int, str]]:
    """Best (symbol, root pc, quality) for weighted pitch classes, or None for fewer than 3 classes."""
    present = {pc for pc, w in pcs_weights.items() if w > 0}
    if len(present) < 3:
        return None
    best: Optional[Tuple[float, str, int, str]] = None
    for root in range(12):
        for q in _CHORD_QUALITIES:
            tones = {(root + i) % 12 for i in QUALITIES[q]}
            covered = sum(pcs_weights.get(pc, 0.0) for pc in tones)
            extra = sum(w for pc, w in pcs_weights.items() if pc not in tones)
            missing = len(tones - present)
            score = covered - 1.2 * extra - 0.6 * missing * (sum(pcs_weights.values()) / max(1, len(present)))
            score -= 0.05 * len(tones)                       # prefer the simpler chord on ties
            if bass_pc is not None and bass_pc == root:
                score += 0.3 * max(pcs_weights.values())
            if best is None or score > best[0]:
                best = (score, NOTE_NAMES[root] + _SUFFIX[q], root, q)
    assert best is not None
    return best[1], best[2], best[3]


def chords_per_bar(notes: Sequence[Note], bar_beats: float, length: float) -> List[Optional[str]]:
    bars = max(1, int(round(length / bar_beats)))
    out: List[Optional[str]] = []
    for b in range(bars):
        lo, hi = b * bar_beats, (b + 1) * bar_beats
        weights: Dict[int, float] = {}
        bass: Optional[Tuple[int, float]] = None
        for n in notes:
            s, e = float(n["start_time"]), float(n["start_time"]) + float(n["duration"])
            overlap = min(e, hi) - max(s, lo)
            if overlap <= 0 or n.get("mute"):
                continue
            pc = int(n["pitch"]) % 12
            weights[pc] = weights.get(pc, 0.0) + overlap
            if bass is None or int(n["pitch"]) < bass[1]:
                bass = (pc, int(n["pitch"]))
        named = name_chord(weights, bass[0] if bass else None)
        out.append(named[0] if named else None)
    return out


def roman(symbol: str, key_pc: int, scale: str) -> str:
    """Roman numeral of a chord symbol in a key ('Am' in C major -> 'vi')."""
    root_name = symbol[:2] if len(symbol) > 1 and symbol[1] in "#b" else symbol[:1]
    quality = symbol[len(root_name):]
    pc = note_to_pc(root_name)
    steps = MAJOR_SCALE if scale == "major" else MINOR_SCALE
    interval = (pc - key_pc) % 12
    if interval in steps:
        numeral = _ROMAN[steps.index(interval)]
        prefix = ""
    else:
        numeral = _ROMAN[[0, 2, 4, 5, 7, 9, 11].index((interval + 1) % 12)] if (interval + 1) % 12 in (0, 2, 4, 5, 7, 9, 11) else "?"
        prefix = "b"
    minorish = quality.startswith("m") and not quality.startswith("maj")
    numeral = numeral.lower() if minorish or quality.startswith("dim") else numeral
    tail = {"dim": "°", "m7b5": "ø7", "7": "7", "maj7": "maj7", "m7": "7"}.get(quality, "")
    return prefix + numeral + tail


def rhythm_facts(notes: Sequence[Note], bar_beats: float, length: float) -> Dict[str, Any]:
    """Grid and feel facts from note starts (16th grid)."""
    if not notes:
        return {"notes": 0}
    starts = [float(n["start_time"]) for n in notes]
    on_grid = sum(1 for s in starts if abs(s * 4 - round(s * 4)) < 0.02)
    offbeat = sum(1 for s in starts if abs((s % 1.0) - 0.5) < 0.02)
    downbeats = sum(1 for s in starts if abs(s % 1.0) < 0.02)
    sixteenth_off = sum(1 for s in starts if abs((s * 4) % 2 - 1) < 0.02)
    vels = [float(n.get("velocity", 100)) for n in notes]
    bars = max(1.0, length / bar_beats)
    return {"notes": len(notes), "notes_per_bar": round(len(notes) / bars, 2),
            "on_16th_grid": round(on_grid / len(starts), 3), "on_beats": round(downbeats / len(starts), 3),
            "on_8th_offbeats": round(offbeat / len(starts), 3), "on_16th_offbeats": round(sixteenth_off / len(starts), 3),
            "velocity_min": min(vels), "velocity_max": max(vels), "velocity_spread": max(vels) - min(vels),
            "ghost_notes": sum(1 for v in vels if v < 60), "distinct_pitches": len({int(n["pitch"]) for n in notes})}


def pitch_range(notes: Sequence[Note]) -> Optional[Tuple[int, int]]:
    pitches = [int(n["pitch"]) for n in notes if not n.get("mute")]
    return (min(pitches), max(pitches)) if pitches else None


def note_name(pitch: int) -> str:
    return "%s%d" % (NOTE_NAMES[pitch % 12], pitch // 12 - 1)


def content_signature(notes: Sequence[Note]) -> Tuple[Tuple[int, float, float], ...]:
    return tuple(sorted((int(n["pitch"]), round(float(n["start_time"]), 3), round(float(n["duration"]), 3))
                        for n in notes if not n.get("mute")))


__all__ = ["chords_per_bar", "content_signature", "estimate_key", "name_chord", "note_name", "outside_key",
           "pitch_class_weights", "pitch_range", "rhythm_facts", "roman"]
