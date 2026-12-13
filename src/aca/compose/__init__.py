"""MIDI Generator: parts for every role from a style profile and a harmonic context.

Deterministic per seed. Each part is a MidiPattern (contracts.music) in beats, kept inside the
role's register, multi-bar, meter-aware, with energy and complexity controls. Pattern styles
come from the style profile; the renderers are aca.midi.patterns (4/4-family idioms) and
aca.rhythm (any meter). Melodies are phrase-built here: motif, answer, contour, gap-fill.

Output is a draft: it follows the conventions it was given, which is necessary for a good
part and not sufficient. Ear review decides (DECISIONS D12).
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field, replace
from typing import Any, Dict, List, Optional, Sequence, Tuple

from aca.contracts.music import KeySpec, MidiPattern, Note
from aca.midi.patterns import (BASS_STYLES, CHORD_STYLES, LEAD_STYLES, chord_timeline, render_bass, render_chords,
                               render_lead, voiced_timeline)
from aca.rhythm import DRUMS, Grid, generate_drums
from aca.rhythm import feel as feel_mod
from aca.styles import Profile
from aca.theory.core import bar_length_beats, chord_from_numeral, note_to_pc, scale_intervals, scale_pitches
from aca.theory.harmony import generate_progression

RawNote = Dict[str, Any]
ROLE_RANGES: Dict[str, Tuple[int, int]] = {
    "drums": (35, 82), "percussion": (35, 82), "bass": (28, 55), "chords": (50, 79), "keys": (45, 84),
    "pad": (48, 84), "lead": (60, 91), "arp": (55, 96), "fx": (36, 96),
}
ROLE_CENTER = {"chords": 64, "keys": 62, "pad": 62, "lead": 74, "arp": 70}
DEFAULT_STYLE = {"bass": "root_fifth", "chords": "sustained", "keys": "broken", "pad": "sustained", "lead": "melody",
                 "arp": "arp_up"}
MELODIC_STYLES = ("melody", *LEAD_STYLES)
SUPPORTED_STYLES: Dict[str, Tuple[str, ...]] = {
    "bass": tuple(BASS_STYLES), "chords": tuple(CHORD_STYLES), "keys": tuple(CHORD_STYLES),
    "pad": tuple(CHORD_STYLES), "arp": tuple(CHORD_STYLES), "lead": MELODIC_STYLES,
}
COMPLEXITY = {"simple": 0.25, "moderate": 0.5, "complex": 0.8}
# Calm sections (intro, outro, breakdown) thin busy comping out; louder ones keep the style.
SPARSER = {"double_skank": "skank", "bubble": "skank", "pop_pulse": "sustained", "stabs": "skank",
           "dembow_chords": "stabs", "arp_up": "arp_updown", "montuno": "sustained", "requinto": "sustained"}
CALM = 0.45
# Two comping parts with the same style double each other; the second one takes a complementary part.
COMPLEMENT = {"skank": "bubble", "double_skank": "skank", "bubble": "skank", "stabs": "sustained",
              "pop_pulse": "broken", "broken": "sustained", "sustained": "broken", "dembow_chords": "sustained",
              "arp_up": "sustained", "arp_updown": "sustained", "montuno": "sustained", "requinto": "sustained"}
HARMONY_ROLES = ("chords", "keys", "pad")
# When the bass leads, styles that only mark the roots become a melodic line of the same family.
LEAD_BASS = {"reggae": "reggae_lead", "steppers_bass": "reggae_lead", "root_fifth": "reggae_lead",
             "root_whole": "reggae_lead", "one_drop": "reggae_lead"}
DEEP_BASS_RANGE = (26, 45)                # D1..A2: the fundamental sits where a sub speaks


@dataclass(frozen=True)
class Context:
    """Everything shared by the parts of one piece."""
    key: KeySpec
    numerals: Tuple[str, ...]
    meter: Tuple[int, int] = (4, 4)
    bars_per_chord: float = 1.0
    extensions: str = "triads"
    swing: float = 0.0
    swing_unit: float = 0.25
    pocket: Dict[str, float] = field(default_factory=lambda: {})
    roles: Tuple[str, ...] = ()           # every role of the piece: parts are written knowing each other
    emphasis: Tuple[str, ...] = ()        # parts the producer wants in front ("bass": the bass line leads)
    deep_bass: bool = False               # keep the bass low and round
    humanize: float = 0.15
    complexity: float = 0.5
    seed: int = 0
    rhythm: Dict[str, Any] = field(default_factory=lambda: {})

    @property
    def bar_beats(self) -> float:
        return bar_length_beats(*self.meter)

    @property
    def grid(self) -> Grid:
        return Grid(self.meter[0], self.meter[1], 4 if self.meter[1] <= 4 else 2)


# ── choices ──────────────────────────────────────────────────────────────

def choose_tempo(profile: Profile, energy: Optional[str], requested: Optional[float]) -> float:
    if requested:
        return float(requested)
    lo, hi = profile["tempo"]["range"]
    typical = float(profile["tempo"]["typical"])
    if energy == "high":
        return float(round(min(hi, typical + (hi - typical) * 0.5)))
    if energy == "low":
        return float(round(max(lo, typical - (typical - lo) * 0.5)))
    return typical


def choose_key(profile: Profile, moods: Sequence[str], requested: Optional[KeySpec], seed: int) -> KeySpec:
    if requested is not None:
        scale = requested.scale
        if scale == "major" and set(moods) & {"dark", "melancholic", "aggressive", "mysterious"} and requested.root:
            pass                                   # an explicit key wins over mood
        return KeySpec(root=requested.root, scale=scale)
    scales: List[str] = list(profile["harmony"].get("scales") or ["minor"])
    mood_set = set(moods)
    if mood_set & {"dark", "melancholic", "aggressive", "mysterious"}:
        minorish = [s for s in scales if s in ("minor", "dorian", "phrygian", "harmonic_minor", "minor_pentatonic")]
        scales = minorish or ["minor"]
    elif mood_set & {"happy", "romantic"}:
        majorish = [s for s in scales if s in ("major", "mixolydian", "lydian", "major_pentatonic")]
        scales = majorish or ["major"]
    rng = random.Random(seed)
    # keys that sit well on common instruments and in a bass register
    roots = ["A", "D", "E", "G", "C", "F", "B"] if scales[0] != "major" else ["C", "G", "D", "F", "A", "E"]
    return KeySpec(root=rng.choice(roots[:4]), scale=scales[0])


MINOR_DOMINANT_SCALES = ("minor", "harmonic_minor", "melodic_minor", "dorian")
HARMONY_PARENT = {"minor_pentatonic": "minor", "major_pentatonic": "major", "blues": "minor"}


def harmony_key(key: KeySpec) -> KeySpec:
    """Five- and six-note scales have no full triads; harmonize them with their parent scale."""
    return KeySpec(root=key.root, scale=HARMONY_PARENT.get(key.scale, key.scale))


def outside_notes(numeral: str, key: KeySpec) -> int:
    """How many chord tones fall outside the key's scale ('b' borrowed chords are allowed one)."""
    key = harmony_key(key)
    pcs = {(note_to_pc(key.root) + i) % 12 for i in scale_intervals(key.scale)}
    pitches = chord_from_numeral(numeral, key.root, key.scale)["pitches"]
    out = sum(1 for p in pitches if p % 12 not in pcs)
    core = "".join(ch for ch in numeral if ch.upper() in "IV")
    # idioms: borrowed chords ('bVII') and the minor key's major dominant (raised leading tone)
    if numeral.startswith("b"):
        return max(0, out - 2)                     # borrowed color chords carry their own foreign notes
    idiom = core in ("V", "vii") and key.scale in MINOR_DOMINANT_SCALES
    return max(0, out - 1) if idiom else out


def _grammar_for(style: str, key: KeySpec) -> str:
    if key.scale == "lydian" and style in ("modal_major", "functional_major", "modal_minor", "cinematic"):
        return "lydian"
    major_like = key.scale in ("major", "lydian", "mixolydian", "major_pentatonic")
    if style in ("three_chord", "latin_minor"):            # the same popular form in either mode
        return "three_chord" if major_like else "latin_minor"
    minor_style = style in ("functional_minor", "modal_minor", "jazz_minor", "cinematic", "static", "two_chord_minor")
    if major_like and minor_style:
        return "jazz" if style == "jazz_minor" else ("modal_major" if style not in ("static",) else "static_major")
    if not major_like and style in ("functional_major", "modal_major"):
        return "modal_minor"
    if not major_like and style == "jazz":
        return "jazz_minor"
    return style


def choose_progression(profile: Profile, key: KeySpec, seed: int, length: int = 4, tries: int = 40) -> List[str]:
    """The style's grammar, adapted to the key's mode, keeping only progressions whose chords
    belong to the scale (modes change chord qualities: dorian's IV is major, lydian's II is major)."""
    key = harmony_key(key)
    style = _grammar_for(str(profile["harmony"]["style"]), key)
    if style == "static_major":
        return ["I"]
    best: List[str] = []
    best_out = 10 ** 6
    for k in range(tries):
        numerals = generate_progression(style, length=length, seed=seed + k * 7919)
        out = sum(outside_notes(n, key) for n in numerals)
        if out == 0:
            return numerals
        if out < best_out:
            best, best_out = numerals, out
        if style in ("static", "two_chord_minor", "blues"):
            break
    return _modal_respell(best, key)


_ROMAN = ["I", "II", "III", "IV", "V", "VI", "VII"]
_QUALITY_SPELLING = {"maj": ("U", ""), "min": ("L", ""), "dim": ("L", "°"), "aug": ("U", "+"), "maj7": ("U", "maj7"),
                     "7": ("U", "7"), "m7": ("L", "7"), "m7b5": ("L", "°"), "dim7": ("L", "°7"), "mmaj7": ("L", "")}


def _modal_respell(numerals: List[str], key: KeySpec) -> List[str]:
    """Last resort: respell out-of-mode numerals as the mode's own chord on that degree
    (dorian's IV is major, lydian's II is major), keeping function and seventh."""
    from aca.theory.harmony import diatonic_chords

    key = harmony_key(key)
    if len(scale_intervals(key.scale)) != 7:
        return numerals
    fixed: List[str] = []
    for n in numerals:
        if outside_notes(n, key) and not n.startswith(("b", "#")):
            core = "".join(ch for ch in n if ch.upper() in "IV")
            if core.upper() in _ROMAN:
                degree = _ROMAN.index(core.upper())
                seventh = any(ch.isdigit() for ch in n)
                quality = str(diatonic_chords(key.root, key.scale, sevenths=seventh)[degree]["quality"])
                case, suffix = _QUALITY_SPELLING.get(quality, ("U", ""))
                n = (_ROMAN[degree] if case == "U" else _ROMAN[degree].lower()) + suffix
        fixed.append(n)
    return fixed


# ── harmony ──────────────────────────────────────────────────────────────

def _extend(pitches: List[int], key: KeySpec, level: str) -> List[int]:
    """Diatonic 7th (and 9th for 'extended') stacked on a triad; borrowed roots get a minor 7th."""
    if level == "triads" or len(pitches) >= 4:
        return pitches
    pcs = [(note_to_pc(key.root) + i) % 12 for i in scale_intervals(key.scale)]
    root = pitches[0]
    extra: List[int] = []
    if len(pcs) == 7 and root % 12 in pcs:
        idx = pcs.index(root % 12)
        seventh = (pcs[(idx + 6) % 7] - root) % 12
        extra.append(root + seventh)
        if level == "extended":
            extra.append(root + 12 + (pcs[(idx + 1) % 7] - root) % 12)
    else:
        extra.append(root + 10)
    return pitches + extra


def harmony_timeline(ctx: Context, bars: int, octave: int = 4) -> List[Dict[str, Any]]:
    hkey = harmony_key(ctx.key)
    timeline = chord_timeline(list(ctx.numerals), hkey.root, hkey.scale, bars,
                              beats_per_bar=ctx.bar_beats, bars_per_chord=ctx.bars_per_chord, octave=octave)  # type: ignore[arg-type]
    for entry in timeline:
        entry["pitches"] = _extend(list(entry["pitches"]), hkey, ctx.extensions)
    return timeline


# ── register ─────────────────────────────────────────────────────────────

def fit_register(notes: List[RawNote], low: int, high: int) -> List[RawNote]:
    """Fold out-of-range pitches by octaves; never drop notes."""
    for n in notes:
        p = int(n["pitch"])
        while p < low and p + 12 <= 127:
            p += 12
        while p > high and p - 12 >= 0:
            p -= 12
        n["pitch"] = p
    return notes


# ── melody ───────────────────────────────────────────────────────────────

def _chord_at(timeline: List[Dict[str, Any]], t: float) -> Dict[str, Any]:
    for c in timeline:
        if c["start"] <= t < c["start"] + c["length"]:
            return c
    return timeline[-1]


def _rhythm_cell(grid: Grid, bars: int, density: float, rng: random.Random) -> List[int]:
    """Onset steps for a phrase: strong positions likelier, at least two onsets per bar."""
    steps = grid.steps_per_bar * bars
    onsets: List[int] = []
    for s in range(steps):
        w = grid.metric_weight(s)
        chance = density * (0.25 + w / 4.0) if s % max(1, grid.steps_per_beat // 2) == 0 else density * 0.12
        if s == 0 or rng.random() < chance:
            onsets.append(s)
    for b in range(bars):
        in_bar = [s for s in onsets if b * grid.steps_per_bar <= s < (b + 1) * grid.steps_per_bar]
        if len(in_bar) < 2:
            onsets.append(b * grid.steps_per_bar + grid.steps_per_bar // 2)
    phrase_end = steps - grid.steps_per_beat                     # breathe before the next phrase
    return sorted({s for s in onsets if s < phrase_end} | {0})


def melody(timeline: List[Dict[str, Any]], ctx: Context, bars: int, center: int = 74, density: float = 0.5,
           phrase_bars: int = 2, seed: int = 0) -> List[RawNote]:
    """Question/answer phrases: A (ends open on a chord tone), A' (same rhythm, ends on the tonic),
    then B (new rhythm) and A'' in longer forms. Strong beats take chord tones, weak beats move
    by step; leaps over a 4th are followed by a step back (gap fill); contour arches."""
    rng = random.Random(seed)
    grid = ctx.grid
    tonic_pc = note_to_pc(ctx.key.root)
    pool = scale_pitches(ctx.key.root, ctx.key.scale, center - 12, center + 12)
    phrase_bars = max(1, min(phrase_bars, bars))
    cells = {"A": _rhythm_cell(grid, phrase_bars, density, rng), "B": _rhythm_cell(grid, phrase_bars, density * 1.1, rng)}
    plan = ["A", "A'", "B", "A''"]
    notes: List[RawNote] = []
    prev: int = min(pool, key=lambda p: abs(p - center))
    pitch: int
    phrase_count = max(1, bars // phrase_bars)
    for k in range(phrase_count):
        label = plan[k % len(plan)]
        cell = cells["B" if label == "B" else "A"]
        closing = label != "A" and (k % 2 == 1 or k == phrase_count - 1)
        t0 = k * phrase_bars * ctx.bar_beats
        n_onsets = len(cell)
        for j, s in enumerate(cell):
            t = t0 + s * grid.step
            nxt = cell[j + 1] * grid.step if j + 1 < n_onsets else phrase_bars * ctx.bar_beats - grid.step
            dur = max(grid.step, min(2.0, (nxt - s * grid.step) * 0.92))
            chord = _chord_at(timeline, t)
            chord_pcs = {p % 12 for p in chord["pitches"]}
            strong = grid.metric_weight(s) >= 2 or j == 0
            arch = 1 if j < n_onsets / 2 else -1                    # rise then fall
            if j == n_onsets - 1:
                targets = [p for p in pool if p % 12 == tonic_pc] if closing else [
                    p for p in pool if p % 12 in chord_pcs and p % 12 != tonic_pc]
                pitch = min(targets or pool, key=lambda p: (abs(p - prev), p))
                dur = max(dur, min(1.5, phrase_bars * ctx.bar_beats - s * grid.step - 0.05))
            elif strong:
                cands = [p for p in pool if p % 12 in chord_pcs and abs(p - prev) <= 9] or pool
                pitch = min(cands, key=lambda p: (abs(p - (prev + 2 * arch)), p))
            else:
                idx = min(range(len(pool)), key=lambda i: abs(pool[i] - prev))
                step_dir = arch if rng.random() < 0.75 else -arch
                pitch = pool[max(0, min(len(pool) - 1, idx + step_dir))]
            # gap fill: after a leap over a 4th, move back by step
            if len(notes) >= 2 and abs(prev - int(notes[-2]["pitch"])) > 5:
                direction = -1 if prev > int(notes[-2]["pitch"]) else 1
                stepped = [p for p in pool if 0 < (p - prev) * direction <= 3]
                if stepped and not strong:
                    pitch = min(stepped, key=lambda p: abs(p - prev))
            velocity = 92 if strong else 78
            notes.append({"pitch": pitch, "start_time": round(t, 4), "duration": round(dur, 4),
                          "velocity": velocity, "mute": False})
            prev = pitch
    return notes


# ── per-role generation ──────────────────────────────────────────────────

def _scale_velocity(notes: List[RawNote], energy: float) -> List[RawNote]:
    factor = 0.78 + 0.3 * max(0.0, min(1.0, energy))
    for n in notes:
        n["velocity"] = int(max(1, min(127, round(float(n["velocity"]) * factor))))
    return notes


def _integral_meter(ctx: Context) -> bool:
    return float(ctx.bar_beats).is_integer() and ctx.meter[1] == 4


def _generic_bass(timeline: List[Dict[str, Any]], ctx: Context, octave: int) -> List[RawNote]:
    """Any-meter bass: root on each metric pulse, fifth on the secondary pulse."""
    grid = ctx.grid
    notes: List[RawNote] = []
    for chord in timeline:
        root = 12 * (octave + 1) + chord["root"] % 12
        t = chord["start"]
        end = chord["start"] + chord["length"]
        while t < end - 1e-6:
            s = int(round((t % ctx.bar_beats) / grid.step))
            w = grid.metric_weight(s)
            if w >= 3:
                notes.append({"pitch": root if w == 4 else root + 7, "start_time": round(t, 4),
                              "duration": round(min(1.4, end - t) * 0.95, 4), "velocity": 104 if w == 4 else 92, "mute": False})
            t += grid.step
    return notes


def _generic_chords(timeline: List[Dict[str, Any]], ctx: Context, style: str, center: int = 62,
                    bass_present: bool = False) -> List[RawNote]:
    notes: List[RawNote] = []
    grid = ctx.grid
    voicings = voiced_timeline(timeline, center, "spread" if style == "sustained" else "close", bass_present)
    for chord, voiced in zip(timeline, voicings):
        pulses = [chord["start"]] if style == "sustained" else [
            chord["start"] + i * grid.step for i in range(int(round(chord["length"] / grid.step)))
            if grid.metric_weight(int(round(((chord["start"] + i * grid.step) % ctx.bar_beats) / grid.step))) >= 3]
        for k, t in enumerate(pulses):
            length = chord["length"] if style == "sustained" else min(0.9, chord["start"] + chord["length"] - t)
            for p in voiced:
                notes.append({"pitch": p, "start_time": round(t, 4), "duration": round(length * 0.96, 4),
                              "velocity": 80 if k else 88, "mute": False})
    return notes


STYLE_CENTER = {"skank": 66, "double_skank": 64, "bubble": 55, "broken": 60, "sustained": 60, "stabs": 64,
                "pop_pulse": 62, "arp_up": 67, "arp_updown": 66, "dembow_chords": 63, "montuno": 64, "requinto": 62}


@dataclass(frozen=True)
class PartSpec:
    """One part of a piece as the ensemble decided it: its role, style and register."""
    role: str
    style: str
    center: Optional[int] = None
    name: str = ""


def role_style(role: str, profile: Profile) -> str:
    spec: Dict[str, Any] = dict(profile["roles"].get(role, {}))
    return str(spec.get("style") or DEFAULT_STYLE.get(role, ""))


# The rhythmic slots a comping style occupies. Two parts sharing a slot (other than the downbeat, which
# everyone may share) double each other.
SLOTS: Dict[str, Tuple[str, ...]] = {
    "skank": ("backbeat",), "double_skank": ("offbeat",), "bubble": ("offbeat", "sixteenth"), "stabs": ("offbeat",),
    "pop_pulse": ("downbeat", "offbeat"), "broken": ("downbeat", "offbeat"), "sustained": ("downbeat",),
    "arp_up": ("downbeat", "offbeat", "sixteenth"), "arp_updown": ("downbeat", "offbeat"),
    "dembow_chords": ("downbeat", "sixteenth"), "montuno": ("downbeat", "offbeat"), "requinto": ("downbeat", "offbeat"),
}


def _clashes(style: str, taken: Sequence[str]) -> bool:
    mine = set(SLOTS.get(style, ())) - {"downbeat"}
    return any(mine & (set(SLOTS.get(t, ())) - {"downbeat"}) or t == style for t in taken)


def ensemble(parts: Sequence[Tuple[str, Optional[str], str]], profile: Profile,
             priority: Optional[Sequence[int]] = None) -> List[PartSpec]:
    """Styles and registers for all parts of one piece, chosen together.

    parts: (role, style or None for the profile's, track name). Comping parts must interlock: a part
    whose rhythm lands where another part already plays (two skanks, a broken Rhodes on the same
    off-beats as an organ bubble) moves to its complement, then to held chords. Parts with higher
    priority (a style the producer's words asked for in this genre) keep theirs first. Each harmony part
    sits in the register its style lives in (the skank high, the bubble low, pads in the middle)."""
    order = sorted(range(len(parts)), key=lambda i: -(priority[i] if priority else 0))
    chosen: Dict[int, str] = {}
    taken: List[str] = []
    for i in order:
        role, style, _ = parts[i]
        pick = style or role_style(role, profile)
        if role in HARMONY_ROLES and role != "pad":
            for option in (pick, COMPLEMENT.get(pick, "sustained"), "sustained"):
                if not _clashes(option, taken):
                    pick = option
                    break
            taken.append(pick)
        chosen[i] = pick
    out: List[PartSpec] = []
    for i, (role, _, name) in enumerate(parts):
        center = STYLE_CENTER.get(chosen[i]) if role in HARMONY_ROLES or role == "arp" else None
        out.append(PartSpec(role=role, style=chosen[i], center=center, name=name))
    return out


def generate_part(role: str, profile: Profile, ctx: Context, bars: int, energy: float = 0.6,
                  style: Optional[str] = None, seed: Optional[int] = None, fill: bool = False,
                  with_percussion_track: bool = False, center: Optional[int] = None,
                  under_melody: bool = False) -> MidiPattern:
    """One role's clip for `bars` bars. `style` overrides the profile's style for the role.

    The part knows the piece (ctx.roles): chords drop their roots over a bass, calm sections thin busy
    comping out, harmony steps back a little under a melody, and every part shares the piece's swing."""
    seed = ctx.seed if seed is None else seed
    spec: Dict[str, Any] = dict(profile["roles"].get(role, {}))
    style = style or str(spec.get("style") or DEFAULT_STYLE.get(role, ""))
    low, high = ROLE_RANGES.get(role, (0, 127))
    grid = ctx.grid
    raw: List[RawNote]
    description = ""
    rhythm_conv = dict(profile["rhythm"])
    rhythm_conv.update(ctx.rhythm)
    rhythm_conv["swing"] = ctx.swing
    rhythm_conv["swing_unit"] = ctx.swing_unit
    bass_present = "bass" in ctx.roles and role != "bass"
    calm = energy < CALM

    if role in ("drums", "percussion"):
        parts = "percussion" if role == "percussion" else ("kit" if with_percussion_track else "all")
        if role == "percussion" and not rhythm_conv.get("percussion"):
            rhythm_conv["percussion"] = list(spec.get("pattern") or [{"voice": "shaker", "hits": 8, "rotation": 0}])
        raw = generate_drums(rhythm_conv, grid, bars, seed=seed, energy=energy, humanize=ctx.humanize,
                             evolve_rate=0.15 + 0.35 * ctx.complexity, fill=fill, parts=parts,
                             phrase_pickups=role == "drums")
        description = "%s: kick %s, snare %s, hats %s, swing %d%%" % (
            role, rhythm_conv.get("kick"), rhythm_conv.get("snare"), rhythm_conv.get("hats"), feel_mod.swing_percent(ctx.swing))
    else:
        octave = 1 if role == "bass" else 4
        timeline = harmony_timeline(ctx, bars, octave=octave if role != "bass" else 4)
        integral = _integral_meter(ctx)
        bpb = int(ctx.bar_beats)
        if role == "bass":
            if "bass" in ctx.emphasis:
                style = LEAD_BASS.get(style, style)
            raw = (render_bass(style, timeline, ctx.key.root, ctx.key.scale, octave=int(spec.get("octave", 1)),
                               beats_per_bar=bpb, seed=seed) if integral and style in BASS_STYLES
                   else _generic_bass(timeline, ctx, int(spec.get("octave", 1))))
        elif role == "lead":
            density = 0.3 + 0.5 * ctx.complexity * (0.6 + 0.4 * energy)
            if style == "melody" or style not in LEAD_STYLES or not integral:
                raw = melody(timeline, ctx, bars, center=ROLE_CENTER["lead"], density=density,
                             phrase_bars=2 if bars <= 8 else 4, seed=seed)
                style = "melody"
            else:
                raw = render_lead(style, timeline, ctx.key.root, ctx.key.scale, center=ROLE_CENTER["lead"],
                                  beats_per_bar=bpb, seed=seed)
        else:
            if style not in CHORD_STYLES:
                style = DEFAULT_STYLE.get(role, "sustained")
            if calm and style in SPARSER and role != "pad":
                style = SPARSER[style]
            where = center or STYLE_CENTER.get(style) or ROLE_CENTER.get(role, 62)
            raw = (render_chords(style, timeline, center=where, beats_per_bar=bpb, seed=seed, bass_present=bass_present)
                   if integral else _generic_chords(timeline, ctx, "sustained" if style == "sustained" else "pulse",
                                                    where, bass_present))
        if role == "bass" and ctx.deep_bass:
            low, high = DEEP_BASS_RANGE
        raw = fit_register(raw, low, high)
        raw = feel_mod.apply_swing(raw, ctx.swing, ctx.swing_unit)
        raw = feel_mod.humanize(raw, ctx.humanize, seed + 1, ctx.bar_beats, anchor=feel_mod.pulse(ctx.meter))
        raw = feel_mod.phrase_dynamics(raw, 4 * ctx.bar_beats, 0.08 if role == "lead" else 0.05)
        raw = feel_mod.trim_overlaps(feel_mod.pocket(raw, ctx.pocket.get(role, 0.0), bars * ctx.bar_beats))
        description = "%s: %s over %s" % (role, style, " ".join(ctx.numerals))
        if ctx.swing > 0:
            description += ", swing %d%%" % feel_mod.swing_percent(ctx.swing)
    raw = _scale_velocity(raw, energy)
    if (under_melody or "bass" in ctx.emphasis) and role in HARMONY_ROLES:
        raw = [dict(n, velocity=max(1, int(round(float(n["velocity"]) * 0.92)))) for n in raw]
    length = bars * ctx.bar_beats
    notes = [Note(pitch=int(n["pitch"]), start_time=max(0.0, float(n["start_time"])),
                  duration=max(0.01, min(float(n["duration"]), length - float(n["start_time"]))),
                  velocity=float(max(1, min(127, int(n["velocity"])))), mute=bool(n.get("mute", False)))
             for n in sorted(raw, key=lambda n: (float(n["start_time"]), int(n["pitch"]))) if float(n["start_time"]) < length]
    return MidiPattern(role=role, bars=bars, length_beats=length, notes=notes, seed=seed, description=description)


def make_context(profile: Profile, key: KeySpec, numerals: Sequence[str], seed: int, complexity: str = "moderate",
                 meter: Optional[Tuple[int, int]] = None, rhythm_words: Sequence[str] = ()) -> Context:
    harmony = profile["harmony"]
    rhythm: Dict[str, Any] = {}
    words = set(rhythm_words)
    if "swing" in words:
        rhythm["swing"] = max(0.45, float(profile["rhythm"].get("swing", 0)))
    if "straight" in words:
        rhythm["swing"] = 0.0
    if "half_time" in words:
        rhythm.update({"kick": "half_time", "snare": "half_time"})
    if "syncopated" in words and profile["rhythm"].get("kick") in ("backbeat", "four_on_floor"):
        rhythm["percussion"] = list(profile["rhythm"].get("percussion", [])) + [{"voice": "rim", "hits": 5, "rotation": 1}]
    if "polyrhythmic" in words and not profile["rhythm"].get("percussion"):
        rhythm["percussion"] = [{"voice": "conga_high", "hits": 3, "rotation": 0}, {"voice": "shaker", "hits": 7, "rotation": 1}]
    m = meter or (int(profile["meter"][0]), int(profile["meter"][1]))
    swing = float(rhythm.get("swing", profile["rhythm"].get("swing", 0)))
    return Context(key=key, numerals=tuple(numerals), meter=m, bars_per_chord=float(harmony.get("bars_per_chord", 1)),
                   extensions=str(harmony.get("extensions", "triads")), swing=swing,
                   swing_unit=float(profile["rhythm"].get("swing_unit", 0.25)),
                   pocket={str(k): float(v) for k, v in dict(profile["rhythm"].get("pocket") or {}).items()},
                   complexity=COMPLEXITY.get(complexity, 0.5), seed=seed, rhythm=rhythm)


def with_seed(ctx: Context, seed: int) -> Context:
    return replace(ctx, seed=seed)


__all__ = ["Context", "PartSpec", "ROLE_RANGES", "ensemble", "role_style", "SUPPORTED_STYLES", "choose_key", "choose_progression", "choose_tempo",
           "fit_register", "generate_part", "harmony_timeline", "make_context", "melody", "with_seed", "DRUMS"]
