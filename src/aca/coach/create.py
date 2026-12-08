"""Learning through creation: explain a pattern, improve a groove, demonstrate a progression or a
transition, and set exercises from the producer's own project.

Everything here is pure: it returns notes, explanations and change requests. Requests only ever
create (a new track with clips), so they never touch existing material, and they go through the
normal plan and approval like any other change.
"""

from __future__ import annotations

import random
from typing import Any, Dict, List, Optional, Sequence, Tuple

from aca import patterns as pl
from aca.analysis import music
from aca.analysis.context import ProjectContext, Track
from aca.contracts.coach import Level
from aca.theory.core import chord_from_numeral, parse_progression
from aca.theory.harmony import explain_progression, function_of, tension

Note = Dict[str, Any]
FOCUSES = ("accents", "ghost_notes", "swing", "humanize", "variation")
TRANSITIONS = ("build", "fill", "breakdown", "drop", "riser", "filter_sweep")
DRUM_SNARE = (38, 39, 40)


class CreateError(ValueError):
    pass


# ── explaining ───────────────────────────────────────────────────────────

def explain_notes(notes: Sequence[Note], length: float, bar_beats: float, role: str, level: Level,
                  key: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    if not notes:
        raise CreateError("The clip has no notes to explain")
    f = music.rhythm_facts(notes, bar_beats, length)
    rng = music.pitch_range(notes)
    lines: List[str] = []
    drum = role in ("drums", "percussion")
    if drum:
        voices: Dict[int, List[float]] = {}
        for n in notes:
            voices.setdefault(int(n["pitch"]), []).append(float(n["start_time"]))
        names = {v: k for k, v in pl.GM_VOICES.items()}
        for pitch, starts in sorted(voices.items()):
            beats = sorted({round((s % bar_beats) + 1, 2) for s in starts})
            lines.append("%s hits at beats %s of the bar" % (names.get(pitch, "note %d" % pitch),
                                                             ", ".join("%g" % b for b in beats[:8])))
    else:
        chords = music.chords_per_bar(notes, bar_beats, length)
        if sum(1 for c in chords if c) >= max(1, len(chords) // 2):
            lines.append("Chords per bar: %s" % " ".join(c or "-" for c in chords))
            if key:
                lines.append("In %s %s: %s" % (key["root"], key["scale"], " ".join(
                    music.roman(c, key["pc"], key["scale"]) if c else "-" for c in chords)))
        if rng:
            lines.append("Range %s to %s" % (music.note_name(rng[0]), music.note_name(rng[1])))
    feel: List[str] = []
    if f["on_8th_offbeats"] > 0.4:
        feel.append("many notes on the off-beats (the 'and'), which gives it bounce")
    if f["on_16th_offbeats"] > 0.25:
        feel.append("16th-note syncopation")
    if f["on_beats"] > 0.7:
        feel.append("mostly on the beat, steady and driving")
    if f["ghost_notes"]:
        feel.append("%d soft ghost notes" % f["ghost_notes"])
    if f["velocity_spread"] < 10:
        feel.append("even velocities (it can feel mechanical)")
    if f["on_16th_grid"] < 0.9:
        feel.append("loose timing off the grid (played or swung)")
    plain = {
        "beginner": "This %s part has about %s notes per bar%s." % (role, f["notes_per_bar"],
                                                                    "; " + feel[0] if feel else ""),
        "intermediate": "%s notes per bar; %s." % (f["notes_per_bar"], "; ".join(feel) or "a straight feel"),
        "advanced": "%s n/bar, grid %.0f%%, off-8ths %.0f%%, off-16ths %.0f%%, velocity %d-%d%s." % (
            f["notes_per_bar"], f["on_16th_grid"] * 100, f["on_8th_offbeats"] * 100, f["on_16th_offbeats"] * 100,
            f["velocity_min"], f["velocity_max"], "; " + "; ".join(feel) if feel else ""),
    }[level]
    return {"explanation": plain, "details": lines, "facts": f, "evidence": "MIDI notes of the clip (not its sound)"}


def explain_library_pattern(pattern_id: str, level: Level) -> Dict[str, Any]:
    p = pl.library().get(pattern_id)
    meter = tuple(p.get("meters", [[4, 4]])[0])
    notes = pl.render(p, pl.variation_names(p)[0], int(p.get("bars", 1)), pl.context(meter=(int(meter[0]), int(meter[1]))))
    role = "drums" if p["role"] in pl.DRUM_ROLES else p["role"]
    out = explain_notes(notes, pl.clip_length(int(p.get("bars", 1)), (int(meter[0]), int(meter[1]))),
                        meter[0] * 4.0 / meter[1], role, level)
    out["pattern"] = {"id": p["id"], "name": p.get("name"), "description": p.get("description"),
                      "variations": pl.variation_names(p)}
    return out


# ── improving a groove ───────────────────────────────────────────────────

def _is_drum(role: str) -> bool:
    return role in ("drums", "percussion")


def improve_groove(notes: Sequence[Note], length: float, bar_beats: float, focus: str, role: str,
                   amount: float = 0.5, seed: int = 0) -> Tuple[List[Note], List[str]]:
    if focus not in FOCUSES:
        raise CreateError("focus must be one of %s" % ", ".join(FOCUSES))
    if not notes:
        raise CreateError("The clip has no notes")
    amount = max(0.0, min(1.0, amount))
    rng = random.Random(seed)
    out = [dict(n) for n in notes]
    changes: List[str] = []
    if focus == "accents":
        for n in out:
            pos = float(n["start_time"]) % 1.0
            if pos < 0.01:
                n["velocity"] = min(127, int(n["velocity"]) + int(14 * amount + 4))
            elif abs(pos - 0.5) < 0.01:
                n["velocity"] = max(1, int(n["velocity"]) - int(8 * amount))
            else:
                n["velocity"] = max(1, int(n["velocity"]) - int(22 * amount + 6))
        changes.append("on-beat notes louder, off-beats softer, 16ths softest")
    elif focus == "ghost_notes":
        if not _is_drum(role):
            raise CreateError("ghost notes are for drum parts; try 'accents' or 'humanize' on %s" % role)
        snare = next((p for p in DRUM_SNARE if any(int(n["pitch"]) == p for n in out)), 38)
        taken = {round(float(n["start_time"]), 3) for n in out if int(n["pitch"]) == snare}
        added = 0
        bars = int(round(length / bar_beats))
        for b in range(bars):
            for off in (0.75, 1.75, 2.25, 3.75):
                t = round(b * bar_beats + off, 3)
                if t < length and t not in taken and rng.random() < 0.35 + 0.5 * amount:
                    out.append({"pitch": snare, "start_time": t, "duration": 0.2, "velocity": 34 + rng.randint(0, 14),
                                "mute": False})
                    added += 1
        changes.append("%d soft ghost snares on 16th off-beats" % added)
    elif focus == "swing":
        shift = 0.25 * (amount * 0.33)
        moved = 0
        for n in out:
            s = float(n["start_time"])
            if abs((s * 4) % 2 - 1) < 0.02:
                n["start_time"] = round(s + shift, 4)
                moved += 1
        changes.append("%d 16th off-beat notes delayed by %.3f beats" % (moved, shift))
    elif focus == "humanize":
        for n in out:
            s = float(n["start_time"])
            if s % 1.0 > 0.01:                                  # beats stay anchored
                n["start_time"] = round(max(0.0, s + rng.uniform(-0.015, 0.015) * amount), 4)
            n["velocity"] = int(max(1, min(127, int(n["velocity"]) + rng.randint(-int(12 * amount) - 1, int(12 * amount) + 1))))
        changes.append("small timing drift off the beat and velocity variation; beats stay anchored")
    else:  # variation
        bars = int(round(length / bar_beats))
        last = (bars - 1) * bar_beats
        removed = [n for n in out if float(n["start_time"]) >= last and float(n["start_time"]) % 1.0 > 0.01
                   and rng.random() < 0.4 * amount + 0.2]
        out = [n for n in out if n not in removed]
        if _is_drum(role):
            for i, off in enumerate((3.0, 3.25, 3.5, 3.75)):
                t = last + off
                if t < length:
                    out.append({"pitch": 38 if i < 2 else 45, "start_time": t, "duration": 0.2, "velocity": 84 + 8 * i, "mute": False})
            changes.append("last bar: %d off-beat notes removed, a fill on beat 4" % len(removed))
        else:
            changes.append("last bar: %d off-beat notes removed for breathing room" % len(removed))
    out = [n for n in out if float(n["start_time"]) < length]
    return sorted(out, key=lambda n: (float(n["start_time"]), int(n["pitch"]))), changes


# ── progressions ─────────────────────────────────────────────────────────

def progression_lesson(progression: str, key: str, scale: str, level: Level, bars_per_chord: int = 1) -> Dict[str, Any]:
    numerals = parse_progression(progression)
    if not numerals:
        raise CreateError("Give a progression like 'I V vi IV'")
    try:
        chords = [chord_from_numeral(n, key, scale) for n in numerals]
    except ValueError as e:
        raise CreateError(str(e))
    names = {"T": "home (rest)", "S": "moving away", "D": "tension that wants to go home"}
    steps: List[Dict[str, Any]] = []
    for n, c in zip(numerals, chords):
        named = music.name_chord({p % 12: 1.0 for p in c["pitches"]}, c["pitches"][0] % 12)
        steps.append({"numeral": n, "chord": named[0] if named else n,
                      "notes": [music.note_name(p) for p in c["pitches"]], "function": function_of(n),
                      "role": names[function_of(n)] if function_of(n) != "T" or n.rstrip("7") in ("I", "i", "Imaj")
                      else "close to home (a softer rest)", "tension": tension(n)})
    if level == "beginner":
        text = ["%s (%s): %s" % (s["chord"], s["numeral"], s["role"]) for s in steps]
    else:
        text = explain_progression(numerals, key, scale)
    if level == "advanced":
        moves: List[int] = []
        for a, b in zip(chords, chords[1:] + chords[:1]):
            common = len({p % 12 for p in a["pitches"]} & {p % 12 for p in b["pitches"]})
            moves.append(common)
        text.append("Common tones between neighbouring chords (loop included): %s; more common tones = smoother voice leading" % moves)
    bar = 4.0
    span = bars_per_chord * bar
    chord_notes: List[Note] = []
    bass_notes: List[Note] = []
    for i, c in enumerate(chords):
        voiced = sorted(p if p >= 55 else p + 12 for p in c["pitches"])
        for p in voiced:
            chord_notes.append({"pitch": p, "start_time": i * span, "duration": span * 0.95, "velocity": 84, "mute": False})
        bass_notes.append({"pitch": c["pitches"][0] - 24, "start_time": i * span, "duration": span * 0.9, "velocity": 96, "mute": False})
    return {"progression": numerals, "key": "%s %s" % (key, scale), "chords": steps, "explanation": text,
            "demo": {"chords": chord_notes, "bass": bass_notes, "length": span * len(chords)}}


# ── transitions ──────────────────────────────────────────────────────────

_TRANSITION_TEXT: Dict[str, Dict[str, Any]] = {
    "build": {"what": "Rising density and pitch before a big section.",
              "steps": ["Snare or clap hits get denser: quarters, then 8ths, then 16ths over the last bars.",
                        "A riser climbs in pitch underneath.", "Take the kick out for the last bar.",
                        "Land the next section on the downbeat."]},
    "fill": {"what": "A drum figure that ends a phrase.",
             "steps": ["Keep the groove for 3 bars.", "In bar 4, replace the last beat with snares and toms.",
                       "Hit a crash on the next downbeat."]},
    "breakdown": {"what": "A thinner section that gives the ear a rest.",
                  "steps": ["Remove the kick and bass.", "Keep the chords or a pad and one melodic idea.",
                            "Bring parts back one by one, or all at once on the drop."]},
    "drop": {"what": "The moment everything returns.",
             "steps": ["Thin the section before it.", "Leave a short gap (half a beat to a bar) before the downbeat.",
                       "Bring kick, bass and the main hook in together, with a crash or impact."]},
    "riser": {"what": "A sound that climbs to announce a change.",
              "steps": ["Use a motif or noise that rises over 4-8 bars.", "Automate a filter and volume up with it.",
                        "Stop it exactly on the next downbeat."]},
    "filter_sweep": {"what": "A filter opening (or closing) over several bars.",
                     "steps": ["Put an Auto Filter on the part or its group.", "Draw the cutoff rising over the build in the Arrangement.",
                               "Snap it fully open on the downbeat."],
                     "manual": "Automation is drawn by you: this integration does not write automation yet."},
}


def transition_lesson(kind: str, level: Level, ctx: Optional[ProjectContext] = None) -> Dict[str, Any]:
    if kind not in TRANSITIONS:
        raise CreateError("kind must be one of %s" % ", ".join(TRANSITIONS))
    info = _TRANSITION_TEXT[kind]
    steps = list(info["steps"]) if level != "beginner" else list(info["steps"])[:3]
    demo: Dict[str, Tuple[List[Note], float]] = {}
    if kind in ("build", "fill"):
        lib = pl.library()
        if kind == "build":
            notes: List[Note] = []
            for bar, step in enumerate((1.0, 1.0, 0.5, 0.25)):         # quarters, quarters, 8ths, 16ths
                t = 0.0
                while t < 4.0 - 1e-9:
                    notes.append({"pitch": 38, "start_time": bar * 4 + t, "duration": min(step, 0.25) * 0.9,
                                  "velocity": int(60 + 15 * bar + 10 * t / 4), "mute": False})
                    t += step
            demo["Snare Build"] = (notes, 16.0)
            demo["Riser"] = (pl.render(lib.get("motif/rising_three"), "C", 4, pl.context("C", "minor", "i", center=72)), 16.0)
        else:
            demo["Fill"] = (pl.render(lib.get("drums/rock_beat"), "A", 4, pl.context(), fill=True), 16.0)
    if kind == "riser":
        demo["Riser"] = (pl.render(pl.library().get("motif/rising_three"), "C", 4, pl.context("C", "minor", "i", center=72)), 16.0)
    in_project: List[str] = []
    if ctx is not None and kind in ("breakdown", "drop"):
        scenes = ctx.used_scenes()
        if scenes:
            busiest = max(scenes, key=lambda s: len(ctx.scene_tracks(s)))
            keep = [t.name for t in ctx.scene_tracks(busiest) if t.role in ("chords", "pad", "lead", "vocal")]
            drop = [t.name for t in ctx.scene_tracks(busiest) if t.role in ("drums", "bass")]
            in_project.append("From scene %d: keep %s; take out %s" % (
                busiest + 1, ", ".join(keep) or "one melodic part", ", ".join(drop) or "the drums and bass"))
    return {"kind": kind, "what": info["what"], "steps": steps, "manual": info.get("manual"),
            "demo": {k: {"notes": v[0], "length": v[1]} for k, v in demo.items()}, "in_your_project": in_project}


# ── exercises ────────────────────────────────────────────────────────────

def _pick(ctx: ProjectContext, roles: Sequence[str]) -> Optional[Track]:
    for r in roles:
        for t in ctx.by_role(r):
            if any(c.notes for c in t.clips.values()):
                return t
    return None


def exercise(ctx: Optional[ProjectContext], level: Level, focus: str = "") -> Dict[str, Any]:
    """An exercise built from the producer's own material when there is some."""
    focus = focus or {"beginner": "drums", "intermediate": "groove", "advanced": "arrangement"}[level]
    if ctx is not None:
        if focus in ("drums", "groove"):
            t = _pick(ctx, ("drums", "percussion"))
            if t is not None:
                slot = min(s for s, c in t.clips.items() if c.notes)
                clip = t.clips[slot]
                f = music.rhythm_facts(clip.notes, ctx.bar_beats, clip.length)
                tasks = ["A copy of your '%s' clip is placed on a new practice track (your clip stays as it is)." % t.name,
                         "Make the notes on beats 1 and 3 louder and the others softer." if level == "beginner" else
                         "Add 3-5 ghost notes (velocity 30-50) between the snares.",
                         "Play the copy and the original one after the other and say which feels better and why."]
                if level == "advanced":
                    tasks.insert(2, "Apply swing from the Groove Pool to the copy only and compare at 0%, 25% and 50%.")
                return {"title": "Groove practice on your %s" % t.name, "focus": focus, "level": level, "tasks": tasks,
                        "based_on": {"track": t.name, "clip_slot": slot, "facts": f},
                        "check": "The copy has a wider velocity range than the original (now %d-%d)." % (
                            f["velocity_min"], f["velocity_max"]),
                        "setup": {"name": "Practice: %s" % t.name, "clips": [{"name": "Your groove (copy)", "notes": clip.notes,
                                                                              "length": clip.length}],
                                  "instrument_from": t.index}}
        if focus in ("harmony", "chords"):
            from aca.analysis.doctor import facts
            fx = facts(ctx)
            key = fx["key_estimate"]
            if key:
                prog = "I V vi IV" if key["scale"] == "major" else "i VI III VII"
                lesson = progression_lesson(prog, key["root"], key["scale"], level)
                return {"title": "A new progression in your key (%s %s)" % (key["root"], key["scale"]), "focus": focus,
                        "level": level, "tasks": ["Play the demo progression under your parts.",
                                                  "Swap one chord for another chord from the key and listen.",
                                                  "Use the version you like for your next section."],
                        "based_on": {"key_estimate": key}, "check": "Your new section uses a progression different from the first.",
                        "setup": {"name": "Practice: Chords", "clips": [{"name": prog, "notes": lesson["demo"]["chords"],
                                                                         "length": lesson["demo"]["length"]}]}}
        if focus == "arrangement" and ctx.used_scenes():
            scenes = ctx.used_scenes()
            return {"title": "Make your sections different", "focus": focus, "level": level,
                    "tasks": ["List which parts play in each of your %d scenes." % len(scenes),
                              "Pick the biggest scene and remove two parts from the scene before it.",
                              "Add a one-bar fill or a riser where they meet." if level != "beginner" else
                              "Listen to the change from the thin scene to the big one."],
                    "based_on": {"parts_per_scene": {s + 1: len(ctx.scene_tracks(s)) for s in scenes}},
                    "check": "At least one scene has fewer parts than the scene after it.", "setup": None}
    pattern = {"beginner": "drums/pop_backbeat", "intermediate": "drums/boom_bap", "advanced": "drums/breakbeat"}[level]
    notes = pl.render(pl.library().get(pattern), "A", 2, pl.context())
    return {"title": "Program a %s groove" % pattern.split("/")[1].replace("_", " "), "focus": focus or "drums", "level": level,
            "tasks": ["Listen to the example clip on the new practice track.", "Copy the kick and snare by hand into an empty clip.",
                      "Change one hit and listen to how the feel changes."],
            "based_on": {"example": pattern}, "check": "Your clip has the kick and snare in the same places as the example.",
            "setup": {"name": "Practice: Drums", "clips": [{"name": "Example", "notes": notes, "length": 8.0}]}}


# ── change requests (create only) ────────────────────────────────────────

def new_track_requests(track_count: int, name: str, clips: Sequence[Dict[str, Any]],
                       instrument: Optional[Tuple[str, str]] = None) -> List[Dict[str, Any]]:
    """A new MIDI track at the end with the given clips (in their "slot", else the first slots): nothing
    existing is touched. instrument is (name, category); an empty category searches the whole browser."""
    idx = track_count
    reqs: List[Dict[str, Any]] = [{"op": "track.create_midi", "args": {}},
                                  {"op": "track.set_properties", "args": {"track_index": idx, "name": name}}]
    if instrument is not None:
        load: Dict[str, Any] = {"track_index": idx, "name": instrument[0]}
        if instrument[1]:
            load["category"] = instrument[1]
        reqs.append({"op": "device.load", "args": load})
    for i, clip in enumerate(clips):
        slot = int(clip.get("slot", i))
        reqs.append({"op": "clip.create_with_notes", "args": {"track_index": idx, "clip_index": slot,
                                                              "length": float(clip["length"]), "notes": list(clip["notes"]),
                                                              "name": str(clip.get("name", "Example"))}})
    return reqs


__all__ = ["CreateError", "FOCUSES", "TRANSITIONS", "exercise", "explain_library_pattern", "explain_notes", "improve_groove",
           "new_track_requests", "progression_lesson", "transition_lesson"]
