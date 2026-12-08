"""Musical Validation Engine: rule checks over generated parts, progressions and arrangements.

Checks are necessary, not sufficient: passing them means a part follows the conventions it
was asked to follow and avoids common mistakes (wrong register, notes off the harmony,
melodies with no breath, flat energy). It does not mean the music is good; that remains an
ear decision (D12), so every report says so and the material stays "draft".
"""

from __future__ import annotations

from statistics import median
from typing import Any, Dict, List, Optional, Sequence, Tuple

from aca.compose import ROLE_RANGES, Context, harmony_timeline
from aca.contracts.music import MidiPattern, Note, ProductionPlan, SectionPlan
from aca.rhythm import DRUMS, Grid, syncopation
from aca.rhythm.feel import swung_share
from aca.theory.voicing import has_cluster, respects_low_limits
from aca.styles import Profile
from aca.theory.core import note_to_pc, scale_intervals
from aca.theory.harmony import function_of

Check = Dict[str, Any]
DISCLAIMER = ("Rule checks are necessary, not sufficient: they catch mistakes and convention breaks, "
              "they cannot hear. Treat the result as a draft until you have listened.")
MELODIC = ("lead", "arp")
HARMONIC = ("chords", "keys", "pad")


def _check(area: str, name: str, ok: bool, detail: str, warn_only: bool = False) -> Check:
    return {"area": area, "name": name, "status": "pass" if ok else ("warn" if warn_only else "fail"), "detail": detail}


def _chord_pcs_at(timeline: List[Dict[str, Any]], t: float) -> set[int]:
    for c in timeline:
        if c["start"] <= t < c["start"] + c["length"]:
            return {p % 12 for p in c["pitches"]}
    return {p % 12 for p in timeline[-1]["pitches"]} if timeline else set()


def _strong(t: float, ctx: Context, min_weight: int = 2) -> bool:
    grid = ctx.grid
    step = int(round((t % ctx.bar_beats) / grid.step))
    return abs(t / grid.step - round(t / grid.step)) < 0.2 and grid.metric_weight(step) >= min_weight


# ── parts ────────────────────────────────────────────────────────────────

def check_structure(p: MidiPattern) -> List[Check]:
    bad_time = [n for n in p.notes if n.start_time >= p.length_beats or n.start_time + n.duration > p.length_beats + 1e-6]
    overlaps = 0
    by_pitch: Dict[int, List[Note]] = {}
    for n in p.notes:
        by_pitch.setdefault(n.pitch, []).append(n)
    for notes in by_pitch.values():
        notes = sorted(notes, key=lambda n: n.start_time)
        overlaps += sum(1 for a, b in zip(notes, notes[1:]) if a.start_time + a.duration > b.start_time + 1e-6)
    return [
        _check("structure", "notes inside the clip", not bad_time, "%d notes outside %.2f beats" % (len(bad_time), p.length_beats)),
        _check("structure", "no same-pitch overlaps", overlaps == 0, "%d overlapping same-pitch notes" % overlaps, warn_only=True),
        _check("structure", "not empty", bool(p.notes), "%d notes" % len(p.notes)),
    ]


def check_register(p: MidiPattern) -> List[Check]:
    if p.role in ("drums", "percussion") or not p.notes:
        return []
    low, high = ROLE_RANGES.get(p.role, (0, 127))
    inside = sum(1 for n in p.notes if low <= n.pitch <= high) / len(p.notes)
    span = max(n.pitch for n in p.notes) - min(n.pitch for n in p.notes)
    checks = [_check("register", "%s stays in its register" % p.role, inside >= 0.98,
                     "%.0f%% of notes within %d-%d" % (inside * 100, low, high))]
    if p.role in MELODIC:
        checks.append(_check("register", "singable range", span <= 19, "range %d semitones" % span, warn_only=True))
    if p.role == "bass":
        checks.append(_check("register", "bass leaves room above", max(n.pitch for n in p.notes) <= 60,
                             "highest bass note %d" % max(n.pitch for n in p.notes)))
    return checks


def check_harmony(p: MidiPattern, ctx: Context) -> List[Check]:
    if p.role in ("drums", "percussion") or not p.notes:
        return []
    timeline = harmony_timeline(ctx, p.bars)
    key_pcs = {(note_to_pc(ctx.key.root) + i) % 12 for i in scale_intervals(ctx.key.scale)}
    allowed = [n for n in p.notes if n.pitch % 12 in key_pcs or n.pitch % 12 in _chord_pcs_at(timeline, n.start_time)]
    in_key = len(allowed) / len(p.notes)
    # bass: the primary pulses (beats 1 and 3 in 4/4); walking lines pass through scale tones in between
    strong = [n for n in p.notes if _strong(n.start_time, ctx, 3 if p.role == "bass" else 2)]
    on_chord = (sum(1 for n in strong if n.pitch % 12 in _chord_pcs_at(timeline, n.start_time)) / len(strong)) if strong else 1.0
    need = 0.9 if p.role in HARMONIC else (0.75 if p.role == "bass" else 0.6)
    return [
        _check("harmony", "notes belong to the key or the current chord", in_key >= 0.9, "%.0f%%" % (in_key * 100)),
        _check("harmony", "strong beats land on chord tones", on_chord >= need,
               "%.0f%% (needs %.0f%% for %s)" % (on_chord * 100, need * 100, p.role), warn_only=p.role in MELODIC),
    ]


def check_phrase(p: MidiPattern, ctx: Context) -> List[Check]:
    if p.role != "lead" or len(p.notes) < 3:
        return []
    notes = sorted(p.notes, key=lambda n: n.start_time)
    leaps = [abs(b.pitch - a.pitch) for a, b in zip(notes, notes[1:])]
    big = sum(1 for x in leaps if x > 12)
    repeats = longest = 1
    for a, b in zip(notes, notes[1:]):
        repeats = repeats + 1 if a.pitch == b.pitch else 1
        longest = max(longest, repeats)
    gaps = [b.start_time - (a.start_time + a.duration) for a, b in zip(notes, notes[1:])]
    window = ctx.bar_beats * 4
    breaths = sum(1 for g in gaps if g >= 0.2) + sum(1 for n in notes if n.duration >= 1.0)
    needed = max(1, int(p.length_beats // window))
    stepwise = sum(1 for x in leaps if x <= 2) / len(leaps)
    return [
        _check("phrase", "no leaps beyond an octave", big == 0, "%d leaps over 12 semitones" % big),
        _check("phrase", "no long repeated-note runs", longest <= 4, "longest run %d" % longest, warn_only=True),
        _check("phrase", "phrases breathe", breaths >= needed, "%d rests or held notes for %d phrases" % (breaths, needed), warn_only=True),
        _check("phrase", "mostly stepwise with some leaps", 0.35 <= stepwise <= 0.95, "%.0f%% steps" % (stepwise * 100), warn_only=True),
    ]


def check_rhythm(p: MidiPattern, ctx: Context, profile: Profile) -> List[Check]:
    if p.role != "drums" or not p.notes:
        return []
    grid: Grid = ctx.grid
    checks: List[Check] = []
    kicks = [n for n in p.notes if n.pitch == DRUMS["kick"]]
    kick_rule = str({**profile["rhythm"], **ctx.rhythm}.get("kick"))
    bar = ctx.bar_beats
    positions = {round(n.start_time % bar, 1) for n in kicks}
    if kick_rule == "four_on_floor":
        beats = {float(b) for b in range(int(bar))}
        checks.append(_check("groove", "four-on-the-floor kick on every beat", beats <= positions, "kick at %s" % sorted(positions)))
    elif kick_rule == "one_drop":
        checks.append(_check("groove", "one drop: no kick on the downbeat", 0.0 not in positions, "kick at %s" % sorted(positions)))
    elif kick_rule not in ("none",):
        checks.append(_check("groove", "kick anchors the bar", bool(kicks), "%d kicks" % len(kicks)))
    steps = sorted({int(round((n.start_time % bar) / grid.step)) % grid.steps_per_bar for n in kicks})
    if steps:
        sync = syncopation(steps, grid)
        straight = "straight" in profile["rhythm"].get("feel", []) and kick_rule == "four_on_floor"
        checks.append(_check("groove", "kick syncopation fits the feel", not straight or sync <= 0.2,
                             "kick syncopation %.2f" % sync, warn_only=True))
    swing = float({**profile["rhythm"], **ctx.rhythm}.get("swing", 0))
    if swing >= 0.3:
        offs = [n.start_time % 0.5 for n in p.notes if 0.2 < (n.start_time % 0.5) < 0.45 and n.pitch == DRUMS["hat"]]
        delayed = [o for o in offs if o > 0.26]
        checks.append(_check("groove", "swing is audible on the hats", not offs or len(delayed) / len(offs) >= 0.5,
                             "%d of %d off-sixteenths delayed" % (len(delayed), len(offs)), warn_only=True))
    per_bar = len(p.notes) / max(1, p.bars)
    checks.append(_check("density", "drum density is playable", per_bar <= 48, "%.1f hits per bar" % per_bar, warn_only=True))
    return checks


def check_voicing(p: MidiPattern) -> List[Check]:
    """Chords (three or more notes struck together) without minor-second clusters or muddy low intervals."""
    if p.role not in HARMONIC or not p.notes:
        return []
    groups: Dict[float, List[int]] = {}
    for n in p.notes:
        groups.setdefault(round(n.start_time, 2), []).append(n.pitch)
    chords = [sorted(set(v)) for v in groups.values() if len(set(v)) >= 3]
    if not chords:
        return []
    clusters = sum(1 for c in chords if has_cluster(c))
    muddy = sum(1 for c in chords if not respects_low_limits(c))
    return [_check("voicing", "no minor-second clusters", clusters == 0, "%d of %d chords rub" % (clusters, len(chords))),
            _check("voicing", "low intervals stay clear", muddy == 0, "%d of %d chords are muddy low down" % (muddy, len(chords)))]


def check_feel(patterns: Sequence[MidiPattern], swing: float) -> List[Check]:
    """Every part with off-beat sixteenths swings like the piece (otherwise parts flam against each other)."""
    checks: List[Check] = []
    for p in patterns:
        offs = [n for n in p.notes if 0.3 < (n.start_time % 0.5) / 0.5 < 0.8]
        if len(offs) < 4:
            continue
        got = swung_share([{"start_time": n.start_time} for n in p.notes])
        checks.append(_check("feel", "%s shares the piece's swing" % p.role, abs(got - swing) <= 0.2,
                             "implied swing %.2f vs %.2f" % (got, swing), warn_only=True))
    return checks


def validate_pattern(p: MidiPattern, ctx: Context, profile: Profile) -> List[Check]:
    return check_structure(p) + check_register(p) + check_harmony(p, ctx) + check_phrase(p, ctx) + check_rhythm(p, ctx, profile)


# ── harmony and form ─────────────────────────────────────────────────────

def validate_progression(numerals: Sequence[str], loops: bool = True) -> List[Check]:
    funcs = [function_of(n) for n in numerals]
    checks = [
        _check("harmony", "progression moves", len(set(numerals)) > 1 or len(numerals) == 1,
               "%d distinct chords" % len(set(numerals)), warn_only=True),
    ]
    if len(numerals) > 1:
        checks.append(_check("harmony", "has predominant or dominant motion", "S" in funcs or "D" in funcs,
                             "functions %s" % "".join(funcs), warn_only=True))
        if loops:
            checks.append(_check("harmony", "loop turns around (ends away from the tonic)", funcs[-1] != "T",
                                 "ends on %s (%s)" % (numerals[-1], funcs[-1]), warn_only=True))
    return checks


def validate_arrangement(sections: Sequence[SectionPlan], form: Optional[str] = None) -> List[Check]:
    if not sections:
        return [_check("form", "has sections", False, "no sections")]
    energies = [s.energy for s in sections]
    peak = max(range(len(energies)), key=lambda i: energies[i])
    checks = [
        _check("form", "sections are contiguous", all(b.start_bar == a.start_bar + a.bars for a, b in zip(sections, sections[1:])),
               "start bars %s" % [s.start_bar for s in sections]),
        _check("form", "even section lengths", all(s.bars % 2 == 0 or s.bars == 1 for s in sections),
               "bars %s" % [s.bars for s in sections], warn_only=True),
    ]
    if len(sections) >= 3:
        checks.append(_check("energy", "energy has contrast", max(energies) - min(energies) >= 0.3,
                             "range %.2f-%.2f" % (min(energies), max(energies))))
        checks.append(_check("energy", "peak comes after the opening", peak > 0, "peak at %s" % sections[peak].name))
        flat = all(set(a.roles) == set(b.roles) for a, b in zip(sections, sections[1:]))
        checks.append(_check("variation", "instrumentation changes between sections", not flat,
                             "every section uses the same roles" if flat else "roles change", warn_only=True))
    if form == "club":
        checks.append(_check("form", "club sections are 8/16/32 bars", all(s.bars in (4, 8, 16, 32) for s in sections),
                             "bars %s" % [s.bars for s in sections], warn_only=True))
    return checks


def check_masking(patterns: Sequence[MidiPattern]) -> List[Check]:
    medians = {p.role: median(n.pitch for n in p.notes) for p in patterns if p.notes and p.role not in ("drums", "percussion")}
    checks: List[Check] = []
    if "lead" in medians:
        for role in HARMONIC:
            if role in medians:
                gap = medians["lead"] - medians[role]
                checks.append(_check("register", "lead sits above the %s" % role, gap >= 3,
                                     "lead median %.0f vs %s %.0f" % (medians["lead"], role, medians[role]), warn_only=True))
    if "bass" in medians:
        for role in HARMONIC:
            if role in medians:
                checks.append(_check("register", "bass sits below the %s" % role, medians[role] - medians["bass"] >= 12,
                                     "%s median %.0f vs bass %.0f" % (role, medians[role], medians["bass"])))
    return checks


def check_repetition(patterns_by_section: Dict[str, Dict[str, MidiPattern]], sections: Sequence[SectionPlan]) -> List[Check]:
    """Same kind should repeat (recognizable); different kinds should differ somewhere."""
    kinds: Dict[str, List[Tuple[str, ...]]] = {}
    for s in sections:
        sig = tuple(sorted("%s:%d" % (r, len(p.notes)) for r, p in patterns_by_section.get(s.name, {}).items()))
        kinds.setdefault(s.kind, []).append(sig)
    distinct = {k: v[0] for k, v in kinds.items()}
    collisions = len(distinct) - len(set(distinct.values()))
    return [_check("variation", "different section kinds sound different", collisions == 0 or len(distinct) == 1,
                   "%d section kinds share identical material" % collisions, warn_only=True)]


def summarize(checks: Sequence[Check]) -> Dict[str, Any]:
    fails = [c for c in checks if c["status"] == "fail"]
    warns = [c for c in checks if c["status"] == "warn"]
    total = len(checks) or 1
    return {"passed": not fails, "score": round((total - len(fails) - 0.5 * len(warns)) / total, 3),
            "failures": len(fails), "warnings": len(warns), "checks": list(checks),
            "review_status": "draft", "disclaimer": DISCLAIMER}


def validate_plan(plan: ProductionPlan, profile: Profile, ctx: Context) -> Dict[str, Any]:
    checks: List[Check] = []
    checks += validate_progression(plan.progression)
    checks += validate_arrangement(plan.sections, profile["arrangement"].get("form"))
    by_section: Dict[str, Dict[str, MidiPattern]] = {}
    seen: set[Tuple[str, int, int]] = set()
    for track in plan.tracks:
        for section, pattern in track.patterns.items():
            by_section.setdefault(section, {})[track.name] = pattern
            sig = (track.name, pattern.seed, pattern.bars)
            if sig in seen:
                continue                                # repeated material is checked once
            seen.add(sig)
            for c in validate_pattern(pattern, ctx, profile) + check_voicing(pattern):
                checks.append({**c, "track": track.name, "section": section})
    for section in plan.sections:
        checks += [{**c, "section": section.name} for c in check_masking(list(by_section.get(section.name, {}).values()))]
    checks += check_repetition(by_section, plan.sections)
    for section in plan.sections:
        checks += [{**c, "section": section.name} for c in check_feel(list(by_section.get(section.name, {}).values()), ctx.swing)]
    return summarize(checks)
