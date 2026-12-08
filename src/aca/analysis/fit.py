"""Fit a new part to the open set: the set's key, each scene's chords and length, what each scene is.

Pure functions over a ProjectContext (read-only). The MCP layer gathers the context from Live and
uses these answers to render a part that belongs to the song instead of a generic loop in C:

- key: the song's root and scale when Live has them, else an estimate from the MIDI in the set;
- harmony: per scene, the chords of the harmony track playing there (chords, keys or pad, then bass
  roots), as roman numerals, one per bar;
- length: per scene, the longest clip already in it;
- kind: what the scene name says it is (intro, verse, hook, ...), which sets how full the part plays.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Tuple

from aca.analysis import music
from aca.analysis.context import ProjectContext, Track
from aca.theory.core import LIVE_SCALE_NAMES, NOTE_NAMES, note_to_pc, scale_intervals
from aca.theory.harmony import diatonic_chords

OURS_FROM_LIVE = {v.lower(): k for k, v in LIVE_SCALE_NAMES.items()}
KIND_WORDS: List[Tuple[str, Tuple[str, ...]]] = [
    ("intro", ("intro", "entrada")),
    ("outro", ("outro", "ending", "final", "salida")),
    ("breakdown", ("breakdown", "break", "bajada")),
    ("build", ("build", "riser", "subida", "pre")),
    ("hook", ("hook", "chorus", "coro", "estribillo", "drop", "gancho")),
    ("verse", ("verse", "verso", "estrofa")),
    ("bridge", ("bridge", "puente")),
]
# How full a part plays per section kind: (velocity scale, phrase mode, energy rank for fills).
KIND_FEEL: Dict[str, Tuple[float, str, int]] = {
    "intro": (0.84, "loop", 0), "outro": (0.84, "loop", 0), "breakdown": (0.86, "loop", 0), "build": (0.94, "auto", 1),
    "verse": (0.92, "auto", 1), "bridge": (0.9, "auto", 1), "hook": (1.0, "auto", 2), "section": (0.96, "auto", 1),
}
HARMONY_ORDER = ("chords", "pad", "bass")


@dataclass(frozen=True)
class SceneFit:
    scene: int
    name: str
    kind: str
    bars: int
    progression: Tuple[str, ...]      # roman numerals, one per bar; empty = none found
    source: str                       # where the chords came from ("Keys, scene 2"), "" if none

    @property
    def velocity_scale(self) -> float:
        return KIND_FEEL.get(self.kind, KIND_FEEL["section"])[0]

    @property
    def phrase(self) -> str:
        return KIND_FEEL.get(self.kind, KIND_FEEL["section"])[1]

    @property
    def energy_rank(self) -> int:
        return KIND_FEEL.get(self.kind, KIND_FEEL["section"])[2]


def section_kind(name: str) -> str:
    low = name.lower()
    for kind, words in KIND_WORDS:
        if any(re.search(r"(?<![a-z])%s" % re.escape(w), low) for w in words):
            return kind
    return "section"


def set_key(ctx: ProjectContext) -> Optional[Tuple[str, str, str]]:
    """(root, scale, source) from Live's song key, else estimated from the set's MIDI."""
    if ctx.root_note is not None and ctx.scale_name:
        ours = OURS_FROM_LIVE.get(str(ctx.scale_name).lower())
        if ours:
            return NOTE_NAMES[int(ctx.root_note) % 12], ours, "the song's key in Live"
    notes = [n for t in ctx.tracks if t.role not in ("drums", "percussion") for c in t.clips.values() for n in c.notes]
    est = music.estimate_key(notes)
    if est and est.get("confidence") != "low":
        return str(est["root"]), str(est["scale"]), "estimated from the MIDI in the set (%s confidence)" % est["confidence"]
    return None


def used_scenes(ctx: ProjectContext, exclude_track: Optional[int] = None) -> List[int]:
    return sorted({s for t in ctx.tracks if t.index != exclude_track for s in t.clips})


def scene_bars(ctx: ProjectContext, scene: int, exclude_track: Optional[int] = None) -> Optional[int]:
    lengths = [c.length for t in ctx.tracks if t.index != exclude_track for s, c in t.clips.items() if s == scene and c.length]
    if not lengths:
        return None
    return max(1, int(round(max(lengths) / ctx.bar_beats)))


def _harmony_tracks(ctx: ProjectContext, scene: int, exclude_track: Optional[int]) -> List[Track]:
    found = [t for t in ctx.tracks if t.index != exclude_track and scene in t.clips and t.clips[scene].is_midi
             and t.clips[scene].notes and t.role in HARMONY_ORDER]
    return sorted(found, key=lambda t: (HARMONY_ORDER.index(t.role), t.index))


def _numeral(symbol: Optional[str], key_pc: int, scale: str) -> Optional[str]:
    if not symbol:
        return None
    numeral = music.roman(symbol, key_pc, "minor" if scale in ("minor", "dorian", "phrygian", "harmonic_minor",
                                                                "melodic_minor", "minor_pentatonic", "blues") else "major")
    numeral = numeral.replace("ø7", "°")
    return None if "?" in numeral else numeral


_ROMANS = ["I", "II", "III", "IV", "V", "VI", "VII"]


def _diatonic_numeral(root_name: Optional[str], key: Tuple[str, str]) -> Optional[str]:
    """A bass note read as the key's own chord on that degree (E in D major is ii, not II)."""
    if not root_name:
        return None
    try:
        intervals = scale_intervals(key[1])
        chords = diatonic_chords(key[0], key[1]) if len(intervals) == 7 else None
    except ValueError:
        return None
    interval = (note_to_pc(root_name) - note_to_pc(key[0])) % 12
    if chords is None or interval not in intervals:
        return None
    degree = intervals.index(interval)
    quality = str(chords[degree]["quality"])
    numeral = _ROMANS[degree]
    if quality.startswith("min") or quality == "m":
        return numeral.lower()
    if quality.startswith("dim"):
        return numeral.lower() + "°"
    return numeral


def _roots(numerals: Sequence[str], key: Tuple[str, str]) -> List[int]:
    from aca.theory.core import chord_from_numeral
    return [int(chord_from_numeral(n, key[0], key[1])["root"]) % 12 for n in numerals]


def scene_harmony(ctx: ProjectContext, scene: int, key: Tuple[str, str], exclude_track: Optional[int] = None,
                  bars: Optional[int] = None) -> Tuple[Tuple[str, ...], str]:
    """Roman numerals per bar for one scene, from the first harmony track that plays there (a bass line
    gives the key's own chord on each root)."""
    key_pc = note_to_pc(key[0])
    for track in _harmony_tracks(ctx, scene, exclude_track):
        clip = track.clips[scene]
        length = clip.length or (bars or 4) * ctx.bar_beats
        from_bass = track.role == "bass"
        if from_bass:
            symbols = [_bass_root(clip.notes, b * ctx.bar_beats, (b + 1) * ctx.bar_beats) for b in
                       range(max(1, int(round(length / ctx.bar_beats))))]
        else:
            symbols = music.chords_per_bar(clip.notes, ctx.bar_beats, length)
        numerals: List[str] = []
        last: Optional[str] = None
        for sym in symbols:
            n = (_diatonic_numeral(sym, key) if from_bass else _numeral(sym, key_pc, key[1])) or last
            if n:
                numerals.append(n)
                last = n
        if numerals and sum(1 for s in symbols if s) >= max(1, len(symbols) // 2):
            if last and len(numerals) < len(symbols):         # leading empty bars take the first chord
                numerals = [numerals[0]] * (len(symbols) - len(numerals)) + numerals
            return tuple(numerals), "%s, scene %d" % (track.name, scene + 1)
    return (), ""


def _bass_root(notes: Sequence[Dict[str, Any]], lo: float, hi: float) -> Optional[str]:
    """The bar's chord as the bass implies it: its longest low note, read as a triad root."""
    weights: Dict[int, float] = {}
    for n in notes:
        s, e = float(n["start_time"]), float(n["start_time"]) + float(n["duration"])
        overlap = min(e, hi) - max(s, lo)
        if overlap > 0:
            pc = int(n["pitch"]) % 12
            weights[pc] = weights.get(pc, 0.0) + overlap * (1.5 if lo - 1e-6 <= s < lo + 0.5 else 1.0)
    if not weights:
        return None
    return NOTE_NAMES[max(weights, key=lambda pc: (weights[pc], -pc))]


def fit_scenes(ctx: ProjectContext, scenes: Sequence[int], key: Tuple[str, str], default_bars: int,
               exclude_track: Optional[int] = None) -> List[SceneFit]:
    """Every requested scene with its length, kind and chords. A scene with no chords of its own takes the
    song's progression (the one most scenes play); a bass-only scene whose roots follow that progression
    takes it with its sevenths, instead of plain triads guessed from the roots."""
    found: Dict[int, Tuple[Tuple[str, ...], str]] = {}
    for s in used_scenes(ctx, exclude_track):
        found[s] = scene_harmony(ctx, s, key, exclude_track)
    chordal = [p for p, src in found.values() if p and not _is_bass(ctx, src)]
    song: Tuple[str, ...] = max(set(chordal), key=lambda p: (chordal.count(p), len(p))) if chordal else ()
    song_scene = next((src for _, (p, src) in sorted(found.items()) if p == song), "")
    out: List[SceneFit] = []
    for s in scenes:
        name = ctx.scenes[s] if 0 <= s < len(ctx.scenes) else ""
        bars = scene_bars(ctx, s, exclude_track) or default_bars
        progression, source = found.get(s) or scene_harmony(ctx, s, key, exclude_track, bars)
        if song and (not progression or (_is_bass(ctx, source) and _follows(progression, song, key))):
            how = "the song's chords (%s); this scene has %s" % (song_scene, "only a bass line that follows them"
                                                                   if progression else "no chords of its own")
            progression, source = song, how
        out.append(SceneFit(scene=s, name=name or "Scene %d" % (s + 1), kind=section_kind(name), bars=bars,
                            progression=progression, source=source))
    return out


def _is_bass(ctx: ProjectContext, source: str) -> bool:
    track = source.split(",")[0]
    return any(t.name == track and t.role == "bass" for t in ctx.tracks)


def _follows(roots_prog: Sequence[str], song: Sequence[str], key: Tuple[str, str]) -> bool:
    a, b = _roots(roots_prog, key), _roots(song, key)
    return bool(a) and all(x == b[i % len(b)] for i, x in enumerate(a))


__all__ = ["KIND_FEEL", "SceneFit", "fit_scenes", "scene_bars", "scene_harmony", "section_kind", "set_key", "used_scenes"]
