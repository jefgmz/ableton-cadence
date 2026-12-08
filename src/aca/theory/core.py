"""Small music-theory toolkit: notes, scales, roman-numeral progressions.

Pure Python, no Live dependency, so template rendering is unit-testable.
"""

from __future__ import annotations

import re
from typing import Dict, List, Sequence, TypedDict

NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
FLAT_NAMES = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"]
# Major keys written with flats (F, Bb, Eb, Ab, Db, Gb); minor keys take their relative major's spelling.
_FLAT_MAJOR_PCS = {5, 10, 3, 8, 1, 6}


def prefers_flats(root: str, scale: str) -> bool:
    """Whether a key is spelled with flats (Bb major, G minor) rather than sharps (D major, E minor)."""
    pc = note_to_pc(root)
    minorish = scale in ("minor", "dorian", "phrygian", "harmonic_minor", "melodic_minor", "minor_pentatonic", "blues")
    major_pc = (pc + 3) % 12 if minorish else pc
    return major_pc in _FLAT_MAJOR_PCS or (len(root) > 1 and root[1] == "b")


def spell(text: str, root: str, scale: str) -> str:
    """A note or chord name spelled for the key: A#maj7 in F major reads Bbmaj7."""
    if not prefers_flats(root, scale) or len(text) < 2 or text[1] != "#":
        return text
    return FLAT_NAMES[NOTE_NAMES.index(text[:2])] + text[2:]
_FLATS = {"Db": "C#", "Eb": "D#", "Gb": "F#", "Ab": "G#", "Bb": "A#", "Cb": "B", "Fb": "E"}

# Interval sets, semitones from the root.
SCALES: Dict[str, List[int]] = {
    "major": [0, 2, 4, 5, 7, 9, 11],
    "minor": [0, 2, 3, 5, 7, 8, 10],
    "dorian": [0, 2, 3, 5, 7, 9, 10],
    "phrygian": [0, 1, 3, 5, 7, 8, 10],
    "lydian": [0, 2, 4, 6, 7, 9, 11],
    "mixolydian": [0, 2, 4, 5, 7, 9, 10],
    "locrian": [0, 1, 3, 5, 6, 8, 10],
    "harmonic_minor": [0, 2, 3, 5, 7, 8, 11],
    "melodic_minor": [0, 2, 3, 5, 7, 9, 11],
    "major_pentatonic": [0, 2, 4, 7, 9],
    "minor_pentatonic": [0, 3, 5, 7, 10],
    "blues": [0, 3, 5, 6, 7, 10],
}
SCALE_ALIASES = {
    "ionian": "major", "aeolian": "minor", "natural_minor": "minor",
    "mayor": "major", "menor": "minor",
}
# Live 12's song.scale_name values for the scales above.
LIVE_SCALE_NAMES = {
    "major": "Major", "minor": "Minor", "dorian": "Dorian", "phrygian": "Phrygian",
    "lydian": "Lydian", "mixolydian": "Mixolydian", "locrian": "Locrian",
    "harmonic_minor": "Harmonic Minor", "melodic_minor": "Melodic Minor",
    "major_pentatonic": "Major Pentatonic", "minor_pentatonic": "Minor Pentatonic",
    "blues": "Minor Blues",
}

_ROMAN = {"i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5, "vi": 6, "vii": 7}
_NUMERAL_RE = re.compile(
    r"^(?P<acc>[b#]?)(?P<num>vii|iii|ii|iv|vi|v|i|VII|III|II|IV|VI|V|I)"
    r"(?P<qual>°|o|dim|\+|aug|sus2|sus4)?(?P<ext>maj7|m7|7|6|9|add9)?$"
)


def bar_length_beats(numerator: int, denominator: int) -> float:
    """Length of one bar in Live beats (quarter notes): 4/4 -> 4, 3/4 -> 3, 6/8 -> 3, 7/8 -> 3.5.

    Live measures song and clip time in quarter-note beats whatever the meter,
    so the denominator matters: a 6/8 bar is six eighths = three quarter notes.
    """
    if numerator <= 0 or denominator not in (1, 2, 4, 8, 16):
        raise ValueError("Invalid time signature %s/%s" % (numerator, denominator))
    return numerator * 4.0 / denominator


def note_to_pc(name: str) -> int:
    """'A' / 'Bb' / 'f#' -> pitch class 0-11."""
    text = str(name).strip()
    if not text:
        raise ValueError("Empty note name")
    text = text[0].upper() + text[1:]
    text = _FLATS.get(text, text)
    if text not in NOTE_NAMES:
        raise ValueError("Unknown note name '%s'" % name)
    return NOTE_NAMES.index(text)


def scale_intervals(scale: str) -> List[int]:
    key = str(scale or "major").strip().lower().replace(" ", "_")
    key = SCALE_ALIASES.get(key, key)
    if key not in SCALES:
        raise ValueError("Unknown scale '%s'. Known: %s" % (scale, ", ".join(sorted(SCALES))))
    return SCALES[key]


def normalize_scale(scale: str) -> str:
    key = str(scale or "major").strip().lower().replace(" ", "_")
    key = SCALE_ALIASES.get(key, key)
    scale_intervals(key)
    return key


def scale_pitches(root: str, scale: str, low: int, high: int) -> List[int]:
    """All MIDI pitches of the scale between low and high inclusive."""
    pc = note_to_pc(root)
    allowed = {(pc + i) % 12 for i in scale_intervals(scale)}
    return [p for p in range(low, high + 1) if p % 12 in allowed]


class ChordInfo(TypedDict):
    numeral: str
    root: int          # MIDI pitch of the chord root
    pitches: List[int]


def chord_from_numeral(numeral: str, root: str, scale: str, octave: int = 4) -> ChordInfo:
    """Resolve a roman numeral in a key to concrete MIDI pitches.

    Case sets the triad quality (upper = major, lower = minor); 'b'/'#'
    prefixes, '°'/'dim', '+'/'aug', sus2/sus4 and 7/maj7/m7/6/9/add9
    extensions are understood. octave 4 puts the root near middle C (C4 = 60).
    """
    text = str(numeral).strip()
    m = _NUMERAL_RE.match(text)
    if not m:
        raise ValueError("Cannot parse chord numeral '%s'" % numeral)
    acc, num, qual, ext = m.group("acc"), m.group("num"), m.group("qual"), m.group("ext")
    degree = _ROMAN[num.lower()]
    intervals = scale_intervals(scale)
    if len(intervals) != 7:
        intervals = SCALES["major"] if num.isupper() else SCALES["minor"]
    # Degree relative to the major scale when an accidental is given (bVII),
    # otherwise relative to the key's own scale (diatonic).
    base = SCALES["major"][degree - 1] if acc else intervals[degree - 1]
    if acc == "b":
        base -= 1
    elif acc == "#":
        base += 1
    root_pitch = 12 * (octave + 1) + note_to_pc(root) + base

    if qual in ("°", "o", "dim"):
        triad = [0, 3, 6]
    elif qual in ("+", "aug"):
        triad = [0, 4, 8]
    elif qual == "sus2":
        triad = [0, 2, 7]
    elif qual == "sus4":
        triad = [0, 5, 7]
    elif num.isupper():
        triad = [0, 4, 7]
    else:
        triad = [0, 3, 7]

    extra: List[int] = []
    if ext == "7":
        # dim7 on a diminished triad, otherwise a minor seventh (V7, ii7).
        extra = [9] if qual in ("°", "o", "dim") else [10]
    elif ext == "maj7":
        extra = [11]
    elif ext == "m7":
        extra = [10]
    elif ext == "6":
        extra = [9]
    elif ext == "9":
        extra = [10, 14]
    elif ext == "add9":
        extra = [14]
    pitches = [root_pitch + i for i in triad + extra]
    return {"numeral": text, "root": root_pitch, "pitches": pitches}


def parse_progression(progression: Sequence[str] | str) -> List[str]:
    if isinstance(progression, str):
        parts = re.split(r"[\s,\-|]+", progression.strip())
        return [p for p in parts if p]
    return [str(p) for p in progression]


def voice_lead(chords: List[List[int]], center: int = 62) -> List[List[int]]:
    """Choose inversions that keep each chord near `center` and near the last one."""
    voiced: List[List[int]] = []
    previous_mean = float(center)
    for pitches in chords:
        if not pitches:
            voiced.append([])  # an empty chord stays empty instead of crashing
            continue
        best: List[int] = list(pitches)
        best_cost: float | None = None
        for inversion in range(len(pitches)):
            notes = sorted(pitches)
            for _ in range(inversion):
                notes = notes[1:] + [notes[0] + 12]
            for shift in (-24, -12, 0, 12):
                cand = [n + shift for n in notes]
                mean = sum(cand) / len(cand)
                cost = abs(mean - previous_mean) + 0.5 * abs(mean - center)
                if best_cost is None or cost < best_cost:
                    best, best_cost = cand, cost
        voiced.append(best)
        previous_mean = sum(best) / len(best)
    return voiced
