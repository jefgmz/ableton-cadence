"""Chord voicing: playable voicings and smooth voice leading across a progression.

A chord arrives as pitches in tone order (root, third, fifth, then 7th/6th/9th), as
chord_from_numeral and the creative engine produce them. This module decides where each tone
sits:

- low-interval limits: close intervals muddy the low register, so a minor second needs its lower
  note at E3 (MIDI 52) or above, a minor third at C3 (48), a fifth at Bb1 (34);
- no minor-second clusters between neighbouring voices (A-C#-D-F# for Dmaj7 is the classic
  mistake of placing every tone near a centre on its own);
- rootless voicings when a bass plays the root (the keyboard player's habit: Dmaj7 over a D bass
  is F#-A-C#), and the fifth is the first tone to go when a chord has more notes than voices;
- the third and the seventh are never dropped: they say what the chord is;
- voice leading minimises total motion over the whole progression (dynamic programming, with
  the loop back to the first chord included, because clips repeat), keeps the top voice smooth
  and stays near the requested register.

Pure and deterministic: the same chords give the same voicings.
"""

from __future__ import annotations

from typing import Dict, List, Optional, Sequence, Tuple

Voicing = Tuple[int, ...]

# Lowest allowed *lower* note for an interval between neighbouring voices (semitones -> MIDI pitch).
LOW_INTERVAL_LIMIT: Dict[int, int] = {1: 52, 2: 51, 3: 48, 4: 46, 5: 46, 6: 47, 7: 34, 8: 43, 9: 41, 10: 41, 11: 41}
STYLES = ("close", "spread", "rootless")


def _li_ok(voicing: Sequence[int]) -> bool:
    for a, b in zip(voicing, voicing[1:]):
        interval = b - a
        if interval <= 0:
            return False
        if interval < 12 and a < LOW_INTERVAL_LIMIT.get(interval, 0):
            return False
    return True


def _tone_sets(pitches: Sequence[int], bass_present: bool, max_voices: int) -> List[List[int]]:
    """Pitch-class sets to voice, most complete first. Index 0 is the root, 1 the third, 2 the fifth."""
    pcs = [p % 12 for p in pitches]
    if len(pcs) <= 2:
        return [list(dict.fromkeys(pcs))]
    root, third, fifth, rest = pcs[0], pcs[1], pcs[2], pcs[3:]
    sets: List[List[int]] = []
    full = [root, third, fifth, *rest]
    if len(full) <= max_voices:
        sets.append(full)
    no_fifth = [root, third, *rest]
    if rest and len(no_fifth) <= max_voices:
        sets.append(no_fifth)
    if bass_present and rest:
        rootless = [third, fifth, *rest]
        if len(rootless) <= max_voices:
            sets.append(rootless)
        if len(rest) >= 2:
            sets.append([third, *rest])           # 3-7-9: the rootless shell with colour
    if not sets:                                  # more tones than voices: keep 3rd and 7th, then colour
        keep = [third, *rest][:max_voices]
        sets.append(keep if bass_present else [root, *keep][:max_voices])
    return [list(dict.fromkeys(s)) for s in sets]


def _close_positions(pcs: Sequence[int], low: int, high: int) -> List[Voicing]:
    out: List[Voicing] = []
    n = len(pcs)
    for start in range(n):                         # each tone takes a turn at the bottom (inversions)
        order = [pcs[(start + i) % n] for i in range(n)]
        for base in range(low - 12, high + 1):
            if base % 12 != order[0] or base < low:
                continue
            notes = [base]
            for pc in order[1:]:
                p = notes[-1] + 1
                while p % 12 != pc:
                    p += 1
                notes.append(p)
            if notes[-1] <= high:
                out.append(tuple(notes))
    return out


def _drop2(v: Voicing) -> Optional[Voicing]:
    if len(v) < 4:
        return None
    dropped = v[-2] - 12
    return tuple(sorted([dropped, *v[:-2], v[-1]]))


def candidates(pitches: Sequence[int], low: int = 52, high: int = 79, style: str = "close",
               bass_present: bool = False, max_voices: int = 4) -> List[Voicing]:
    """Every acceptable voicing of a chord inside [low, high]."""
    if style not in STYLES:
        raise ValueError("style must be one of %s" % ", ".join(STYLES))
    if not pitches:
        return []
    found: List[Voicing] = []
    for pcs in _tone_sets(pitches, bass_present or style == "rootless", max_voices):
        for v in _close_positions(pcs, low, high):
            if style == "spread":
                d = _drop2(v)
                if d is not None and d[0] >= low and _li_ok(d):
                    found.append(d)
                if len(v) < 4 and _li_ok(v):
                    found.append(v)
            elif _li_ok(v):
                found.append(v)
    smooth = [v for v in found if not has_cluster(v)]
    if smooth:                                     # a minor-second rub only when nothing else fits
        found = smooth
    if not found:                                  # nothing fits the limits: widen the window once
        if high - low < 36:
            return candidates(pitches, low, high + 12, style, bass_present, max_voices)
        return [tuple(sorted(pitches))]
    return sorted(set(found))


def _clusters(v: Voicing) -> float:
    cost = 0.0
    for a, b in zip(v, v[1:]):
        if b - a == 1:
            cost += 6.0                             # minor second between neighbours: harsh in a comp
        elif b - a == 2 and a < 60:
            cost += 1.0
    return cost


def _motion(a: Voicing, b: Voicing) -> float:
    """Voice-leading distance: paired voices when sizes match, nearest-note otherwise."""
    if len(a) == len(b):
        return float(sum(abs(x - y) for x, y in zip(a, b)))
    there = sum(min(abs(x - y) for y in b) for x in a)
    back = sum(min(abs(x - y) for x in a) for y in b)
    return (there + back) / 2.0 + 1.0


def _omitted(v: Voicing, chord: Sequence[int], bass_present: bool) -> float:
    """What leaving tones out costs: nothing for a root the bass plays, little for a fifth or a ninth,
    a lot for the third or the seventh (they name the chord)."""
    have = {p % 12 for p in v}
    cost = 0.0
    for i, p in enumerate(chord):
        if p % 12 in have:
            continue
        cost += {0: 0.0 if bass_present else 2.0, 2: 0.5 if bass_present else 1.2}.get(i, 0.4 if i >= 4 else 3.0)
    return cost


def _static_cost(v: Voicing, chord: Sequence[int], center: float, prefer_root: bool, bass_present: bool) -> float:
    mean = sum(v) / len(v)
    cost = 0.15 * abs(mean - center) + _clusters(v) + _omitted(v, chord, bass_present)
    if prefer_root and v[0] % 12 != chord[0] % 12:
        cost += 0.8
    return cost


def lead(chords: Sequence[Sequence[int]], low: int = 52, high: int = 79, style: str = "close",
         bass_present: bool = False, center: Optional[float] = None, max_voices: int = 4,
         loop: bool = True) -> List[List[int]]:
    """Voicings for a progression with the smallest total motion (the loop back included when loop)."""
    if not chords:
        return []
    middle = float(center if center is not None else (low + high) / 2.0)
    cands: List[List[Voicing]] = [candidates(c, low, high, style, bass_present, max_voices) if c else [()] for c in chords]
    prefer_root = not bass_present and style != "rootless"

    def step(prev: Voicing, cur: Voicing) -> float:
        if not prev or not cur:
            return 0.0
        return _motion(prev, cur) + 0.5 * abs(prev[-1] - cur[-1])

    def solve(first: Voicing) -> Tuple[float, List[Voicing]]:
        costs: List[float] = [_static_cost(first, chords[0], middle, prefer_root, bass_present) if first else 0.0]
        paths: List[List[Voicing]] = [[first]]
        for i in range(1, len(chords)):
            new_costs: List[float] = []
            new_paths: List[List[Voicing]] = []
            for v in cands[i]:
                stat = _static_cost(v, chords[i], middle, prefer_root, bass_present) if v else 0.0
                best_j = min(range(len(paths)), key=lambda j: costs[j] + step(paths[j][-1], v))
                new_costs.append(costs[best_j] + step(paths[best_j][-1], v) + stat)
                new_paths.append(paths[best_j] + [v])
            costs, paths = new_costs, new_paths
        totals = [c + (step(p[-1], p[0]) if loop and len(chords) > 1 else 0.0) for c, p in zip(costs, paths)]
        k = min(range(len(totals)), key=lambda j: (totals[j], paths[j]))
        return totals[k], paths[k]

    firsts = sorted(cands[0], key=lambda v: (_static_cost(v, chords[0], middle, prefer_root, bass_present) if v else 0.0, v))[:10]
    best = min((solve(f) for f in firsts), key=lambda r: (r[0], r[1]))
    return [list(v) for v in best[1]]


def voice(pitches: Sequence[int], low: int = 52, high: int = 79, style: str = "close", bass_present: bool = False,
          center: Optional[float] = None, previous: Optional[Sequence[int]] = None, max_voices: int = 4) -> List[int]:
    """One chord: the best voicing on its own, or the smoothest move from `previous`."""
    if previous:
        middle = float(center if center is not None else (low + high) / 2.0)
        prev = tuple(sorted(previous))
        opts = candidates(pitches, low, high, style, bass_present, max_voices)
        return list(min(opts, key=lambda v: (_motion(prev, v) + 0.5 * abs(prev[-1] - v[-1]) + _static_cost(
            v, pitches, middle, False, bass_present), v)))
    return lead([pitches], low, high, style, bass_present, center, max_voices, loop=False)[0]


def has_cluster(voicing: Sequence[int]) -> bool:
    """True when two neighbouring voices are a minor second apart."""
    v = sorted(voicing)
    return any(b - a == 1 for a, b in zip(v, v[1:]))


def respects_low_limits(voicing: Sequence[int]) -> bool:
    return _li_ok(sorted(voicing))


__all__ = ["LOW_INTERVAL_LIMIT", "STYLES", "candidates", "has_cluster", "lead", "respects_low_limits", "voice"]
