"""Feel: swing, humanisation, phrase dynamics and pocket, shared by every part of a piece.

One rule matters more than any single setting: every part of a piece swings the same way.
When the hats swing and the bass or the keys play straight sixteenths, the two flam against each
other, so the feel is computed once and applied to all parts.

Swing is a time warp inside each pair of subdivisions: the second note of the pair moves later
and the first one stretches. ``swing`` runs 0..1, where 0 is straight (50%) and 1 is a full
triplet shuffle (66.7%); the percentage is what drum machines show. ``unit`` is the subdivision
that swings: 0.25 beats (sixteenths, house/hip hop/reggae) or 0.5 beats (eighths, jazz,
shuffles). Durations are warped too, so swung notes never overlap their neighbours.

Humanisation keeps chords together (notes that start together move together, like one hand),
leaves strong beats where they are, drifts slowly from bar to bar instead of jittering at random,
and spreads velocity a little. Everything is seeded, so the same seed gives the same notes.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence

Note = Dict[str, Any]
EPS = 1e-6


@dataclass(frozen=True)
class Feel:
    swing: float = 0.0          # 0 straight .. 1 triplet
    unit: float = 0.25          # subdivision that swings, in beats
    humanize: float = 0.0       # 0..1
    pocket: float = 0.0         # beats; > 0 plays behind the beat (laid back), < 0 ahead

    @property
    def percent(self) -> int:
        return swing_percent(self.swing)


def swing_ratio(swing: float) -> float:
    """Where the second note of a pair lands, as a share of the pair (0.5 straight, 2/3 triplet)."""
    return 0.5 + max(0.0, min(1.0, swing)) / 6.0


def swing_percent(swing: float) -> int:
    return int(round(100 * swing_ratio(swing)))


def from_percent(percent: float) -> float:
    """MPC-style percentage (50..66.7) to the 0..1 amount used here."""
    return round(max(0.0, min(1.0, (float(percent) / 100.0 - 0.5) * 6.0)), 3)


def swing_time(t: float, swing: float, unit: float = 0.25) -> float:
    """Swung position of time t (beats)."""
    if swing <= 0 or unit <= 0:
        return t
    cell = 2.0 * unit
    k = math.floor(t / cell + EPS)
    x = (t - k * cell) / cell
    r = swing_ratio(swing)
    y = x * r / 0.5 if x <= 0.5 else r + (x - 0.5) * (1.0 - r) / 0.5
    return k * cell + y * cell


def apply_swing(notes: Sequence[Note], swing: float, unit: float = 0.25) -> List[Note]:
    """Swing every note (start and end), so a part keeps its shape and the pair feel is exact."""
    if swing <= 0:
        return [dict(n) for n in notes]
    out: List[Note] = []
    for n in notes:
        start = float(n["start_time"])
        end = start + float(n["duration"])
        s, e = swing_time(start, swing, unit), swing_time(end, swing, unit)
        out.append(dict(n, start_time=round(s, 4), duration=round(max(0.01, e - s), 4)))
    return out


def pulse(meter: tuple[int, int]) -> float:
    """The beat a groove is anchored to: dotted quarters in compound meters (6/8, 9/8, 12/8), otherwise
    the written beat (a quarter in x/4, an eighth in 5/8 or 7/8), so bar lines and beats never drift."""
    numerator, denominator = meter
    if denominator == 8 and numerator % 3 == 0:
        return 1.5
    return 4.0 / denominator


def on_grid(t: float, every: float) -> bool:
    return abs(t / every - round(t / every)) < 1e-4


def humanize(notes: Sequence[Note], amount: float, seed: int, bar_beats: float = 4.0, timing: float = 0.012,
             velocity: float = 8.0, anchor: float = 1.0) -> List[Note]:
    """Human timing and dynamics. Notes that start together (a chord, a kick with its rim) move
    together; positions on the `anchor` grid (the beats) stay put; timing drifts slowly per bar."""
    if amount <= 0:
        return [dict(n) for n in notes]
    rng = random.Random(seed)
    onsets = sorted({round(float(n["start_time"]), 4) for n in notes})
    bars = int(max(onsets) // bar_beats) + 1 if onsets else 0
    drift: List[float] = []
    level = 0.0
    for _ in range(bars):                            # a slow random walk: the player leans, then recovers
        level = 0.6 * level + rng.uniform(-1.0, 1.0) * 0.4
        drift.append(level)
    shift: Dict[float, float] = {}
    for t in onsets:
        if on_grid(t, anchor):
            shift[t] = 0.0
        else:
            bar = int(t // bar_beats)
            shift[t] = (0.5 * drift[bar] + rng.uniform(-0.5, 0.5)) * timing * amount
    out: List[Note] = []
    for n in notes:
        t = round(float(n["start_time"]), 4)
        start = max(0.0, t + shift[t])
        vel = float(n["velocity"]) + rng.uniform(-velocity, velocity) * amount
        out.append(dict(n, start_time=round(start, 4), velocity=int(max(1, min(127, round(vel))))))
    return out


def phrase_dynamics(notes: Sequence[Note], phrase_beats: float, depth: float = 0.06) -> List[Note]:
    """A gentle arc across each phrase: the phrase's first downbeat leans in, the middle rises a
    little, the last bar settles. depth is the largest change (0.06 = 6% of the velocity)."""
    if depth <= 0 or phrase_beats <= 0:
        return [dict(n) for n in notes]
    out: List[Note] = []
    for n in notes:
        t = float(n["start_time"])
        x = (t % phrase_beats) / phrase_beats       # 0..1 inside the phrase
        shape = math.sin(math.pi * min(1.0, x / 0.85)) * 0.8 - (0.6 if x > 0.85 else 0.0)
        if x < 1e-6:
            shape = 1.0                              # the phrase downbeat
        vel = float(n["velocity"]) * (1.0 + depth * shape)
        out.append(dict(n, velocity=int(max(1, min(127, round(vel))))))
    return out


def pocket(notes: Sequence[Note], offset: float, length: Optional[float] = None) -> List[Note]:
    """Play every note `offset` beats late (> 0, laid back) or early (< 0, pushed), never before 0
    and never past the clip end."""
    if not offset:
        return [dict(n) for n in notes]
    out: List[Note] = []
    for n in notes:
        start = max(0.0, float(n["start_time"]) + offset)
        dur = float(n["duration"])
        if length is not None:
            if start >= length:
                continue
            dur = min(dur, length - start)
        out.append(dict(n, start_time=round(start, 4), duration=round(max(0.01, dur), 4)))
    return out


def apply(notes: Sequence[Note], feel: Feel, seed: int, bar_beats: float = 4.0, length: Optional[float] = None,
          phrase_beats: Optional[float] = None, dynamics: float = 0.0, anchor: float = 1.0) -> List[Note]:
    """The full chain in the right order: swing (the grid), phrase dynamics, humanisation, pocket."""
    out = apply_swing(notes, feel.swing, feel.unit)
    if phrase_beats and dynamics:
        out = phrase_dynamics(out, phrase_beats, dynamics)
    out = humanize(out, feel.humanize, seed, bar_beats, anchor=anchor)
    out = trim_overlaps(pocket(out, feel.pocket, length))
    if length is not None:
        out = [dict(n, duration=round(max(0.01, min(float(n["duration"]), length - float(n["start_time"]))), 4))
               for n in out if float(n["start_time"]) < length]
    return sorted(out, key=lambda n: (float(n["start_time"]), int(n["pitch"])))


def trim_overlaps(notes: Sequence[Note], gap: float = 0.005) -> List[Note]:
    """Shorten any note that would still sound when the same pitch starts again (swing and
    humanisation can pull two hits together; a MIDI note cannot overlap itself cleanly). Two hits of
    one pitch closer than a flam (0.02 beats) are one hit: the louder one stays."""
    by_pitch: Dict[int, List[Note]] = {}
    for n in notes:
        by_pitch.setdefault(int(n["pitch"]), []).append(dict(n))
    out: List[Note] = []
    for group in by_pitch.values():
        group.sort(key=lambda n: float(n["start_time"]))
        kept: List[Note] = []
        for n in group:
            if kept and float(n["start_time"]) - float(kept[-1]["start_time"]) < 0.02:
                if float(n["velocity"]) > float(kept[-1]["velocity"]):
                    kept[-1] = n
                continue
            kept.append(n)
        for a, b in zip(kept, kept[1:]):
            room = float(b["start_time"]) - float(a["start_time"]) - gap
            if float(a["duration"]) > room:
                a["duration"] = round(max(0.01, room), 4)
        out.extend(kept)
    return sorted(out, key=lambda n: (float(n["start_time"]), int(n["pitch"])))


def swung_share(notes: Sequence[Note], unit: float = 0.25) -> float:
    """How far off-subdivision notes sit late, as the swing amount they imply (0 straight .. 1 triplet).
    Used by checks to confirm parts of one piece share a feel."""
    offs: List[float] = []
    cell = 2 * unit
    for n in notes:
        t = float(n["start_time"])
        x = (t % cell) / cell
        if 0.3 < x < 0.8:
            offs.append((x - 0.5) * 6.0)
    return round(sum(offs) / len(offs), 3) if offs else 0.0


__all__ = ["Feel", "apply", "pulse", "apply_swing", "from_percent", "humanize", "on_grid", "phrase_dynamics", "pocket",
           "swing_percent", "swing_ratio", "swing_time", "swung_share", "trim_overlaps"]
