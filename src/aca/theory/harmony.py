"""Intervals, chord construction, inversions, diatonic harmony, function and tension, and
progression generation by functional grammar (not random chord picking)."""

from __future__ import annotations

import random
from typing import Dict, List, Sequence, Tuple

from aca.theory.core import NOTE_NAMES, chord_from_numeral, normalize_scale, note_to_pc, scale_intervals

INTERVAL_NAMES = {0: "unison", 1: "minor 2nd", 2: "major 2nd", 3: "minor 3rd", 4: "major 3rd", 5: "perfect 4th",
                  6: "tritone", 7: "perfect 5th", 8: "minor 6th", 9: "major 6th", 10: "minor 7th", 11: "major 7th",
                  12: "octave"}

# Chord qualities as intervals from the root (semitones).
QUALITIES: Dict[str, List[int]] = {
    "maj": [0, 4, 7], "min": [0, 3, 7], "dim": [0, 3, 6], "aug": [0, 4, 8], "sus2": [0, 2, 7], "sus4": [0, 5, 7],
    "6": [0, 4, 7, 9], "m6": [0, 3, 7, 9], "7": [0, 4, 7, 10], "maj7": [0, 4, 7, 11], "m7": [0, 3, 7, 10],
    "m7b5": [0, 3, 6, 10], "dim7": [0, 3, 6, 9], "mmaj7": [0, 3, 7, 11], "add9": [0, 4, 7, 14], "madd9": [0, 3, 7, 14],
    "9": [0, 4, 7, 10, 14], "maj9": [0, 4, 7, 11, 14], "m9": [0, 3, 7, 10, 14], "11": [0, 4, 7, 10, 14, 17],
    "m11": [0, 3, 7, 10, 14, 17], "13": [0, 4, 7, 10, 14, 21], "7sus4": [0, 5, 7, 10],
}
_SYMBOL_SUFFIX = {"maj": "", "min": "m", "dim": "dim", "aug": "aug"}


def interval(a: int, b: int) -> Tuple[int, str]:
    semis = abs(b - a)
    return semis, INTERVAL_NAMES.get(semis % 12 if semis > 12 else semis, "%d semitones" % semis)


def transpose(pitches: Sequence[int], semitones: int) -> List[int]:
    return [max(0, min(127, p + semitones)) for p in pitches]


def build_chord(root: str, quality: str, octave: int = 4) -> List[int]:
    if quality not in QUALITIES:
        raise ValueError("Unknown chord quality '%s' (known: %s)" % (quality, ", ".join(QUALITIES)))
    base = 12 * (octave + 1) + note_to_pc(root)
    return [base + i for i in QUALITIES[quality]]


def invert(pitches: Sequence[int], inversion: int) -> List[int]:
    notes = sorted(pitches)
    for _ in range(inversion % max(1, len(notes))):
        notes = notes[1:] + [notes[0] + 12]
    return notes


def diatonic_chords(root: str, scale: str, sevenths: bool = False) -> List[Dict[str, object]]:
    """Chords built on each degree by stacking scale thirds."""
    intervals = scale_intervals(scale)
    if len(intervals) != 7:
        raise ValueError("Diatonic harmony needs a seven-note scale")
    out: List[Dict[str, object]] = []
    for degree in range(7):
        stack = [intervals[(degree + k) % 7] + 12 * ((degree + k) // 7) for k in range(0, 7 if sevenths else 5, 2)]
        rel = [s - stack[0] for s in stack]
        quality = next((q for q, iv in QUALITIES.items() if iv == rel), "?")
        out.append({"degree": degree + 1, "quality": quality,
                    "symbol": NOTE_NAMES[(note_to_pc(root) + intervals[degree]) % 12] + _SYMBOL_SUFFIX.get(quality, quality),
                    "intervals": rel})
    return out


# ── function and tension ─────────────────────────────────────────────────

FUNCTION = {  # roman numeral (without extensions) -> T (tonic), S (predominant), D (dominant)
    "I": "T", "i": "T", "vi": "T", "VI": "S", "iii": "T", "III": "T", "IV": "S", "iv": "S", "ii": "S", "ii°": "S",
    "bII": "S", "II": "S", "vii": "D", "V": "D", "v": "D", "vii°": "D", "VII": "D", "bVII": "S", "bVI": "S", "bIII": "T",
}
_BASE_TENSION = {"T": 0.1, "S": 0.45, "D": 0.8}


def _core(numeral: str) -> str:
    for ext in ("maj7", "m7", "7", "9", "6", "add9", "sus2", "sus4"):
        if numeral.endswith(ext):
            return numeral[: -len(ext)]
    return numeral


def function_of(numeral: str) -> str:
    return FUNCTION.get(_core(numeral), "S")


def tension(numeral: str) -> float:
    """0 (rest) .. 1 (strong pull). Dominant function, sevenths and borrowed chords add tension."""
    value = _BASE_TENSION[function_of(numeral)]
    if numeral.endswith("7") and not numeral.endswith("maj7"):
        value += 0.1
    if numeral.startswith("b"):
        value += 0.1
    return round(min(1.0, value), 2)


# ── progression grammar ──────────────────────────────────────────────────

# style -> (vocabulary by function, transition weights between functions, allowed endings)
# Vocabulary lists repeat chords to weight them (IV and V more common than iii and vii°).
# Progressions loop, so they end on S or D and the loop's return to the tonic is the resolution.
GRAMMARS: Dict[str, Dict[str, object]] = {
    "functional_major": {"T": ["I", "vi", "vi", "iii"], "S": ["IV", "IV", "ii"], "D": ["V", "V", "V", "vii°"],
                         "moves": {"T": {"S": 5, "D": 2, "T": 1}, "S": {"D": 5, "T": 2, "S": 1}, "D": {"T": 6, "S": 1}},
                         "end": ["D", "S"], "start": "T"},
    "functional_minor": {"T": ["i", "VI", "III"], "S": ["iv", "iv", "ii°", "VI"], "D": ["V", "v", "VII"],
                         "moves": {"T": {"S": 5, "D": 2, "T": 1}, "S": {"D": 5, "T": 2}, "D": {"T": 6, "S": 1}},
                         "end": ["D", "S"], "start": "T"},
    "modal_minor": {"T": ["i"], "S": ["iv", "VI", "VI", "bVII"], "D": ["VII", "VII", "v"],
                    "moves": {"T": {"S": 4, "D": 3}, "S": {"T": 3, "D": 3, "S": 2}, "D": {"T": 4, "S": 3}},
                    "end": ["D", "S"], "start": "T"},
    "modal_major": {"T": ["I"], "S": ["IV", "IV", "bVII", "ii"], "D": ["V"],
                    "moves": {"T": {"S": 5, "D": 2}, "S": {"T": 4, "S": 2, "D": 2}, "D": {"T": 5}},
                    "end": ["D", "S"], "start": "T"},
    "lydian": {"T": ["I", "iii"], "S": ["II", "II", "vi"], "D": ["V", "vii"],    # the raised 4th lives in II
               "moves": {"T": {"S": 6, "D": 1}, "S": {"T": 4, "D": 2, "S": 1}, "D": {"T": 5, "S": 1}},
               "end": ["D", "S"], "start": "T"},
    "jazz": {"T": ["Imaj7", "vi7", "iii7"], "S": ["ii7", "ii7", "IVmaj7"], "D": ["V7"],
             "moves": {"T": {"S": 5, "T": 1}, "S": {"D": 6, "S": 1}, "D": {"T": 6}}, "end": ["D", "T"], "start": "S"},
    "jazz_minor": {"T": ["i7", "VImaj7"], "S": ["iv7", "ii°"], "D": ["V7"],
                   "moves": {"T": {"S": 5, "T": 1}, "S": {"D": 6}, "D": {"T": 6}}, "end": ["D", "T"], "start": "S"},
    # Latin and Caribbean popular forms: tonic, subdominant, dominant seventh; no stray vii° or iii.
    "three_chord": {"T": ["I", "I", "vi"], "S": ["IV", "IV", "ii"], "D": ["V", "V7"],
                    "moves": {"T": {"S": 5, "D": 3}, "S": {"D": 5, "T": 2}, "D": {"T": 6, "S": 1}},
                    "end": ["D"], "start": "T"},
    "latin_minor": {"T": ["i", "i", "VI"], "S": ["iv", "iv", "VI"], "D": ["V7", "V7", "VII"],
                    "moves": {"T": {"S": 5, "D": 3}, "S": {"D": 5, "T": 2}, "D": {"T": 6, "S": 1}},
                    "end": ["D"], "start": "T"},
    "cinematic": {"T": ["i", "III"], "S": ["VI", "VI", "iv", "bII"], "D": ["VII", "V"],
                  "moves": {"T": {"S": 5, "D": 2}, "S": {"S": 2, "D": 3, "T": 2}, "D": {"T": 5, "S": 1}},
                  "end": ["D", "S"], "start": "T"},
}
FIXED: Dict[str, List[str]] = {
    "blues": ["I7", "I7", "I7", "I7", "IV7", "IV7", "I7", "I7", "V7", "IV7", "I7", "V7"],
    "static": ["i"],
    "two_chord_minor": ["i", "iv"],
}


def score_progression(numerals: Sequence[str]) -> float:
    """Musical preference rules (higher is better). Used to choose among grammar walks."""
    funcs = [function_of(n) for n in numerals]
    score = 0.0
    score += 1.0 if "S" in funcs else -1.0
    score += 1.0 if "D" in funcs or funcs[-1] == "S" else -0.5
    score += 0.8 * sum(1 for a, b in zip(funcs, funcs[1:]) if (a, b) == ("S", "D"))     # predominant -> dominant
    score += 0.6 if funcs[-1] in ("D", "S") else 0.0                                       # loops back to the tonic
    score -= 0.7 * max(0, funcs.count("T") - (len(funcs) + 1) // 2)                        # too many tonic returns
    score -= 0.6 * sum(1 for n in numerals if _core(n) in ("vii°", "ii°") and n != numerals[-1])
    score += 0.3 * (len(set(numerals)) - 2)
    return round(score, 3)


def generate_progression(style: str, length: int = 4, seed: int = 0, candidates: int = 12) -> List[str]:
    """Walk a functional grammar `candidates` times and keep the best-scoring walk (deterministic per seed)."""
    if style in FIXED:
        return list(FIXED[style])
    if style not in GRAMMARS:
        raise ValueError("Unknown harmony style '%s' (known: %s)" % (style, ", ".join(sorted(list(GRAMMARS) + list(FIXED)))))
    g = GRAMMARS[style]
    rng = random.Random(seed)
    moves: Dict[str, Dict[str, int]] = g["moves"]  # type: ignore[assignment]
    endings: List[str] = g["end"]  # type: ignore[assignment]
    best: List[str] = []
    out: List[str] = []
    best_score = float("-inf")
    for _ in range(candidates):
        func = str(g["start"])
        first: List[str] = g[func]  # type: ignore[assignment]
        out: List[str] = [first[0] if func == "T" else rng.choice(first)]
        while len(out) < length:
            options = moves[func]
            func = rng.choices(list(options), weights=list(options.values()))[0]
            vocab: List[str] = g[func]  # type: ignore[assignment]
            pool = [c for c in vocab if c != out[-1]] or list(vocab)
            out.append(rng.choice(pool))
        if function_of(out[-1]) not in endings:
            continue
        score = score_progression(out)
        if score > best_score:
            best, best_score = out, score
    return best or out


def explain_progression(numerals: Sequence[str], root: str, scale: str) -> List[str]:
    names = {"T": "tonic (rest)", "S": "predominant (movement)", "D": "dominant (tension that wants to resolve)"}
    lines: List[str] = []
    for i, numeral in enumerate(numerals):
        pitches = chord_from_numeral(numeral, root, scale)["pitches"]
        lines.append("%s (%s): %s, tension %.1f" % (numeral, NOTE_NAMES[pitches[0] % 12], names[function_of(numeral)],
                                                    tension(numeral)))
        if i and function_of(numerals[i - 1]) == "D" and function_of(numeral) == "T":
            lines[-1] += " — resolves the previous dominant"
    return lines


def chord_tones_ok(pitches: Sequence[int], root: str, scale: str) -> bool:
    pcs = {(note_to_pc(root) + i) % 12 for i in scale_intervals(normalize_scale(scale))}
    return all(p % 12 in pcs for p in pitches)
