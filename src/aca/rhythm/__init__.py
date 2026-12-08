"""Rhythm engine: grids for any meter, accents, swing, syncopation, half/double time, displacement,
euclidean rhythms, humanization, evolving bars, and convention-driven drum generation.

All output is plain note dicts in beats (quarter notes). DAW-independent.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional, Sequence

from aca.rhythm.feel import swing_time, trim_overlaps
from aca.theory.core import bar_length_beats

Note = Dict[str, Any]
DRUMS = {"kick": 36, "rim": 37, "snare": 38, "clap": 39, "hat": 42, "hat_pedal": 44, "hat_open": 46,
         "tom_low": 41, "tom_mid": 45, "tom_high": 48, "crash": 49, "ride": 51, "shaker": 70, "conga_high": 62,
         "conga_open": 63, "conga_low": 64, "cowbell": 56, "clave": 75, "tambourine": 54, "bongo_high": 60,
         "bongo_low": 61, "timbale_high": 65, "timbale_low": 66, "cabasa": 69, "maracas": 70, "guiro_short": 73,
         "guiro_long": 74, "woodblock": 76, "ride_bell": 53}
STEP_VELOCITY = {"X": 118, "x": 96, "o": 58}


@dataclass(frozen=True)
class Grid:
    numerator: int = 4
    denominator: int = 4
    steps_per_beat: int = 4          # 4 = sixteenths in x/4; 3 = triplets

    @property
    def bar_beats(self) -> float:
        return bar_length_beats(self.numerator, self.denominator)

    @property
    def steps_per_bar(self) -> int:
        return int(round(self.bar_beats * self.steps_per_beat))

    @property
    def step(self) -> float:
        return 1.0 / self.steps_per_beat

    def metric_weight(self, step: int) -> int:
        """Higher on strong positions: downbeat 4, other beats 3 (2 in compound pulses), offbeats lower."""
        s = step % self.steps_per_bar
        if s == 0:
            return 4
        if self.denominator == 8 and self.numerator % 3 == 0:          # compound: dotted-quarter pulse
            pulse = int(round(1.5 * self.steps_per_beat))
            return 3 if s % pulse == 0 else (1 if s % (self.steps_per_beat // 2 or 1) == 0 else 0)
        if s % self.steps_per_beat == 0:
            return 3 if (s // self.steps_per_beat) % 2 == 0 else 2
        return 1 if s % max(1, self.steps_per_beat // 2) == 0 else 0


def euclidean(hits: int, steps: int, rotation: int = 0) -> List[int]:
    """Bjorklund-style even distribution of `hits` onsets over `steps` (the basis of many world rhythms)."""
    if not 0 <= hits <= steps or steps <= 0:
        raise ValueError("need 0 <= hits <= steps")
    pattern = [1 if (i * hits) % steps < hits else 0 for i in range(steps)]
    rotation %= steps
    return pattern[-rotation:] + pattern[:-rotation] if rotation else pattern


def syncopation(onsets: Sequence[int], grid: Grid) -> float:
    """Share of onsets on weak positions followed by a rest on the next stronger one (0 straight .. 1 syncopated)."""
    hits = set(onsets)
    if not hits:
        return 0.0
    count = 0
    for s in hits:
        w = grid.metric_weight(s)
        nxt = next((t for t in range(s + 1, s + grid.steps_per_bar) if grid.metric_weight(t) > w), None)
        if nxt is not None and nxt % grid.steps_per_bar not in hits and w < 2:
            count += 1
    return round(count / len(hits), 3)


def accent_velocity(step: int, grid: Grid, base: float = 96, spread: float = 24) -> float:
    return max(1.0, min(127.0, base - spread / 2 + spread * grid.metric_weight(step) / 4))


def render(voice_steps: Dict[int, List[int]], grid: Grid, bars: int, swing: float = 0.0, humanize: float = 0.0,
           seed: int = 0, velocity: Optional[Dict[int, float]] = None, length_steps: float = 0.9,
           swing_unit: Optional[float] = None) -> List[Note]:
    """{pitch: [step indices within one bar]} tiled over bars. swing delays every second subdivision
    (swing_unit beats; the grid step by default), with the same time warp every other part uses."""
    rng = random.Random(seed)
    notes: List[Note] = []
    for pitch, steps in voice_steps.items():
        for bar in range(bars):
            for s in steps:
                start = (bar * grid.steps_per_bar + s) * grid.step
                if swing and grid.steps_per_beat % 2 == 0:
                    start = swing_time(start, swing, swing_unit or grid.step)
                vel = (velocity or {}).get(pitch, accent_velocity(s, grid))
                if humanize:
                    # Strong beats stay anchored (the groove's reference); only weaker hits drift.
                    if grid.metric_weight(s) < 3:
                        start = max(0.0, start + rng.uniform(-0.012, 0.012) * humanize)
                    vel += rng.uniform(-10, 10) * humanize
                notes.append({"pitch": pitch, "start_time": round(start, 4), "duration": round(grid.step * length_steps, 4),
                              "velocity": int(max(1, min(127, round(vel)))), "mute": False})
    return sorted(notes, key=lambda n: (n["start_time"], n["pitch"]))


def half_time(steps: Sequence[int], grid: Grid) -> List[int]:
    """Half-time feel: the first half of the figure stretched over the whole bar (positions doubled)."""
    return sorted({s * 2 for s in steps if s * 2 < grid.steps_per_bar})


def double_time(steps: Sequence[int], grid: Grid) -> List[int]:
    """Double-time feel: the figure compressed into half a bar and played twice."""
    half = grid.steps_per_bar // 2
    base = sorted({s // 2 for s in steps})
    return sorted(set(base) | {b + half for b in base})


def displace(steps: Sequence[int], grid: Grid, by: int) -> List[int]:
    return sorted({(s + by) % grid.steps_per_bar for s in steps})


def evolve(bars: List[List[int]], grid: Grid, rate: float, seed: int) -> List[List[int]]:
    """Variation over repeats: occasionally add a weak-position ghost or drop a weak hit; strong beats stay."""
    rng = random.Random(seed)
    out: List[List[int]] = []
    for i, steps in enumerate(bars):
        current = set(steps)
        if i and rng.random() < rate:
            weak = [s for s in range(grid.steps_per_bar) if grid.metric_weight(s) == 0 and s not in current]
            if weak:
                current.add(rng.choice(weak))
        if i and rng.random() < rate / 2:
            removable = [s for s in current if grid.metric_weight(s) <= 1]
            if removable:
                current.discard(rng.choice(removable))
        out.append(sorted(current))
    return out


# ── convention-driven drums ──────────────────────────────────────────────

def _beats(grid: Grid, *beats: float) -> List[int]:
    return [int(round(b * grid.steps_per_beat)) for b in beats if b < grid.bar_beats]


KICK_RULES: Dict[str, Callable[[Grid], List[int]]] = {
    "four_on_floor": lambda g: _beats(g, *range(int(g.bar_beats))),
    "backbeat": lambda g: _beats(g, 0, 2, 2.5),
    "half_time": lambda g: _beats(g, 0, 1.75),
    "one_drop": lambda g: _beats(g, 2),
    "steppers": lambda g: _beats(g, *range(int(g.bar_beats))),
    "dembow": lambda g: _beats(g, 0, 1, 2, 3),
    "breakbeat": lambda g: _beats(g, 0, 1.25, 2.5),
    "afro": lambda g: _beats(g, 0, 1.5, 2.5),
    "sparse": lambda g: _beats(g, 0),
    "half_note": lambda g: _beats(g, 0, 2),                 # cumbia, bachata, ska: the bass drum on 1 and 3
    "none": lambda g: [],
}
SNARE_RULES: Dict[str, Callable[[Grid], List[int]]] = {
    "backbeat": lambda g: _beats(g, 1, 3),
    "half_time": lambda g: _beats(g, 2),
    "one_drop": lambda g: _beats(g, 2),
    "dembow": lambda g: _beats(g, 0.75, 1.5, 2.75, 3.5),
    "clap_2_4": lambda g: _beats(g, 1, 3),
    "none": lambda g: [],
}


def hats(grid: Grid, density: str) -> List[int]:
    if density == "none":
        return []
    every = {"quarter": grid.steps_per_beat, "eighth": max(1, grid.steps_per_beat // 2), "sixteenth": 1,
             "offbeat": grid.steps_per_beat}.get(density, max(1, grid.steps_per_beat // 2))
    offset = grid.steps_per_beat // 2 if density == "offbeat" else 0
    return list(range(offset, grid.steps_per_bar, every))


def _written_figure(pitch: int, steps: str, grid: Grid, bars: int, swing: float, unit: float, humanize: float,
                    seed: int) -> List[Note]:
    """A step string (X accent, x hit, o ghost, . rest) tiled over the clip; it may span several bars."""
    out: List[Note] = []
    if not steps:
        return out
    total = grid.steps_per_bar * bars
    for i in range(total):
        ch = steps[i % len(steps)]
        if ch not in STEP_VELOCITY:
            continue
        bar, s = divmod(i, grid.steps_per_bar)
        part = render({pitch: [s]}, grid, 1, swing=swing, humanize=humanize, seed=seed + i + pitch,
                      velocity={pitch: STEP_VELOCITY[ch]}, swing_unit=unit)
        for n in part:
            n["start_time"] = round(n["start_time"] + bar * grid.bar_beats, 4)
        out.extend(part)
    return out


def generate_drums(conventions: Dict[str, Any], grid: Grid, bars: int, seed: int = 0, energy: float = 0.6,
                   humanize: float = 0.15, evolve_rate: float = 0.3, fill: bool = False,
                   parts: str = "all", phrase_pickups: bool = False) -> List[Note]:
    """Drums from a genre's rhythmic conventions (kick rule, snare rule, hat density, swing, percussion).

    parts: "all", "kit" (no percussion layers) or "percussion" (only the layers), so a separate
    percussion track never doubles the kit.
    phrase_pickups: the bar that closes each 4-bar phrase gets a soft snare pickup on its last sixteenth
    (the drummer's signal that a new phrase starts), unless that bar is a fill.
    """
    rng = random.Random(seed)
    kick = KICK_RULES.get(str(conventions.get("kick", "backbeat")), KICK_RULES["backbeat"])(grid)
    snare_rule = str(conventions.get("snare", "backbeat"))
    snare = SNARE_RULES.get(snare_rule, SNARE_RULES["backbeat"])(grid)
    snare_voice = DRUMS["rim"] if conventions.get("snare_voice") == "rim" else (
        DRUMS["clap"] if snare_rule == "clap_2_4" or conventions.get("snare_voice") == "clap" else DRUMS["snare"])
    density = str(conventions.get("hats", "eighth"))
    if energy < 0.35 and density == "sixteenth":
        density = "eighth"
    hat_steps = hats(grid, density)
    voices: Dict[int, List[int]] = {DRUMS["kick"]: kick, snare_voice: snare, DRUMS["hat"]: hat_steps}
    if conventions.get("open_hat_offbeat") and energy >= 0.35:
        voices[DRUMS["hat_open"]] = hats(grid, "offbeat")
    if parts == "percussion":
        voices, hat_steps = {}, []
    percussion: List[Dict[str, Any]] = [] if parts == "kit" else list(conventions.get("percussion", []))
    written: List[Dict[str, Any]] = []
    for perc in percussion:
        voice = DRUMS.get(str(perc.get("voice")), DRUMS["shaker"])
        if perc.get("steps"):                     # a figure written out (the son clave is no euclidean rhythm)
            written.append({"pitch": voice, "steps": str(perc["steps"]).replace(" ", "").replace("|", "")})
            continue
        voices[voice] = [i for i, on in enumerate(euclidean(int(perc["hits"]), grid.steps_per_bar,
                                                            int(perc.get("rotation", 0)))) if on]
    swing = float(conventions.get("swing", 0.0))
    unit = float(conventions.get("swing_unit", grid.step))
    notes: List[Note] = []
    hat_bars = evolve([hat_steps] * bars, grid, evolve_rate, seed)
    voices = {p: st for p, st in voices.items() if st}
    for pitch, steps in voices.items():
        per_bar = hat_bars if pitch == DRUMS["hat"] else [steps] * bars
        for bar, bar_steps in enumerate(per_bar):
            part = render({pitch: bar_steps}, grid, 1, swing=swing, humanize=humanize, seed=seed + bar + pitch,
                          swing_unit=unit)
            for n in part:
                n["start_time"] = round(n["start_time"] + bar * grid.bar_beats, 4)
                if pitch == DRUMS["hat"] and grid.metric_weight(int(round((n["start_time"] % grid.bar_beats) / grid.step))) == 0:
                    n["velocity"] = max(1, int(n["velocity"] * 0.7))       # ghostier off-grid hats
            notes.extend(part)
    for w in written:
        notes.extend(_written_figure(int(w["pitch"]), str(w["steps"]), grid, bars, swing, unit, humanize, seed))
    if phrase_pickups and parts != "percussion" and bars >= 4:
        last_step = grid.steps_per_bar - 1
        for bar in range(3, bars, 4):
            if fill and bar == bars - 1:
                continue
            t = round(swing_time((bar * grid.steps_per_bar + last_step) * grid.step, swing, unit), 4)
            if not any(abs(n["start_time"] - t) < 0.05 and n["pitch"] == DRUMS["snare"] for n in notes):
                notes.append({"pitch": DRUMS["snare"], "start_time": t, "duration": round(grid.step * 0.8, 4),
                              "velocity": 46 + rng.randint(-4, 4), "mute": False})
    if fill and bars and parts != "percussion":
        last_beat = (bars - 1) * grid.bar_beats + grid.bar_beats - 1
        notes = [n for n in notes if n["start_time"] < last_beat or n["pitch"] in (DRUMS["kick"], DRUMS["hat"])]
        for i, pitch in enumerate([DRUMS["snare"], DRUMS["snare"], DRUMS["tom_mid"], DRUMS["tom_low"]]):
            notes.append({"pitch": pitch, "start_time": round(last_beat + i * 0.25, 4), "duration": 0.2,
                          "velocity": 88 + i * 8 + rng.randint(-4, 4), "mute": False})
    return sorted(trim_overlaps(notes), key=lambda n: (n["start_time"], n["pitch"]))
