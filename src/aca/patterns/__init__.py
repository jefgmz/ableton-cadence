"""MIDI pattern library: reusable, editable, instrument-independent patterns with variations.

A pattern is plain JSON (data/patterns/*.json built in; <user data dir>/patterns/*.json for the
producer's own). Nothing in a pattern names an instrument or a key:

- drums / percussion: abstract voices ("kick", "snare", "hat_closed", "shaker") on a step grid
  written as strings ("x...x...", X accent, x normal, o ghost, . rest). A voice map turns
  voices into MIDI notes at render time (General MIDI by default, any drum rack by override).
- bass / chords / melody / arp / motif: events relative to the chord of the moment
  ("root", "third", "fifth", "seventh", "octave", "chord") or to the scale ("sd": degree),
  so one pattern fits any key, scale and progression.

render() tiles a pattern over N bars of a given meter, follows the progression and returns
note dicts in beats (quarter notes). Deterministic for a given seed.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from aca.rhythm import feel
from aca.theory import voicing
from aca.theory.core import bar_length_beats, chord_from_numeral, note_to_pc, parse_progression, scale_intervals

Note = Dict[str, Any]
BUILTIN_DIR = Path(__file__).resolve().parent.parent / "data" / "patterns"
ROLES = ("drums", "percussion", "bass", "chords", "melody", "arp", "motif")
DRUM_ROLES = ("drums", "percussion")

# General MIDI drum map: the default only. Every voice can be remapped per track.
GM_VOICES: Dict[str, int] = {
    "kick": 36, "rim": 37, "snare": 38, "clap": 39, "snare_ghost": 38, "tom_low": 41, "hat_closed": 42,
    "tom_mid": 45, "hat_pedal": 44, "hat_open": 46, "tom_high": 48, "crash": 49, "ride": 51, "ride_bell": 53,
    "tambourine": 54, "cowbell": 56, "conga_high": 62, "conga_low": 64, "bongo_high": 60, "bongo_low": 61,
    "shaker": 70, "clave": 75, "woodblock": 76, "perc": 67, "snap": 39, "conga_open": 63, "timbale_high": 65,
    "timbale_low": 66, "cabasa": 69, "maracas": 70, "guiro_short": 73, "guiro_long": 74,
}
STEP_VELOCITY = {"X": 118, "x": 96, "o": 58}
TONES = {"root": 0, "third": 1, "fifth": 2, "seventh": 3}
DEFAULT_CENTER = {"bass": 40, "chords": 62, "melody": 72, "arp": 69, "motif": 72}
_ID = re.compile(r"^[a-z]+/[a-z0-9_]+$")
_VOICE_TONE = re.compile(r"^v([1-9])$")      # v1 = lowest note of the led voicing, v2 the next, ... (wraps up an octave)


class PatternError(ValueError):
    pass


@dataclass(frozen=True)
class RenderContext:
    key: str = "C"
    scale: str = "major"
    progression: Tuple[str, ...] = ("I",)
    bars_per_chord: float = 1.0
    meter: Tuple[int, int] = (4, 4)
    center: Optional[int] = None            # register the part sits around (melodic roles)
    voice_map: Mapping[str, int] = field(default_factory=lambda: dict(GM_VOICES))
    swing: Optional[float] = None           # 0..1 (0 straight, 1 triplet); None = the pattern's own feel
    swing_unit: Optional[float] = None      # beats that swing (0.25 sixteenths, 0.5 eighths); None = pattern's
    humanize: Optional[float] = None        # 0..1; None = the pattern's (or the role's) default
    velocity_scale: float = 1.0
    transpose: int = 0
    seed: int = 0
    phrase: str = "auto"                    # auto (answer bar closes each 4-bar phrase), loop, or e.g. "AAAB"
    bass_present: bool = False              # a bass plays the roots: chords may drop theirs (rootless)
    pocket: Optional[float] = None          # beats behind (> 0) or ahead (< 0) of the grid; None = pattern's
    dynamics: Optional[float] = None        # phrase velocity arc depth; None = role default


# Defaults when neither the context nor the pattern says otherwise.
ROLE_HUMANIZE = {"drums": 0.25, "percussion": 0.3, "bass": 0.2, "chords": 0.25, "melody": 0.25, "arp": 0.1,
                 "motif": 0.2}
ROLE_DYNAMICS = {"drums": 0.04, "percussion": 0.05, "bass": 0.04, "chords": 0.06, "melody": 0.08, "arp": 0.05,
                 "motif": 0.06}
PHRASE_BARS = 4
# Time-keeping voices get metric accents: strongest on the beat, lighter on the off-beat, lightest between.
METRIC_VOICES = ("hat_closed", "ride", "shaker", "tambourine", "maracas", "cabasa")


def _metric_factor(step_in_bar: int, steps_per_beat: int) -> float:
    pos = step_in_bar % steps_per_beat
    if pos == 0:
        return 1.0
    if steps_per_beat % 2 == 0 and pos == steps_per_beat // 2:
        return 0.86
    return 0.74


# ── loading and validation ───────────────────────────────────────────────

def _steps_per_bar(pattern: Mapping[str, Any], meter: Tuple[int, int]) -> int:
    return int(round(bar_length_beats(meter[0], meter[1]) * int(pattern.get("steps_per_beat", 4))))


def validate_pattern(p: Mapping[str, Any]) -> List[str]:
    """Problems with a pattern definition (empty list = valid)."""
    problems: List[str] = []
    pid = str(p.get("id", ""))
    if not _ID.match(pid):
        problems.append("id '%s' must look like 'role/name' (lowercase)" % pid)
    role = p.get("role")
    if role not in ROLES:
        problems.append("%s: role must be one of %s" % (pid, ", ".join(ROLES)))
    if pid and role and not pid.startswith(str(role) + "/"):
        problems.append("%s: id must start with its role" % pid)
    variations = p.get("variations")
    own_feel = p.get("feel", {})
    if not isinstance(own_feel, dict):
        problems.append("%s: feel must be an object" % pid)
    else:
        for name in ("swing", "humanize"):
            value = own_feel.get(name)  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
            if value is not None and not (isinstance(value, (int, float)) and 0 <= value <= 1):
                problems.append("%s: feel.%s must be between 0 and 1" % (pid, name))
        unit = own_feel.get("swing_unit")  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
        if unit is not None and unit not in (0.25, 0.5):
            problems.append("%s: feel.swing_unit must be 0.25 or 0.5" % pid)
    if p.get("voicing", "close") not in voicing.STYLES:
        problems.append("%s: voicing must be one of %s" % (pid, ", ".join(voicing.STYLES)))
    if isinstance(variations, dict) and p.get("answer") is not None and p.get("answer") not in variations:
        problems.append("%s: answer '%s' is not one of its variations" % (pid, p.get("answer")))
    if not isinstance(variations, dict) or not variations:
        problems.append("%s: needs at least one variation" % pid)
        return problems
    meters = [tuple(m) for m in p.get("meters", [[4, 4]])]  # pyright: ignore[reportUnknownArgumentType, reportUnknownVariableType]
    bars = int(p.get("bars", 1))
    if bars < 1:
        problems.append("%s: bars must be >= 1" % pid)
    for name, var in variations.items():  # pyright: ignore[reportUnknownVariableType]
        if not isinstance(var, dict):
            problems.append("%s/%s: variation must be an object" % (pid, name))
            continue
        for meter in meters:  # pyright: ignore[reportUnknownVariableType]
            spb = _steps_per_bar(p, (int(meter[0]), int(meter[1])))  # pyright: ignore[reportUnknownArgumentType]
            total = spb * bars
            if role in DRUM_ROLES:
                for voice, steps in var.items():  # pyright: ignore[reportUnknownVariableType]
                    if voice == "note":
                        continue
                    if voice not in GM_VOICES:
                        problems.append("%s/%s: unknown drum voice '%s'" % (pid, name, voice))
                    text = str(steps).replace(" ", "|").replace("|", "")  # pyright: ignore[reportUnknownArgumentType]
                    if len(text) != total:
                        problems.append("%s/%s: voice '%s' has %d steps, %d/%d needs %d" % (
                            pid, name, voice, len(text), meter[0], meter[1], total))
                    if set(text) - set("Xxo."):
                        problems.append("%s/%s: voice '%s' uses characters other than X x o ." % (pid, name, voice))
            else:
                events = var.get("events")  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
                if var.get("mode") == "arp":  # pyright: ignore[reportUnknownMemberType]
                    continue
                if not isinstance(events, list) or not events:
                    problems.append("%s/%s: needs events (or mode 'arp')" % (pid, name))
                    continue
                for e in events:  # pyright: ignore[reportUnknownVariableType]
                    at, ln = float(e.get("at", -1)), float(e.get("len", 0))  # pyright: ignore[reportUnknownMemberType, reportUnknownArgumentType]
                    if at < 0 or ln <= 0 or at >= total:
                        problems.append("%s/%s: event at %s len %s is outside %d steps" % (pid, name, at, ln, total))
                    if "tone" in e and e["tone"] not in (*TONES, "octave", "chord", "ninth", "approach", "next_root",
                                                         "low_fifth") and not _VOICE_TONE.match(str(e["tone"])):  # pyright: ignore[reportUnknownArgumentType]
                        problems.append("%s/%s: unknown tone '%s'" % (pid, name, e["tone"]))
    return problems


def _read(directory: Path, source: str) -> Tuple[Dict[str, Dict[str, Any]], List[str]]:
    found: Dict[str, Dict[str, Any]] = {}
    errors: List[str] = []
    if not directory.is_dir():
        return found, errors
    for path in sorted(directory.glob("*.json")):
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            errors.append("%s: unreadable (%s)" % (path.name, e))
            continue
        items: List[Any] = list(raw) if isinstance(raw, list) else list(raw.get("patterns", [raw]))  # pyright: ignore[reportUnknownArgumentType]
        for item in items:
            if not isinstance(item, dict):
                errors.append("%s: every pattern must be an object" % path.name)
                continue
            pattern: Dict[str, Any] = dict(item)  # pyright: ignore[reportUnknownArgumentType]
            problems = validate_pattern(pattern)
            if problems:
                errors.extend("%s: %s" % (path.name, p) for p in problems)
                continue
            pattern["source"] = source
            found[str(pattern["id"])] = pattern
    return found, errors


class PatternLibrary:
    """Built-in patterns plus the producer's own (same id overrides a built-in)."""

    def __init__(self, extra_dirs: Sequence[Path] = ()):
        self.patterns, self.load_errors = _read(BUILTIN_DIR, "builtin")
        for d in extra_dirs:
            found, errors = _read(d, "user")
            self.patterns.update(found)
            self.load_errors.extend(errors)

    def get(self, pattern_id: str) -> Dict[str, Any]:
        if pattern_id not in self.patterns:
            near = [k for k in self.patterns if k.split("/")[-1] in pattern_id or pattern_id in k][:5]
            raise PatternError("Unknown pattern '%s'%s" % (pattern_id, (" (did you mean %s?)" % ", ".join(near)) if near else ""))
        return self.patterns[pattern_id]

    def find(self, role: Optional[str] = None, tag: Optional[str] = None,
             meter: Optional[Tuple[int, int]] = None) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        for p in self.patterns.values():
            if role and p["role"] != role:
                continue
            if tag and tag not in p.get("tags", []):
                continue
            if meter and not supports_meter(p, meter):
                continue
            out.append(p)
        return sorted(out, key=lambda p: str(p["id"]))

    def summary(self, pattern_id: str) -> Dict[str, Any]:
        p = self.get(pattern_id)
        return {"id": p["id"], "role": p["role"], "name": p.get("name", p["id"]), "description": p.get("description", ""),
                "tags": p.get("tags", []), "meters": p.get("meters", [[4, 4]]), "bars": p.get("bars", 1),
                "variations": sorted(p["variations"]), "source": p.get("source")}


def supports_meter(pattern: Mapping[str, Any], meter: Tuple[int, int]) -> bool:
    return [int(meter[0]), int(meter[1])] in [[int(m[0]), int(m[1])] for m in pattern.get("meters", [[4, 4]])]


def variation_names(pattern: Mapping[str, Any]) -> List[str]:
    """Playable variations in order (fills are separate)."""
    return sorted(k for k in pattern["variations"] if k != "fill")


def compatible_roles(track_role: str) -> Tuple[str, ...]:
    """Pattern roles a track role can play (a keys track can take chords, an arp or a motif)."""
    return {
        "drums": ("drums", "percussion"), "percussion": ("percussion", "drums"), "bass": ("bass", "motif"),
        "chords": ("chords", "arp"), "keys": ("chords", "arp", "motif", "melody"), "pad": ("chords", "arp"),
        "lead": ("melody", "motif", "arp"), "melody": ("melody", "motif"), "arp": ("arp",),
        "vocal": ("melody", "motif"), "fx": ("motif", "arp", "chords"), "motif": ("motif", "melody"),
    }.get(track_role, ROLES)


# ── rendering ────────────────────────────────────────────────────────────

def _numeral_at(ctx: RenderContext, beat: float, bar_beats: float) -> int:
    span = max(0.25, ctx.bars_per_chord) * bar_beats
    return int(beat // span + 1e-9)


def _chord_at(ctx: RenderContext, beat: float, bar_beats: float) -> List[int]:
    numerals = list(ctx.progression) or ["I"]
    numeral = numerals[_numeral_at(ctx, beat, bar_beats) % len(numerals)]
    return list(chord_from_numeral(numeral, ctx.key, ctx.scale)["pitches"])  # pyright: ignore[reportUnknownArgumentType]


def _near(pitch_class_pitch: int, center: int) -> int:
    p = pitch_class_pitch
    while p - center > 6:
        p -= 12
    while center - p > 6:
        p += 12
    return p


def _chord_tone(chord: List[int], tone: str, center: int) -> List[int]:
    root = chord[0]
    if tone == "chord":
        voiced = [_near(p, center) for p in chord]
        return sorted(set(voiced))
    if tone == "octave":
        return [_near(root, center) + 12]
    if tone == "ninth":
        return [_near(root + 14, center + 7)]
    idx = TONES.get(tone, 0)
    if idx < len(chord):
        pitch = chord[idx]
    else:                                   # seventh asked of a triad: use the octave
        pitch = root + 12
    return [_near(pitch, center)]


class _Voicer:
    """Voicings for every chord change in a clip, led smoothly across the whole clip (and its loop)."""

    def __init__(self, pattern: Mapping[str, Any], ctx: RenderContext, length: float, bar_beats: float, center: int):
        style = str(pattern.get("voicing", "close"))
        spread = style == "spread"
        self.ctx, self.bar_beats = ctx, bar_beats
        changes = _numeral_at(ctx, max(0.0, length - 1e-6), bar_beats) + 1
        chords = [_chord_at(ctx, i * max(0.25, ctx.bars_per_chord) * bar_beats + 1e-6, bar_beats) for i in range(changes)]
        low = center - (12 if spread else 10)
        high = center + (16 if spread else 14)
        self.voiced = voicing.lead(chords, low=low, high=high, style=style if style in voicing.STYLES else "close",
                                   bass_present=ctx.bass_present, center=center + (2 if not spread else 0),
                                   max_voices=int(pattern.get("max_voices", 4)), loop=True)

    def at(self, beat: float) -> List[int]:
        i = _numeral_at(self.ctx, beat + 1e-6, self.bar_beats)
        return self.voiced[min(i, len(self.voiced) - 1)]


def _scale_degree(ctx: RenderContext, degree: int, center: int, octave: int) -> int:
    intervals = scale_intervals(ctx.scale)
    n = len(intervals)
    d = degree - 1
    pitch = note_to_pc(ctx.key) + intervals[d % n] + 12 * (d // n)
    return _near(pitch + 60, center) + 12 * octave


def feel_for(pattern: Mapping[str, Any], ctx: RenderContext) -> feel.Feel:
    """The feel a render uses: the context wins, then the pattern's own 'feel', then the role default."""
    own: Mapping[str, Any] = pattern.get("feel") or {}
    role = str(pattern.get("role"))
    triplet_grid = int(pattern.get("steps_per_beat", 4)) % 2 == 1
    swing = 0.0 if triplet_grid else float(ctx.swing if ctx.swing is not None else own.get("swing", 0.0))
    unit = float(ctx.swing_unit if ctx.swing_unit is not None else own.get("swing_unit", 0.25))
    hum = float(ctx.humanize if ctx.humanize is not None else own.get("humanize", ROLE_HUMANIZE.get(role, 0.2)))
    pock = float(ctx.pocket if ctx.pocket is not None else own.get("pocket", 0.0))
    return feel.Feel(swing=max(0.0, min(1.0, swing)), unit=unit, humanize=max(0.0, min(1.0, hum)), pocket=pock)


def phrase_plan(pattern: Mapping[str, Any], variation: str, bars: int, phrase: str = "auto") -> List[str]:
    """The variation each pattern unit plays. 'loop' repeats `variation`; 'auto' repeats it and closes every
    4-bar phrase with the next variation as an answer (clips of 4 bars or more); an explicit plan such as
    "AAAB" or "A A B C" is cycled over the clip."""
    variations: Mapping[str, Any] = pattern["variations"]
    pat_bars = max(1, int(pattern.get("bars", 1)))
    units = max(1, -(-bars // pat_bars))
    text = (phrase or "auto").strip()
    if text == "loop":
        return [variation] * units
    if text != "auto":
        tokens = text.split() if " " in text else list(text)
        unknown = [t for t in tokens if t not in variations or t == "fill"]
        if not tokens or unknown:
            raise PatternError("phrase '%s' names variations %s has no %s" % (
                text, pattern["id"], ", ".join(sorted(set(unknown))) or "(empty)"))
        return [tokens[u % len(tokens)] for u in range(units)]
    names = variation_names(pattern)
    if "answer" in pattern:                 # the pattern says which variation answers (null: none does)
        answer = str(pattern["answer"] or variation)
    else:
        answer = names[(names.index(variation) + 1) % len(names)] if variation in names and len(names) > 1 else variation
    per_phrase = max(1, PHRASE_BARS // pat_bars)
    if bars < PHRASE_BARS or answer == variation:
        return [variation] * units
    return [answer if u % per_phrase == per_phrase - 1 else variation for u in range(units)]


def _finish(notes: List[Note], ctx: RenderContext, length: float, strong: float, pattern: Mapping[str, Any],
            bar_beats: float) -> List[Note]:
    role = str(pattern.get("role"))
    f = feel_for(pattern, ctx)
    depth = ROLE_DYNAMICS.get(role, 0.05) if ctx.dynamics is None else ctx.dynamics
    scaled = [dict(n, velocity=float(n["velocity"]) * ctx.velocity_scale,
                   pitch=max(0, min(127, int(n["pitch"]) + ctx.transpose)), mute=False) for n in notes]
    shaped = feel.apply(scaled, f, ctx.seed, bar_beats=bar_beats, length=length, phrase_beats=PHRASE_BARS * bar_beats,
                        dynamics=depth, anchor=strong)
    out: List[Note] = []
    for n in shaped:
        out.append({"pitch": int(n["pitch"]), "start_time": round(float(n["start_time"]), 4),
                    "duration": round(max(0.01, float(n["duration"])), 4),
                    "velocity": int(max(1, min(127, round(float(n["velocity"]))))), "mute": False})
    return sorted(out, key=lambda n: (n["start_time"], n["pitch"]))


def render(pattern: Mapping[str, Any], variation: str, bars: int, ctx: RenderContext, fill: bool = False,
           voices: Sequence[str] = ()) -> List[Note]:
    """Notes for `bars` bars. fill=True swaps the last bar for the pattern's 'fill' variation if it has one.
    voices limits a drum pattern to some voices (a kick-only track, a hats-only track).

    The clip is phrased (ctx.phrase), voiced as one progression (smooth voice leading, no clusters, rootless
    over a bass), then given its feel: swing, a phrase arc, humanisation that keeps chords together."""
    if not supports_meter(pattern, ctx.meter):
        raise PatternError("%s is written for %s, not %d/%d" % (
            pattern["id"], ", ".join("%d/%d" % (m[0], m[1]) for m in pattern.get("meters", [[4, 4]])), ctx.meter[0], ctx.meter[1]))
    variations: Mapping[str, Any] = pattern["variations"]
    if variation not in variations:
        raise PatternError("%s has no variation '%s' (has %s)" % (pattern["id"], variation, ", ".join(sorted(variations))))
    bar_beats = bar_length_beats(*ctx.meter)
    spb_beat = int(pattern.get("steps_per_beat", 4))
    step = 1.0 / spb_beat
    pat_bars = int(pattern.get("bars", 1))
    length = bars * bar_beats
    plan = phrase_plan(pattern, variation, bars, ctx.phrase)
    role = str(pattern["role"])
    center = ctx.center or int(pattern.get("center", DEFAULT_CENTER.get(role, 64)))
    voicer: Optional[_Voicer] = None
    notes: List[Note] = []
    for u, bar in enumerate(range(0, bars, pat_bars)):
        use_fill = fill and "fill" in variations and bar + pat_bars >= bars
        var: Mapping[str, Any] = variations["fill" if use_fill else plan[u]]
        offset = bar * bar_beats
        if role in DRUM_ROLES:
            for voice, raw in var.items():
                if voice == "note" or (voices and voice not in voices):
                    continue
                pitch = int(ctx.voice_map.get(voice, GM_VOICES.get(voice, 38)))
                text = str(raw).replace(" ", "").replace("|", "")
                metric = voice in METRIC_VOICES
                for i, ch in enumerate(text):
                    if ch == ".":
                        continue
                    vel = STEP_VELOCITY[ch]
                    if metric and ch == "x":        # a drummer's hats lean on the beat, lighter between
                        vel *= _metric_factor(i, spb_beat)
                    notes.append({"pitch": pitch, "start_time": offset + i * step,
                                  "duration": step * 0.9, "velocity": vel})
        elif var.get("mode") == "arp":
            notes.extend(_arp(var, ctx, offset, pat_bars * bar_beats, bar_beats, role))
        else:
            for e in var["events"]:
                at = float(e["at"])
                start = offset + at * step
                if start >= length - 1e-9:
                    continue
                dur = float(e["len"]) * step * float(e.get("gate", 0.95))
                chord = _chord_at(ctx, start, bar_beats)
                octave = int(e.get("oct", 0))
                tone = str(e.get("tone", "root"))
                if "sd" in e:
                    pitches = [_scale_degree(ctx, int(e["sd"]), center, octave)]
                elif tone == "approach":
                    nxt = _chord_at(ctx, offset + (at + float(e["len"])) * step + 1e-6, bar_beats)
                    target = _near(nxt[0], center)
                    pitches = [target - 1 if target - 1 != _near(chord[0], center) else target + 1]
                elif _VOICE_TONE.match(tone):       # one note of the led voicing: arpeggios that voice-lead
                    if voicer is None:
                        voicer = _Voicer(pattern, ctx, length, bar_beats, center)
                    chord_notes = sorted(voicer.at(start))
                    i = int(tone[1:]) - 1
                    pitches = [chord_notes[i % len(chord_notes)] + 12 * (i // len(chord_notes)) + 12 * octave]
                elif tone == "low_fifth":           # the fifth under the root (cumbia, polka, country bass)
                    pitches = [_near(chord[0], center) - 5 + 12 * octave]
                elif tone == "next_root":           # anticipation: the next bar's root, played early (tumbao)
                    nxt = _chord_at(ctx, offset + pat_bars * bar_beats + 1e-6, bar_beats)
                    pitches = [_near(nxt[0], center) + 12 * octave]
                elif tone == "chord":
                    if voicer is None:
                        voicer = _Voicer(pattern, ctx, length, bar_beats, center)
                    pitches = [p + 12 * octave for p in voicer.at(start)]
                else:
                    pitches = [p + 12 * octave for p in _chord_tone(chord, tone, center)]
                for p in pitches:
                    notes.append({"pitch": p, "start_time": start, "duration": dur, "velocity": float(e.get("vel", 96))})
    return _finish(notes, ctx, length, feel.pulse(ctx.meter), pattern, bar_beats)


def _arp(var: Mapping[str, Any], ctx: RenderContext, offset: float, span: float, bar_beats: float, role: str) -> List[Note]:
    rate = float(var.get("rate", 0.25))
    order = str(var.get("order", "up"))
    octaves = max(1, int(var.get("octaves", 1)))
    gate = float(var.get("gate", 0.8))
    center = ctx.center or DEFAULT_CENTER.get(role, 69)
    accent_every = int(var.get("accent_every", 4))
    out: List[Note] = []
    t, i = 0.0, 0
    while t < span - 1e-9:
        chord = voicing.voice(_chord_at(ctx, offset + t, bar_beats), low=center - 9, high=center + 9)
        ladder = [p + 12 * o for o in range(octaves) for p in chord]
        if order == "down":
            ladder = ladder[::-1]
        elif order == "updown" and len(ladder) > 2:
            ladder = ladder + ladder[-2:0:-1]
        elif order == "broken" and len(ladder) > 2:
            ladder = [ladder[j] for j in (0, 2, 1, 3, 2, 4, 3, 1) if j < len(ladder)]
        pitch = ladder[i % len(ladder)]
        vel = 104 if accent_every and i % accent_every == 0 else 84
        out.append({"pitch": pitch, "start_time": offset + t, "duration": rate * gate, "velocity": vel})
        t += rate
        i += 1
    return out


def clip_length(bars: int, meter: Tuple[int, int]) -> float:
    return bars * bar_length_beats(*meter)


def context(key: str = "C", scale: str = "major", progression: Sequence[str] | str = "I", **kwargs: Any) -> RenderContext:
    return RenderContext(key=key, scale=scale, progression=tuple(parse_progression(progression)), **kwargs)


_LIBRARY: Dict[Tuple[str, ...], PatternLibrary] = {}


def library(extra_dirs: Sequence[Path] = ()) -> PatternLibrary:
    key = tuple(str(d) for d in extra_dirs)
    if key not in _LIBRARY:
        _LIBRARY[key] = PatternLibrary(extra_dirs)
    return _LIBRARY[key]


def reset_cache() -> None:
    _LIBRARY.clear()


__all__ = ["GM_VOICES", "PatternError", "PatternLibrary", "RenderContext", "ROLES", "clip_length", "compatible_roles",
           "context", "feel_for", "phrase_plan", "library", "render", "reset_cache", "supports_meter", "validate_pattern", "variation_names"]
