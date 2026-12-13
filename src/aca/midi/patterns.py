"""Pattern library: drum grooves, bass lines, chord rhythms and simple leads.

Everything renders to plain note dicts ({pitch, start_time, duration,
velocity, mute}) in beats, so it can be sent straight to add_notes_to_clip.
Drum pitches follow the General MIDI / Ableton Drum Rack layout (C1 = 36).
"""

from __future__ import annotations

import random
from typing import Any, Dict, List, Optional, Sequence

from aca.theory import voicing
from aca.theory.core import chord_from_numeral, parse_progression, scale_pitches

Note = Dict[str, Any]

DRUM_NOTES: Dict[str, int] = {
    "kick": 36, "rim": 37, "snare": 38, "clap": 39, "snare2": 40,
    "tom_low": 41, "hat": 42, "tom_mid": 45, "hat_pedal": 44, "hat_open": 46,
    "tom_high": 48, "crash": 49, "ride": 51, "cowbell": 56, "shaker": 70,
    "conga_high": 62, "conga_low": 64, "clave": 75,
}

# Step grids, 16 steps per 4/4 bar. 'X' accent, 'x' normal, 'o' ghost, '.' rest.
# A voice may hold several bars back to back (32 chars = 2 bars).
DRUM_PATTERNS: Dict[str, Dict[str, Any]] = {
    "one_drop": {
        "genre": "reggae",
        "description": "Reggae one drop: kick and rimshot together on beat 3, swung hats.",
        "swing": 0.3,
        "voices": {
            "kick":     "........X.......",
            "rim":      "........X.......",
            "hat":      "x.o.x.o.x.o.x.o.",
            "hat_open": "..............o.",
        },
    },
    "one_drop_sparse": {
        "genre": "reggae",
        "description": "Intro-friendly one drop: rim on 3 and quarter hats only.",
        "swing": 0.3,
        "voices": {"rim": "........x.......", "hat": "x...o...x...o..."},
    },
    "steppers": {
        "genre": "reggae",
        "description": "Steppers: four-on-the-floor kick under a rimshot on 3.",
        "swing": 0.2,
        "voices": {
            "kick": "X...x...X...x...",
            "rim":  "........X.......",
            "hat":  "x.o.x.o.x.o.x.o.",
        },
    },
    "rockers": {
        "genre": "reggae",
        "description": "Rockers: kick on 1 and 3, snare on 3, busier hats.",
        "swing": 0.25,
        "voices": {
            "kick":  "X.......X.....x.",
            "snare": "........X.......",
            "hat":   "xoxoxoxoxoxoxoxo",
        },
    },
    "pop_backbeat": {
        "genre": "pop",
        "description": "Pop backbeat: kick 1 and 3(+), snare/clap on 2 and 4, eighth hats.",
        "voices": {
            "kick":  "X.......X.x.....",
            "snare": "....X.......X...",
            "clap":  "....x.......x...",
            "hat":   "x.o.x.o.x.o.x.o.",
        },
    },
    "pop_halftime": {
        "genre": "pop",
        "description": "Half-time pop for verses/bridges: snare on 3 only.",
        "voices": {
            "kick":  "X.....x.........",
            "snare": "........X.......",
            "hat":   "x...x...x...x...",
        },
    },
    "four_on_floor": {
        "genre": "house",
        "description": "House: kick every beat, clap on 2 and 4, open hats on the offbeat.",
        "voices": {
            "kick":     "X...X...X...X...",
            "clap":     "....X.......X...",
            "hat":      "o.o.o.o.o.o.o.o.",
            "hat_open": "..x...x...x...x.",
        },
    },
    "boom_bap": {
        "genre": "hiphop",
        "description": "Boom bap: syncopated kick, hard snare on 2 and 4, swung hats.",
        "swing": 0.55,
        "voices": {
            "kick":  "X.........X.x...",
            "snare": "....X.......X...",
            "hat":   "x.o.x.o.x.o.x.o.",
        },
    },
    "lofi": {
        "genre": "lofi",
        "description": "Lo-fi: lazy boom bap with ghost snares and heavy swing.",
        "swing": 0.65,
        "voices": {
            "kick":  "x.......o.x.....",
            "snare": "....x..o....x...",
            "hat":   "o.o.o.o.o.o.o.o.",
        },
    },
    "trap": {
        "genre": "trap",
        "description": "Trap: half-time clap on 3, sparse 808 kick, rolling hats (2 bars).",
        "voices": {
            "kick":  "X......x..X.....X.....x...x.....",
            "clap":  "........X...............X.......",
            "hat":   "x.x.x.x.xxx.x.x.x.x.x.x.x.xxxxxx",
        },
    },
    "dembow": {
        "genre": "reggaeton",
        "description": "Dembow: kick on every beat, snare on the 3-3-2 'boom-ch-boom-chick'.",
        "voices": {
            "kick":  "X...X...X...X...",
            "snare": "...x..x....x..x.",
            "hat":   "x.x.x.x.x.x.x.x.",
        },
    },
    "rock": {
        "genre": "rock",
        "description": "Rock: kick 1 and 3(+), snare 2 and 4, eighth hats.",
        "voices": {
            "kick":  "X.......X.X.....",
            "snare": "....X.......X...",
            "hat":   "x.x.x.x.x.x.x.x.",
        },
    },
    "afrobeats": {
        "genre": "afrobeats",
        "description": "Afrobeats: tresillo-ish kick, rim clave, shaker 16ths.",
        "voices": {
            "kick":   "X.....x...X.....",
            "rim":    "...x..x...x..x..",
            "clap":   "....x.......x...",
            "shaker": "oxoxoxoxoxoxoxox",
        },
    },
    "drum_and_bass": {
        "genre": "dnb",
        "description": "Two-step DnB: kick 1 and 3&, snare 2 and 4 (play at ~172 BPM).",
        "voices": {
            "kick":  "X.........X.....",
            "snare": "....X.......X...",
            "hat":   "x.x.x.x.x.x.x.x.",
        },
    },
}

_VELOCITY = {"X": 120, "x": 100, "o": 64}

BASS_STYLES: Dict[str, str] = {
    "root_whole": "Root held for the whole chord.",
    "root_quarters": "Root on every beat.",
    "root_eighths": "Driving eighth-note root (pop/rock).",
    "root_fifth": "Root on 1, fifth on 3.",
    "octave": "Alternating root and octave eighths (disco/house).",
    "offbeat": "Root on every offbeat eighth (house, garage).",
    "reggae": "Reggae line: root, then chord tones dancing around beat 3.",
    "reggae_lead": "Reggae bass as the lead voice: a two-bar melodic figure (rise through the chord, octave leap, fall back) that the rest of the band leaves room for.",
    "steppers_bass": "Reggae steppers: root on each beat with a pickup.",
    "sub_808": "Long 808 sub notes following the trap kick.",
    "dembow_bass": "Short root hits locked to the dembow kick.",
    "walking": "Walking quarter notes through scale tones toward the next chord.",
    "funk": "Syncopated sixteenths on the one, octave pops and ghost notes.",
    "tumbao": "Salsa tumbao: nothing on the one, the fifth on the 'and' of 2, the next chord's root on 4 (anticipated).",
    "cumbia": "Cumbia: root on 1, fifth on 3, a pickup on the 'and' of 4 into the next bar.",
    "anticipated": "Bachata/latin pop: root on 1, root again on the 'and' of 2, fifth on 3, the next root anticipated on the 'and' of 4.",
}

CHORD_STYLES: Dict[str, str] = {
    "sustained": "Held pad chords for the whole chord length.",
    "skank": "Reggae skank: short stabs on beats 2 and 4.",
    "double_skank": "Double skank: stabs on every offbeat eighth.",
    "pop_pulse": "Steady eighth-note pulse (pop piano/guitar).",
    "stabs": "Short house stabs on the offbeats.",
    "broken": "Bass note on the beat, upper chord tones answering.",
    "arp_up": "Arpeggio up through the chord in sixteenths.",
    "arp_updown": "Arpeggio up and down in eighths.",
    "dembow_chords": "3-3-2 rhythm stabs (reggaeton, afrobeats).",
    "bubble": "Reggae organ bubble: a chord on every off-beat eighth with a softer sixteenth after it.",
    "montuno": "Piano montuno (guajeo): a syncopated eighth-note figure in octaves through the chord tones.",
    "requinto": "Bolero/bachata requinto: the bass note on the beat, the chord arpeggiated up and back in eighths.",
}
# How each chord style is voiced: pads spread out (drop 2), comping stays close.
CHORD_VOICING = {"sustained": "spread"}
# The bar that closes a 4-bar phrase, per style (see phrase_endings).
PHRASE_BARS = 4

LEAD_STYLES: Dict[str, str] = {
    "hook": "Catchy chord-tone hook, repeats every 2 bars with a varied ending.",
    "sparse": "Few long notes on chord tones (intros, breakdowns).",
    "counter": "Off-beat answer phrases in the scale.",
}


def _note(pitch: int, start: float, duration: float, velocity: float) -> Note:
    return {
        "pitch": int(pitch),
        "start_time": round(float(start), 4),
        "duration": round(max(0.05, float(duration)), 4),
        "velocity": int(max(1, min(127, round(velocity)))),
        "mute": False,
    }


def _humanize(notes: List[Note], amount: float, rng: random.Random) -> List[Note]:
    if amount <= 0:
        return notes
    for n in notes:
        n["velocity"] = int(max(1, min(127, n["velocity"] + rng.uniform(-12, 12) * amount)))
        if n["start_time"] > 0:
            n["start_time"] = round(max(0.0, n["start_time"] + rng.uniform(-0.015, 0.015) * amount), 4)
    return notes


# ── drums ────────────────────────────────────────────────────────────────

def render_drums(
    pattern: str | Dict[str, Any],
    bars: int,
    beats_per_bar: int = 4,
    swing: Optional[float] = None,
    fill: bool = False,
    humanize: float = 0.0,
    seed: int = 0,
    voice_map: Optional[Dict[str, int]] = None,
) -> List[Note]:
    """Tile a step pattern across `bars` bars.

    `pattern` is a DRUM_PATTERNS name or an inline {"voices": {...}} dict whose
    voices map a voice name (or a MIDI pitch as a string) to a step string.
    swing (0-1) delays every odd sixteenth by up to a third of a sixteenth.
    """
    if isinstance(pattern, str) and pattern not in DRUM_PATTERNS:
        raise ValueError("Unknown drum pattern '%s'. Known: %s" % (pattern, ", ".join(sorted(DRUM_PATTERNS))))
    spec = DRUM_PATTERNS[pattern] if isinstance(pattern, str) else pattern
    voices: Dict[str, str] = spec.get("voices") or {}
    swing = float(spec.get("swing", 0.0) if swing is None else swing)
    pitch_map = dict(DRUM_NOTES)
    pitch_map.update(voice_map or {})
    steps_per_beat = 4
    step_len = 1.0 / steps_per_beat
    total_steps = bars * beats_per_bar * steps_per_beat
    notes: List[Note] = []

    for voice, grid in voices.items():
        pitch = pitch_map.get(voice)
        if pitch is None:
            try:
                pitch = int(voice)
            except (TypeError, ValueError):
                raise ValueError("Unknown drum voice '%s'" % voice)
        grid = grid.replace(" ", "").replace("|", "")
        if not grid:
            continue
        for step in range(total_steps):
            ch = grid[step % len(grid)]
            if ch not in _VELOCITY:
                continue
            start = step * step_len
            if step % 2 == 1:
                start += swing * step_len / 3.0
            notes.append(_note(pitch, start, step_len * 0.9, _VELOCITY[ch]))

    if fill and bars >= 1:
        fill_start = (bars * beats_per_bar - 1) * 1.0
        notes = [n for n in notes if n["start_time"] < fill_start or n["pitch"] in (pitch_map["hat"], pitch_map["kick"])]
        for i, pitch in enumerate([pitch_map["snare"], pitch_map["snare"], pitch_map["tom_mid"], pitch_map["tom_low"]]):
            notes.append(_note(pitch, fill_start + i * step_len, step_len * 0.9, 90 + i * 8))

    rng = random.Random(seed)
    return sorted(_humanize(notes, humanize, rng), key=lambda n: (n["start_time"], n["pitch"]))


# ── harmony timeline ─────────────────────────────────────────────────────

def chord_timeline(
    progression: Sequence[str] | str,
    key: str,
    scale: str,
    bars: int,
    beats_per_bar: int = 4,
    bars_per_chord: float = 1.0,
    octave: int = 4,
) -> List[Dict[str, Any]]:
    """Expand a progression over `bars` bars -> [{start, length, numeral, pitches, root}]."""
    numerals = parse_progression(progression)
    if not numerals:
        raise ValueError("Progression is empty")
    chord_len = float(bars_per_chord) * beats_per_bar
    total = bars * beats_per_bar
    timeline: List[Dict[str, Any]] = []
    t, i = 0.0, 0
    while t < total - 1e-6:
        chord = chord_from_numeral(numerals[i % len(numerals)], key, scale, octave=octave)
        length = min(chord_len, total - t)
        entry: Dict[str, Any] = {"start": t, "length": length}
        entry.update(chord)
        timeline.append(entry)
        t += chord_len
        i += 1
    return timeline


# ── bass ─────────────────────────────────────────────────────────────────

def bass_roots(timeline: List[Dict[str, Any]], octave: int = 1) -> List[int]:
    """Roots the way a bass player moves between them: each one in the octave nearest the last, kept
    between E1 and A2 for octave 1 and pulled gently toward the middle, so a I-ii change is a step and a
    line does not creep up or down the neck."""
    lo = 12 * (octave + 1) + 4
    hi = lo + 17
    middle = lo + 8
    roots: List[int] = []
    prev = middle
    for chord in timeline:
        pc = chord["root"] % 12
        cands = [p for p in range(lo, hi + 1) if p % 12 == pc]
        pick = min(cands, key=lambda p: (abs(p - prev) + 0.3 * abs(p - middle), p))
        roots.append(pick)
        prev = pick
    return roots


def render_bass(
    style: str,
    timeline: List[Dict[str, Any]],
    key: str,
    scale: str,
    octave: int = 1,
    beats_per_bar: int = 4,
    humanize: float = 0.0,
    seed: int = 0,
) -> List[Note]:
    if style not in BASS_STYLES:
        raise ValueError("Unknown bass style '%s'" % style)
    rng = random.Random(seed)
    notes: List[Note] = []
    scale_notes = scale_pitches(key, scale, 12 * (octave + 1) - 5, 12 * (octave + 3) + 4)
    roots = bass_roots(timeline, octave)

    for idx, chord in enumerate(timeline):
        root = roots[idx]
        fifth = root + 7
        third = root + (chord["pitches"][1] - chord["pitches"][0])
        start, length = chord["start"], chord["length"]
        beats = int(round(length))

        def add(offset: float, dur: float, pitch: int, vel: float = 100) -> None:
            if offset < length - 1e-6:
                notes.append(_note(pitch, start + offset, min(dur, length - offset), vel))

        if style == "root_whole":
            add(0, length * 0.98, root)
        elif style == "root_quarters":
            for b in range(beats):
                add(b, 0.9, root, 105 if b % beats_per_bar == 0 else 92)
        elif style == "root_eighths":
            for e in range(beats * 2):
                add(e * 0.5, 0.45, root, 104 if e % 2 == 0 else 88)
        elif style == "root_fifth":
            for bar_off in range(0, beats, beats_per_bar):
                add(bar_off, 1.8, root, 105)
                add(bar_off + 2, 1.8, fifth, 95)
        elif style == "octave":
            for e in range(beats * 2):
                add(e * 0.5, 0.4, root if e % 2 == 0 else root + 12, 100 if e % 2 == 0 else 90)
        elif style == "offbeat":
            for b in range(beats):
                add(b + 0.5, 0.4, root, 100)
        elif style == "reggae":
            for bar_off in range(0, beats, beats_per_bar):
                add(bar_off, 0.9, root, 108)
                add(bar_off + 1.5, 0.45, third, 90)
                add(bar_off + 2.0, 0.45, fifth, 96)
                add(bar_off + 2.5, 0.9, root + 12 if rng.random() < 0.4 else fifth, 92)
                add(bar_off + 3.5, 0.45, third, 84)
        elif style == "reggae_lead":
            # Scale steps above the root (0 = root, 2 = third, 4 = fifth, 7 = octave): a question bar that climbs
            # through the chord and an answer bar that leaps to the octave and falls home. Long, singing notes.
            ladder = [p for p in scale_notes if p >= root - 12]
            base = ladder.index(root) if root in ladder else 0
            def step(k: int) -> int:
                return ladder[max(0, min(len(ladder) - 1, base + k))]
            figures = [
                ([(0.0, 0.9, 0, 112), (1.0, 0.45, 2, 94), (1.5, 0.45, 4, 98), (2.0, 0.9, 4, 106),
                  (3.0, 0.45, 5, 92), (3.5, 0.45, 4, 96)],
                 [(0.5, 0.45, 0, 96), (1.0, 0.9, 7, 108), (2.0, 0.45, 4, 98), (2.5, 0.45, 2, 94),
                  (3.0, 0.9, 0, 104)]),
                # a second line: starts off the beat, walks up to the octave, answers with a descending run
                ([(0.5, 0.45, 0, 100), (1.0, 0.9, 2, 108), (2.0, 0.45, 4, 102), (2.5, 0.45, 5, 94),
                  (3.0, 0.9, 7, 106)],
                 [(0.0, 0.9, 7, 110), (1.0, 0.45, 5, 94), (1.5, 0.45, 4, 98), (2.0, 0.9, 2, 104),
                  (3.0, 0.45, 1, 92), (3.5, 0.45, 0, 96)]),
            ]
            question, answer = figures[seed % len(figures)]
            for bar_off in range(0, beats, beats_per_bar):
                bar_index = int(round((start + bar_off) / beats_per_bar))
                for off, dur, k, vel in (question if bar_index % 2 == 0 else answer):
                    add(bar_off + off, dur, step(k), vel)
        elif style == "steppers_bass":
            for b in range(beats):
                add(b, 0.7, root, 104)
            add(length - 0.5, 0.45, fifth, 88)
        elif style == "sub_808":
            for bar_off in range(0, beats, beats_per_bar):
                add(bar_off, 1.6, root, 115)
                low_fifth = fifth - 12 if fifth - 12 >= 24 else fifth
                add(bar_off + 2.5, 1.2, root if rng.random() < 0.7 else low_fifth, 105)
        elif style == "dembow_bass":
            for b in range(beats):
                add(b, 0.4, root, 110)
                add(b + 0.75, 0.2, root, 80)
        elif style == "funk":
            for bar_off in range(0, beats, beats_per_bar):
                add(bar_off, 0.35, root, 112)                       # on the one
                add(bar_off + 0.75, 0.15, root, 58)                 # ghost
                add(bar_off + 1.0, 0.2, root + 12, 96)              # octave pop
                add(bar_off + 1.75, 0.2, fifth, 84)
                add(bar_off + 2.5, 0.35, root, 100)
                add(bar_off + 3.0, 0.15, root, 56)
                add(bar_off + 3.25, 0.2, third + 12 if rng.random() < 0.5 else root + 10, 88)
                add(bar_off + 3.5, 0.2, fifth, 90)
        elif style == "tumbao":
            nxt_root = roots[(idx + 1) % len(roots)]
            for bar_off in range(0, beats, beats_per_bar):
                last_bar = bar_off + beats_per_bar >= beats
                add(bar_off + 1.5, 1.4, fifth, 100)
                add(bar_off + 3.0, 0.95, nxt_root if last_bar else root, 108)
        elif style == "cumbia":
            for bar_off in range(0, beats, beats_per_bar):
                add(bar_off, 1.4, root, 108)
                add(bar_off + 2.0, 1.2, fifth if fifth <= 45 else fifth - 12, 98)
                add(bar_off + 3.5, 0.45, root, 84)
        elif style == "anticipated":
            nxt_root = roots[(idx + 1) % len(roots)]
            for bar_off in range(0, beats, beats_per_bar):
                last_bar = bar_off + beats_per_bar >= beats
                add(bar_off, 1.2, root, 106)
                add(bar_off + 1.5, 0.45, root, 86)
                add(bar_off + 2.0, 1.2, fifth, 98)
                add(bar_off + 3.5, 0.45, nxt_root if last_bar else root, 92)
        elif style == "walking":
            # A walking line: chord tones on the strong beats (root on 1, third or fifth on 3), scale
            # steps between them, and the last beat a step or half step into the next root.
            target = roots[(idx + 1) % len(roots)]
            tones = [root, third, fifth, root + 12]
            path: List[int] = []
            for b in range(beats):
                in_bar = b % beats_per_bar
                if b == beats - 1 and beats > 1:
                    below = [p for p in scale_notes if 0 < target - p <= 2]
                    above = [p for p in scale_notes if 0 < p - target <= 2]
                    near = below or above
                    pitch = (max(near) if below else min(near)) if near else target - 1
                elif in_bar == 0:
                    pitch = root if b == 0 else min(tones, key=lambda t: abs(t - path[-1]))
                elif in_bar % 2 == 0:
                    pitch = min((t for t in tones if t != path[-1]), key=lambda t: (abs(t - (path[-1] + target) / 2), t))
                else:
                    goal = target if b + 1 >= beats - 1 else min(tones, key=lambda t: abs(t - path[-1] - 3))
                    steps = [p for p in scale_notes if 0 < abs(p - path[-1]) <= 2 and (p - path[-1]) * (goal - path[-1]) >= 0]
                    pitch = min(steps, key=lambda p: abs(p - goal)) if steps else path[-1] + (1 if goal >= path[-1] else -1)
                path.append(pitch)
            for b, pitch in enumerate(path):
                add(b, 0.9, pitch, 100 if b % beats_per_bar == 0 else 90)

    if style not in ("walking", "root_whole", "tumbao", "anticipated"):   # these already lead into the next chord
        notes = phrase_endings(notes, "bass", style, timeline, beats_per_bar=beats_per_bar, scale_notes=scale_notes)
    return sorted(_humanize(notes, humanize, rng), key=lambda n: n["start_time"])


# ── chords ───────────────────────────────────────────────────────────────

def voiced_timeline(timeline: List[Dict[str, Any]], center: int = 62, style: str = "close",
                    bass_present: bool = False) -> List[List[int]]:
    """Voicings for the whole timeline at once: smooth leading, no clusters, rootless over a bass."""
    spread = style == "spread"
    low = center - (12 if spread else 10)
    high = center + (16 if spread else 14)
    return voicing.lead([c["pitches"] for c in timeline], low=low, high=high, style=style,
                        bass_present=bass_present, center=center + (0 if spread else 2), loop=True)


def render_chords(
    style: str,
    timeline: List[Dict[str, Any]],
    center: int = 62,
    beats_per_bar: int = 4,
    humanize: float = 0.0,
    seed: int = 0,
    bass_present: bool = False,
) -> List[Note]:
    if style not in CHORD_STYLES:
        raise ValueError("Unknown chord style '%s'" % style)
    rng = random.Random(seed)
    voicings = voiced_timeline(timeline, center, CHORD_VOICING.get(style, "close"),
                               bass_present=bass_present and style not in ("broken", "arp_up", "arp_updown"))
    notes: List[Note] = []

    for chord, voiced in zip(timeline, voicings):
        start, length = chord["start"], chord["length"]
        beats = int(round(length))

        def hit(offset: float, dur: float, vel: float, pitches: Optional[List[int]] = None) -> None:
            if offset < length - 1e-6:
                for p in pitches or voiced:
                    notes.append(_note(p, start + offset, min(dur, length - offset), vel))

        if style == "sustained":
            hit(0, length * 0.98, 80)
        elif style == "skank":
            for bar_off in range(0, beats, beats_per_bar):
                hit(bar_off + 1, 0.3, 96)
                hit(bar_off + 3, 0.3, 96)
        elif style == "double_skank":
            for b in range(beats):
                hit(b + 0.5, 0.2, 90)
        elif style == "bubble":
            for b in range(beats):
                hit(b + 0.5, 0.16, 86)
                hit(b + 0.75, 0.13, 62)
        elif style == "pop_pulse":
            for e in range(beats * 2):
                hit(e * 0.5, 0.45, 86 if e % 2 == 0 else 72)
        elif style == "stabs":
            for b in range(beats):
                hit(b + 0.5, 0.25, 100)
        elif style == "broken":
            root = chord["pitches"][0]
            while root >= min(voiced):
                root -= 12
            while root < min(voiced) - 12:
                root += 12
            low = [root]
            upper = [p for p in voiced if p % 12 != root % 12] or voiced
            for bar_off in range(0, beats, beats_per_bar):
                hit(bar_off, 1.9, 88, low)
                hit(bar_off + 0.5, 0.45, 72, upper)
                hit(bar_off + 1.5, 0.45, 70, upper)
                hit(bar_off + 2, 1.9, 82, low)
                hit(bar_off + 2.5, 0.45, 72, upper)
                hit(bar_off + 3.5, 0.45, 68, upper)
        elif style == "arp_up":
            seq = voiced + [voiced[0] + 12]
            for s in range(int(length * 4)):
                hit(s * 0.25, 0.22, 84 if s % 4 == 0 else 70, [seq[s % len(seq)]])
        elif style == "arp_updown":
            seq = voiced + [voiced[0] + 12]
            seq = seq + seq[-2:0:-1]
            for e in range(int(length * 2)):
                hit(e * 0.5, 0.45, 80, [seq[e % len(seq)]])
        elif style == "montuno":
            # one bar of guajeo per bar: top voice in octaves on a syncopated eighth figure (1, 2, 2&, 3&, 4)
            tones = sorted(voiced)
            figure = [(0.0, 0), (1.0, 1), (1.5, 2), (2.5, 1), (3.0, 0)]
            for bar_off in range(0, beats, beats_per_bar):
                for k, (off, which) in enumerate(figure):
                    top = tones[(which + bar_off // beats_per_bar) % len(tones)]
                    hit(bar_off + off, 0.42, 92 if off in (0.0, 1.5, 3.0) else 80, [top, top + 12])
                    if k in (0, 2):
                        hit(bar_off + off, 0.42, 74, [p for p in tones if p != top][:2])
        elif style == "requinto":
            root = chord["pitches"][0]
            while root >= min(voiced):
                root -= 12
            up = sorted(voiced) + [sorted(voiced)[0] + 12]
            line = up + up[-2:0:-1]
            for bar_off in range(0, beats, beats_per_bar):
                hit(bar_off, 1.9, 86, [root])
                for e in range(1, beats_per_bar * 2):
                    hit(bar_off + e * 0.5, 0.45, 74 if e % 2 else 80, [line[(e - 1) % len(line)]])
        elif style == "dembow_chords":
            for bar_off in range(0, beats, beats_per_bar):
                for off in (0.0, 0.75, 1.5, 2.0, 2.75, 3.5):
                    hit(bar_off + off, 0.25, 92 if off in (0.0, 2.0) else 78)

    notes = phrase_endings(notes, "chords", style, timeline, voicings, beats_per_bar)
    return sorted(_humanize(notes, humanize, rng), key=lambda n: (n["start_time"], n["pitch"]))


def _phrase_end_bars(total: float, bar: float) -> List[float]:
    """Start beats of the bars that close a 4-bar phrase (clips of 4 bars or more)."""
    bars = int(round(total / bar))
    if bars < PHRASE_BARS:
        return []
    return [b * bar for b in range(PHRASE_BARS - 1, bars, PHRASE_BARS)]


def _chord_index(timeline: List[Dict[str, Any]], t: float) -> int:
    for i, c in enumerate(timeline):
        if c["start"] <= t < c["start"] + c["length"]:
            return i
    return len(timeline) - 1


def phrase_endings(notes: List[Note], role: str, style: str, timeline: List[Dict[str, Any]],
                   voicings: Optional[List[List[int]]] = None, beats_per_bar: int = 4,
                   scale_notes: Optional[List[int]] = None) -> List[Note]:
    """Close every 4-bar phrase the way players do, so an 8-bar clip is not one bar copied eight times.

    bass: the last beat walks into the next phrase's first root (a scale step, or a half step from below);
    chords: skank doubles its last stab ("chk-a"), the bubble and double skank breathe (last off-beat out),
    pulses and stabs anticipate the next chord by an eighth (the push). Sustained chords, arpeggios and
    the broken pattern already move, so they are left alone."""
    if not timeline:
        return notes
    total = float(timeline[-1]["start"] + timeline[-1]["length"])
    bar = float(beats_per_bar)
    out: List[Note] = list(notes)
    for end_bar in _phrase_end_bars(total, bar):
        last_beat = end_bar + bar - 1.0
        nxt_t = (end_bar + bar) % total
        nxt = timeline[_chord_index(timeline, nxt_t)]
        if role == "bass":
            target_pc = nxt["root"] % 12
            mine = [n for n in out if end_bar <= n["start_time"] < end_bar + bar]
            if not mine:
                continue
            ref = int(min(mine, key=lambda n: n["start_time"])["pitch"])
            target = ref - (ref - target_pc) % 12
            if ref - target > 6:
                target += 12
            out = [n for n in out if not (last_beat + 0.25 <= n["start_time"] < end_bar + bar)]
            if scale_notes:
                below = [p for p in scale_notes if p < target]
                approach = max(below) if below and target - max(below) <= 2 else target - 1
            else:
                approach = target - 1
            for n in out:                       # nothing rings over the pickup
                if n["start_time"] < last_beat + 0.5 <= n["start_time"] + n["duration"]:
                    n["duration"] = round(max(0.05, last_beat + 0.45 - n["start_time"]), 4)
            out.append(_note(approach, last_beat + 0.5, 0.45, 92))
        elif role == "chords":
            if style == "skank":
                ref = [n for n in out if abs(n["start_time"] - last_beat) < 1e-6]
                for n in ref:
                    out.append(_note(n["pitch"], last_beat + 0.5, 0.18, max(1, n["velocity"] - 26)))
            elif style in ("double_skank", "bubble"):
                out = [n for n in out if not (last_beat + 0.5 - 1e-6 <= n["start_time"] < end_bar + bar)]
            elif style in ("pop_pulse", "stabs") and voicings is not None:
                push = last_beat + 0.5
                pitches = voicings[_chord_index(timeline, nxt_t)]
                vel = 0
                kept: List[Note] = []
                for n in out:
                    if abs(n["start_time"] - push) < 1e-6:
                        vel = max(vel, int(n["velocity"]))
                        continue
                    kept.append(n)
                if vel:
                    out = kept + [_note(p, push, 0.45, vel + 6) for p in pitches]
    return out


# ── lead ─────────────────────────────────────────────────────────────────

def render_lead(
    style: str,
    timeline: List[Dict[str, Any]],
    key: str,
    scale: str,
    center: int = 72,
    beats_per_bar: int = 4,
    humanize: float = 0.0,
    seed: int = 0,
) -> List[Note]:
    if style not in LEAD_STYLES:
        raise ValueError("Unknown lead style '%s'" % style)
    rng = random.Random(seed)
    in_scale = scale_pitches(key, scale, center - 12, center + 12)
    notes: List[Note] = []
    if not timeline:
        return notes
    total = timeline[-1]["start"] + timeline[-1]["length"]

    def chord_at(t: float) -> Dict[str, Any]:
        for c in timeline:
            if c["start"] <= t < c["start"] + c["length"]:
                return c
        return timeline[-1]

    def nearest_chord_tone(t: float, around: float) -> int:
        chord_pitches: List[int] = chord_at(t)["pitches"]
        pcs = {p % 12 for p in chord_pitches}
        cands = [p for p in in_scale if p % 12 in pcs] or in_scale
        return min(cands, key=lambda p: (abs(p - around), p))

    if style == "hook":
        rhythm = [(0.0, 0.5), (0.5, 0.5), (1.0, 1.0), (2.5, 0.5), (3.0, 1.0),
                  (4.0, 0.75), (4.75, 0.25), (5.0, 1.0), (6.0, 1.5)]
        contour = [0, 2, 4, 2, 0, 5, 4, 2, rng.choice([0, -1, 4])]
        phrase_len = 8.0
        t0 = 0.0
        anchor_ref = float(center)
        while t0 < total - 1e-6:
            last_phrase = t0 + phrase_len >= total - 1e-6
            # The contour is sung from one anchor per phrase (so the shape survives chord changes);
            # notes on beats 1 and 3 snap to the nearest tone of the chord under them.
            anchor = nearest_chord_tone(t0, anchor_ref)
            idx = in_scale.index(anchor) if anchor in in_scale else len(in_scale) // 2
            for (off, dur), step in zip(rhythm, contour):
                t = t0 + off
                if t >= total:
                    break
                if last_phrase and off >= 6.0:
                    step = 0
                pitch = in_scale[max(0, min(len(in_scale) - 1, idx + step))]
                if off % 2 == 0:
                    pitch = nearest_chord_tone(t, pitch)
                notes.append(_note(pitch, t, min(dur * 0.95, total - t), 96 if off % 1 == 0 else 84))
            anchor_ref = (anchor + center) / 2.0
            t0 += phrase_len
    elif style == "sparse":
        for c in timeline:
            notes.append(_note(nearest_chord_tone(c["start"], center), c["start"], c["length"] * 0.9, 80))
    elif style == "counter":
        t = 0.5
        prev = center
        while t < total - 1e-6:
            pitch = nearest_chord_tone(t, prev + rng.choice([-3, -2, 2, 3]))
            notes.append(_note(pitch, t, 0.45, 82))
            prev = pitch
            t += rng.choice([1.0, 1.5, 2.0])

    return sorted(_humanize(notes, humanize, rng), key=lambda n: n["start_time"])


def catalog() -> Dict[str, Any]:
    """Everything a template author can reference, for list_patterns."""
    return {
        "drum_patterns": {k: {"genre": v.get("genre"), "description": v["description"]} for k, v in DRUM_PATTERNS.items()},
        "drum_voices": DRUM_NOTES,
        "bass_styles": BASS_STYLES,
        "chord_styles": CHORD_STYLES,
        "lead_styles": LEAD_STYLES,
    }
