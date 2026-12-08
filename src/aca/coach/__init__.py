"""Music Coach: lessons adapted to the producer's level, and answers grounded in the open project.

The coach reads a ProjectContext (session metadata and MIDI notes). It never hears the project:
every answer separates what it read (evidence), what only listening or audio analysis could
confirm (needs_audio), and general advice (suggestions).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence

from aca.analysis import music
from aca.analysis.context import ProjectContext, Track
from aca.contracts.coach import Automation, CoachAnswer, Consideration, Evidence, Level

LESSONS_PATH = Path(__file__).resolve().parent.parent / "data" / "coach" / "lessons.json"
LEVELS: tuple[Level, ...] = ("beginner", "intermediate", "advanced")
LIMITS = ("Based on the session's metadata and MIDI notes, not on its sound: I can't hear the project. Anything about "
          "tone, loudness or masking is a lead to check by ear, not a conclusion.")
_EQ = ("eq eight", "eq three", "channel eq", "eq")
_COMP = ("compressor", "glue compressor", "multiband dynamics", "limiter")
_REVERB = ("reverb", "hybrid reverb", "convolution")
_SAT = ("saturator", "roar", "overdrive", "drum buss", "pedal", "amp", "redux")


class CoachError(ValueError):
    pass


EXPLANATIONS_PATH = Path(__file__).resolve().parent.parent / "data" / "explanations.json"


def concepts() -> Dict[str, str]:
    """Short explanations of Live concepts (scenes, sends, warping, ...)."""
    data: Dict[str, str] = json.loads(EXPLANATIONS_PATH.read_text(encoding="utf-8"))
    return {k: v for k, v in data.items() if not k.startswith("_")}


def explain_concept(topic: str) -> Optional[Dict[str, str]]:
    key = topic.strip().lower()
    known = concepts()
    hit = next((k for k in known if k == key or key in k or k in key), None)
    return {"topic": hit, "explanation": known[hit]} if hit else None


def lessons() -> List[Dict[str, Any]]:
    return list(json.loads(LESSONS_PATH.read_text(encoding="utf-8"))["lessons"])


def _words(text: str) -> List[str]:
    return re.findall(r"[a-záéíóúñ0-9']+", text.lower())


def find_lesson(topic: str) -> Optional[Dict[str, Any]]:
    """By id, title or keywords (best keyword overlap wins)."""
    key = topic.strip().lower().replace(" ", "_")
    all_ = lessons()
    for item in all_:
        if item["id"] == key or item["title"].lower() == topic.strip().lower():
            return item
    words = set(_words(topic))
    vocabs = [set(item["words"]) | set(_words(item["title"])) for item in all_]
    df: Dict[str, int] = {}
    for v in vocabs:
        for w in v:
            df[w] = df.get(w, 0) + 1
    scored: List[tuple[float, int, Dict[str, Any]]] = []
    for i, item in enumerate(all_):
        stems = {w for w in vocabs[i] if len(w) > 4}
        hits = [w for w in vocabs[i] if w in words] + [s for s in stems if any(x.startswith(s[:6]) and x not in vocabs[i]
                                                                                for x in words if len(x) > 4)]
        phrase_hits = sum(1 for w in item["words"] if " " in w and w in topic.lower())
        score = sum(1.0 / df[w] for w in hits) + 2 * phrase_hits
        if score:
            scored.append((-score, i, item))
    return sorted(scored, key=lambda s: (s[0], s[1]))[0][2] if scored else None


def list_lessons(level: Optional[str] = None) -> List[Dict[str, Any]]:
    return [{"id": x["id"], "level": x["level"], "title": x["title"]} for x in lessons()
            if level is None or x["level"] == level]


def teach(topic: str, level: Level, ctx: Optional[ProjectContext] = None) -> Dict[str, Any]:
    """A lesson adapted to the producer: prerequisites when it is above their level, a recap when below,
    and references to their own project when one is open."""
    item = find_lesson(topic)
    if item is None:
        raise CoachError("No lesson about '%s' yet. Topics: %s" % (topic, ", ".join(x["id"] for x in lessons())))
    rank = LEVELS.index(level)
    lesson_rank = LEVELS.index(item["level"])
    out: Dict[str, Any] = {"id": item["id"], "title": item["title"], "lesson_level": item["level"], "for_level": level,
                           "summary": item["summary"], "steps": list(item["steps"]), "example": item["example"],
                           "see_also": item["see_also"]}
    if lesson_rank > rank:
        prereq = [x["id"] for x in lessons() if x["id"] in item["see_also"] and LEVELS.index(x["level"]) <= rank]
        out["note"] = ("This is %s material. It helps to know %s first." % (item["level"], ", ".join(prereq))
                       if prereq else "This is %s material; take it one step at a time." % item["level"])
        out["prerequisites"] = prereq
        out["steps"] = out["steps"][:3]
    elif lesson_rank < rank:
        out["note"] = "A %s topic, so here is the short version." % item["level"]
        out["summary"] = item.get("recap") or item["summary"].split(". ")[0] + "."
        out["steps"] = out["steps"][:2]
        deeper = [x["id"] for x in lessons() if item["id"] in x["see_also"] and LEVELS.index(x["level"]) > lesson_rank]
        out["go_further"] = deeper
    if item.get("try_in_live"):
        out["try_in_live"] = item["try_in_live"]
    if ctx is not None:
        out["in_your_project"] = _project_hooks(item, ctx)
    return out


def _project_hooks(item: Dict[str, Any], ctx: ProjectContext) -> List[str]:
    hooks: List[str] = []
    topic = item["id"]
    if topic in ("drum_programming", "groove_development", "bass_drum_interaction"):
        for t in ctx.by_role("drums")[:2]:
            notes = [n for c in t.clips.values() for n in c.notes]
            if notes:
                f = music.rhythm_facts(notes, ctx.bar_beats, sum(c.length for c in t.clips.values()) or ctx.bar_beats)
                hooks.append("'%s' has %s notes per bar, velocities %d-%d, %d ghost note(s)" % (
                    t.name, f["notes_per_bar"], f["velocity_min"], f["velocity_max"], f["ghost_notes"]))
    if topic in ("chord_progressions", "harmonic_development", "music_theory_basics"):
        from aca.analysis.doctor import facts
        fx = facts(ctx)
        key = fx["key_estimate"]
        if key:
            hooks.append("Your MIDI parts point to %s %s (%s confidence)" % (key["root"], key["scale"], key["confidence"]))
        for label, chords in list(fx["progressions"].items())[:2]:
            hooks.append("%s plays %s" % (label, " ".join(c or "-" for c in chords)))
    if topic in ("clips_tracks", "ableton_basics", "song_structure"):
        named = [t.name for t in ctx.tracks if not t.is_default_name]
        hooks.append("Your set has %d tracks (%d named) and %d scenes with clips" % (
            len(ctx.tracks), len(named), len(ctx.used_scenes())))
    if topic in ("mixing_basics", "mixing_techniques", "effects_chains", "instruments_effects"):
        for t in ctx.tracks[:12]:
            if t.devices:
                hooks.append("'%s': %s" % (t.name, " > ".join(d["name"] for d in t.devices)))
    return hooks[:6]


# ── contextual guidance ──────────────────────────────────────────────────

@dataclass
class Symptom:
    id: str
    words: Sequence[str]
    understood_as: str
    roles: Sequence[str]
    lesson: str
    needs_audio: Sequence[str]
    suggestions: Dict[str, List[str]]
    checks: List[Callable[[ProjectContext, Optional[Track], "Symptom"], List[Consideration]]] = field(default_factory=lambda: [])


def _dev(t: Track, names: Sequence[str]) -> List[str]:
    return [d["name"] for d in t.devices if any(n == str(d["name"]).lower() or n in str(d["name"]).lower() for n in names)]


def _notes(t: Track) -> List[Dict[str, Any]]:
    return [n for c in t.clips.values() for n in c.notes]


def check_identity(ctx: ProjectContext, t: Optional[Track], s: Symptom) -> List[Consideration]:
    if t is None:
        roles = ", ".join(s.roles) or "any"
        return [Consideration(topic="track", observation="I could not tell which track you mean (looked for: %s)" % roles,
                              evidence=[Evidence(kind="session_metadata", detail="track names and devices",
                                                 source="tracks[*].name")], nature="technical_fact")]
    inst = next((d["name"] for d in t.devices if d.get("type") in ("instrument", "instrument_rack", "drum_machine")), None)
    return [Consideration(
        topic="track", observation="'%s' (track %d, %s, role guessed from %s): instrument %s; chain: %s" % (
            t.name, t.index + 1, t.kind, t.role_source or "nothing", inst or "none",
            " > ".join(d["name"] for d in t.devices) or "empty"),
        evidence=[Evidence(kind="session_metadata", detail="name, kind and devices", source="tracks[%d]" % t.index)],
        nature="technical_fact")]


def check_processing(ctx: ProjectContext, t: Optional[Track], s: Symptom) -> List[Consideration]:
    if t is None:
        return []
    out: List[Consideration] = []
    ev = [Evidence(kind="session_metadata", detail="device names", source="tracks[%d].devices" % t.index)]
    eq, comp, rev, sat = _dev(t, _EQ), _dev(t, _COMP), _dev(t, _REVERB), _dev(t, _SAT)
    out.append(Consideration(topic="processing", observation="EQ on the track: %s; compression: %s" % (
        ", ".join(eq) or "none", ", ".join(comp) or "none"), evidence=ev, nature="technical_fact"))
    if rev and t.role in ("bass", "drums"):
        out.append(Consideration(topic="processing", observation="%s sits directly on the %s track; reverb on low parts "
                                 "often adds low-frequency wash (worth checking by ear)" % (", ".join(rev), t.role),
                                 evidence=ev, nature="musical_observation"))
    if sat:
        out.append(Consideration(topic="processing", observation="Saturation or drive on the track (%s) adds harmonics "
                                 "and can thicken or harshen it" % ", ".join(sat), evidence=ev, nature="musical_observation"))
    return out


def check_register(ctx: ProjectContext, t: Optional[Track], s: Symptom) -> List[Consideration]:
    if t is None:
        return []
    notes = _notes(t)
    rng = music.pitch_range(notes)
    if rng is None:
        return [Consideration(topic="register", observation="No MIDI notes to read on '%s' (audio clips are not analyzed)" % t.name,
                              evidence=[Evidence(kind="session_metadata", detail="no MIDI notes", source="tracks[%d].clips" % t.index)],
                              nature="technical_fact")]
    out = [Consideration(topic="register", observation="'%s' plays %s to %s" % (t.name, music.note_name(rng[0]), music.note_name(rng[1])),
                         evidence=[Evidence(kind="midi_content", detail="%d notes" % len(notes), source="tracks[%d].clips" % t.index)],
                         nature="technical_fact")]
    overlapping = 0
    by_clip = [sorted(c.notes, key=lambda n: float(n["start_time"])) for c in t.clips.values()]
    for clip_notes in by_clip:
        for a, b in zip(clip_notes, clip_notes[1:]):
            if float(a["start_time"]) + float(a["duration"]) > float(b["start_time"]) + 0.01 and a["pitch"] != b["pitch"]:
                overlapping += 1
    if overlapping and t.role == "bass":
        out.append(Consideration(topic="register", observation="%d bass note(s) ring into the next one; overlapping low notes "
                                 "blur together" % overlapping,
                                 evidence=[Evidence(kind="midi_content", detail="note end after the next note's start",
                                                    source="tracks[%d].clips" % t.index)], nature="musical_observation"))
    return out


def check_low_overlap(ctx: ProjectContext, t: Optional[Track], s: Symptom) -> List[Consideration]:
    """Other parts playing in the same low register at the same time: a MIDI fact, not a masking measurement."""
    if t is None:
        return []
    mine = music.pitch_range(_notes(t))
    if mine is None:
        return []
    lo, hi = mine[0], min(mine[1], 64)
    crowd: List[str] = []
    for other in ctx.tracks:
        if other is t or other.role == "drums" or other.kind != "midi":
            continue
        shared = [s_ for s_ in t.clips if s_ in other.clips]
        low = [n for s_ in shared for n in other.clips[s_].notes if lo <= int(n["pitch"]) <= hi]
        if low:
            crowd.append("%s (%d notes in %s-%s)" % (other.name, len(low), music.note_name(lo), music.note_name(hi)))
    if not crowd:
        return [Consideration(topic="overlap", observation="No other MIDI part plays in %s's register in the same scenes" % t.name,
                              evidence=[Evidence(kind="midi_content", detail="pitch ranges per scene", source="clips[*].notes")],
                              nature="technical_fact")]
    return [Consideration(topic="overlap", observation="These parts play in the same register as '%s' in the same scenes: %s. "
                          "Shared register is where parts can crowd each other; whether they do is an audio question." % (
                              t.name, "; ".join(crowd[:5])),
                          evidence=[Evidence(kind="midi_content", detail="note pitches in shared scenes", source="clips[*].notes")],
                          nature="musical_observation")]


def check_density(ctx: ProjectContext, t: Optional[Track], s: Symptom) -> List[Consideration]:
    scenes = ctx.used_scenes()
    if not scenes:
        return []
    counts = {sc + 1: len(ctx.scene_tracks(sc)) for sc in scenes}
    return [Consideration(topic="arrangement", observation="Parts playing per scene: %s" % counts,
                          evidence=[Evidence(kind="session_metadata", detail="clips per scene", source="clip_slots")],
                          nature="technical_fact")]


def check_groove(ctx: ProjectContext, t: Optional[Track], s: Symptom) -> List[Consideration]:
    if t is None:
        return []
    notes = _notes(t)
    if not notes:
        return []
    f = music.rhythm_facts(notes, ctx.bar_beats, sum(c.length for c in t.clips.values()) or ctx.bar_beats)
    out = [Consideration(topic="groove", observation="'%s': %s notes per bar, %d%% on the 16th grid, velocities %d-%d, "
                         "%d ghost note(s)" % (t.name, f["notes_per_bar"], round(f["on_16th_grid"] * 100), f["velocity_min"],
                                               f["velocity_max"], f["ghost_notes"]),
                         evidence=[Evidence(kind="midi_content", detail="note starts and velocities", source="tracks[%d].clips" % t.index)],
                         nature="technical_fact")]
    if f["velocity_spread"] < 10:
        out.append(Consideration(topic="groove", observation="Every note has about the same velocity; even dynamics are a "
                                 "common reason a part feels mechanical", evidence=out[0].evidence, nature="musical_observation"))
    if f["on_16th_grid"] > 0.98 and f["notes"] > 8:
        out.append(Consideration(topic="groove", observation="All notes sit exactly on the grid (no swing or timing feel)",
                                 evidence=out[0].evidence, nature="musical_observation"))
    return out


def check_repetition(ctx: ProjectContext, t: Optional[Track], s: Symptom) -> List[Consideration]:
    from aca.analysis.doctor import arrangement
    recs = [r for r in arrangement(ctx) if r.id in ("arr.identical_scenes", "arr.static_part", "arr.flat_density", "arr.no_release")]
    return [Consideration(topic="arrangement", observation=r.finding, evidence=r.evidence, nature=r.nature) for r in recs] or [
        Consideration(topic="arrangement", observation="Scenes differ in their MIDI content and parts",
                      evidence=[Evidence(kind="midi_content", detail="clip contents per scene", source="clip_slots")],
                      nature="technical_fact")]


def check_key(ctx: ProjectContext, t: Optional[Track], s: Symptom) -> List[Consideration]:
    from aca.analysis.doctor import harmonic_notes
    key = music.estimate_key(harmonic_notes(ctx))
    if key is None:
        return [Consideration(topic="key", observation="Too few MIDI notes to estimate a key",
                              evidence=[Evidence(kind="midi_content", detail="non-drum notes", source="clips[*].notes")],
                              nature="technical_fact")]
    out = [Consideration(topic="key", observation=("The MIDI parts center on %s; major or minor is unclear (no third is "
                                                   "played)" % key["root"]) if key.get("mode_unclear") else
                         "The MIDI parts point to %s %s (%s confidence, next: %s)" % (
        key["root"], key["scale"], key["confidence"], key["runner_up"]),
        evidence=[Evidence(kind="midi_content", detail="pitch-class durations", source="clips[*].notes")], nature="musical_observation")]
    for other in ctx.tracks:
        if other.role in ("drums", "fx") or other.kind != "midi" or not other.clips:
            continue
        share = music.outside_key(_notes(other), key["pc"], key["scale"])
        if share > 0.2:
            out.append(Consideration(topic="key", observation="'%s' has %d%% of its note time outside that key" % (other.name, round(share * 100)),
                                     evidence=[Evidence(kind="midi_content", detail="note pitches", source="tracks[%d].clips" % other.index)],
                                     nature="musical_observation"))
    return out


def check_tech(ctx: ProjectContext, t: Optional[Track], s: Symptom) -> List[Consideration]:
    from aca.analysis.doctor import technical
    recs = [r for r in technical(ctx) if r.id in ("tech.many_heavy_devices", "tech.long_chain")]
    out = [Consideration(topic="technical", observation=r.finding, evidence=r.evidence, nature=r.nature) for r in recs]
    total = sum(len(x.devices) for x in ctx.tracks)
    out.append(Consideration(topic="technical", observation="%d devices on %d tracks; CPU load itself is not readable" % (total, len(ctx.tracks)),
                             evidence=[Evidence(kind="session_metadata", detail="device counts", source="tracks[*].devices")],
                             nature="technical_fact"))
    return out


_LISTEN = "listening (or a future audio analyzer)"
SYMPTOMS: List[Symptom] = [
    Symptom("muddy", ("muddy", "mud", "boomy", "boxy", "murky", "blurry", "barroso", "embarrad", "turbi", "bola", "sucio", "sucia"),
            "a low end or low-mids that sound unclear", ("bass",), "bass_drum_interaction",
            ["whether the low-mids (roughly 150-400 Hz) are actually crowded", "whether the kick and bass mask each other",
             "how much low end reverb or other parts add"],
            {"beginner": ["Turn the bass down a little and listen again: too loud often reads as muddy.",
                          "Make sure only the kick and bass play the lowest notes; move other parts up an octave.",
                          "Remove reverb from the bass track if there is any."],
             "intermediate": ["High-pass every part that doesn't need low end (keys, pads, vocals, hats).",
                              "Cut a little around 200-300 Hz on the bass or the parts that share its register, and listen.",
                              "Shorten bass notes that ring into the next kick, or sidechain the bass to the kick."],
             "advanced": ["Split the bass into a clean mono sub and a filtered upper layer and process them separately.",
                          "Use dynamic EQ or a sidechained low-mid cut keyed from the kick.",
                          "Check the low end in mono and against a reference at matched loudness."]},
            [check_identity, check_processing, check_register, check_low_overlap]),
    Symptom("harsh", ("harsh", "bright", "piercing", "sharp", "brittle", "shrill", "áspero", "estridente", "chillón"),
            "high frequencies that feel too strong", (), "mixing_techniques",
            ["which frequencies are harsh (often 2-5 kHz)", "whether saturation or distortion causes it"],
            {"beginner": ["Turn the bright part down first.", "Try a darker preset or close a filter a little."],
             "intermediate": ["Cut gently in the 2-5 kHz range on the harsh part, listening as you sweep.",
                              "Reduce drive on saturators.", "Soften hi-hat velocities."],
             "advanced": ["Use dynamic EQ on the harsh band so it only reduces when it peaks.",
                          "De-ess vocals and cymbals with a band-limited compressor."]},
            [check_identity, check_processing, check_register]),
    Symptom("thin", ("thin", "weak", "small", "flat sound", "lacks weight", "delgado", "débil", "pobre"),
            "a sound or mix without body", (), "sound_selection",
            ["how much low and low-mid energy the part has", "whether it is quiet or just thin"],
            {"beginner": ["Try another sound: the preset itself may be thin.", "Add a second part an octave lower."],
             "intermediate": ["Layer a supporting sound in a different register.", "Add gentle saturation for harmonics.",
                              "Check that a high-pass filter isn't set too high."],
             "advanced": ["Parallel saturation or compression for density.", "Widen the upper layer only; keep lows mono."]},
            [check_identity, check_processing, check_register]),
    Symptom("boring", ("boring", "repetitive", "same", "static", "loop", "stuck", "aburrido", "repetitivo", "monótono", "igual"),
            "an arrangement or loop that doesn't develop", (), "dynamic_arrangements",
            ["how it feels over time, which only listening can tell"],
            {"beginner": ["Take one part out in one section and bring it back in the next.",
                          "Add a drum fill at the end of every 8 bars."],
             "intermediate": ["Change the progression or the bass line in one section.", "Use automation (a filter, a send) to move a static loop.",
                              "Plan a breakdown before the biggest section."],
             "advanced": ["Sketch an energy curve and make each section serve it.", "Make each repeat different in one detail.",
                          "Introduce or remove an element every 8 bars."]},
            [check_repetition, check_density]),
    Symptom("stiff", ("stiff", "robotic", "mechanical", "no groove", "doesn't groove", "quantized", "rígido", "robótico", "sin groove"),
            "a groove that feels mechanical", ("drums",), "groove_development",
            ["the feel itself, which is judged by ear"],
            {"beginner": ["Make some notes softer and some louder.", "Add a few quiet hits between the main ones."],
             "intermediate": ["Shape velocities: accents on the beat, ghost notes between.", "Add swing to the 16ths (Groove Pool).",
                              "Let the bass play around the kick instead of always with it."],
             "advanced": ["Apply a groove template from a played performance.", "Push or pull single parts a few milliseconds.",
                          "Vary the pattern every 4 bars."]},
            [check_identity, check_groove]),
    Symptom("cluttered", ("cluttered", "busy", "too much", "crowded", "messy", "lleno", "saturado", "recargado", "caótico"),
            "too many parts competing", (), "sound_selection",
            ["which parts actually compete in sound"],
            {"beginner": ["Mute one part at a time: if you don't miss it, leave it out.", "Give each part its own octave."],
             "intermediate": ["Let parts take turns: when the lead plays, simplify the chords.", "High-pass and pan supporting parts."],
             "advanced": ["Arrange by frequency and rhythm slots: one part per register per moment.", "Automate parts in and out."]},
            [check_density, check_low_overlap]),
    Symptom("weak_drop", ("weak drop", "drop doesn't hit", "no impact", "no energy", "flat drop", "drop débil", "no pega", "sin energía"),
            "a big section that doesn't land", (), "arrangement_transitions",
            ["the loudness and impact difference between sections"],
            {"beginner": ["Remove the kick and bass for the bar before the drop.", "Make the section before the drop thinner."],
             "intermediate": ["Add a 4-8 bar build: rising snare density, a riser, a filter opening.",
                              "Leave a short silence before the downbeat.", "Add an impact or crash on the drop's first beat."],
             "advanced": ["Contrast in every dimension: register, width, density and loudness.",
                          "Automate a high-pass up through the build and snap it off on the drop."]},
            [check_density, check_repetition]),
    Symptom("vocals_buried", ("vocal buried", "can't hear the vocal", "vocals buried", "voice buried", "no se oye la voz", "voz enterrada"),
            "a vocal that doesn't sit on top", ("vocal",), "mixing_techniques",
            ["the vocal's actual level and tone against the music"],
            {"beginner": ["Turn the music down rather than the vocal up.", "Simplify the parts that play while the vocal sings."],
             "intermediate": ["Compress the vocal for steady level.", "Cut some 1-3 kHz from parts competing with the vocal."],
             "advanced": ["Sidechain a gentle midrange dip on the music bus from the vocal.", "Ride the vocal with automation."]},
            [check_identity, check_processing, check_density]),
    Symptom("out_of_key", ("out of tune", "wrong note", "wrong notes", "clash", "dissonant", "desafinado", "nota equivocada", "choca"),
            "notes that clash", (), "music_theory_basics",
            ["audio tracks and samples, whose pitch is not read"],
            {"beginner": ["Turn on Live's Scale setting in the clip to see the notes of the key.",
                          "Move the clashing notes to a neighbouring note of the key."],
             "intermediate": ["Check the bass note against the chord above it.", "Keep out-of-key notes short, as passing tones."],
             "advanced": ["Treat chromatic notes as tension resolving to chord tones.", "Retune samples to the key."]},
            [check_key]),
    Symptom("cpu", ("cpu", "crackle", "crackling", "glitch", "dropout", "lag", "slow", "audio dropouts", "se traba", "cortes", "chasquidos"),
            "performance problems", (), "production_workflows",
            ["actual CPU and disk load, which Live's API does not expose"],
            {"beginner": ["Raise the buffer size in Live's Audio settings.", "Close other apps."],
             "intermediate": ["Freeze finished tracks.", "Move per-track reverbs to one return."],
             "advanced": ["Resample heavy chains to audio.", "Check plugin oversampling and quality modes."]},
            [check_tech]),
    Symptom("loudness", ("too quiet", "too loud", "clipping", "distorted", "distortion", "loud enough", "muy bajo", "satura", "distorsiona"),
            "level problems", (), "mixing_basics",
            ["levels, peaks and loudness, which need audio metering"],
            {"beginner": ["Lower every track fader a little so the Master meter stays out of the red.",
                          "Don't use the Master fader to fix a loud mix; lower the tracks."],
             "intermediate": ["Gain stage with Utility so each track peaks well below 0 dB.", "Use a limiter only at the end."],
             "advanced": ["Measure integrated loudness on an export with a meter.", "Compare to a reference at matched loudness."]},
            [check_density]),
]


def match_symptom(question: str) -> Optional[Symptom]:
    q = question.lower()
    best: Optional[tuple[int, Symptom]] = None
    for s in SYMPTOMS:
        hits = sum(len(w) for w in s.words if w in q)
        if hits and (best is None or hits > best[0]):
            best = (hits, s)
    return best[1] if best else None


def target_track(question: str, ctx: ProjectContext, roles: Sequence[str]) -> Optional[Track]:
    q = question.lower()
    named = sorted((t for t in ctx.tracks if t.name.lower() in q and len(t.name) > 2), key=lambda t: -len(t.name))
    if named:
        return named[0]
    for role in ("bass", "drums", "vocal", "lead", "pad", "chords"):
        if role in q or {"bass": "bajo", "drums": "batería", "vocal": "voz", "lead": "melodía", "pad": "pad",
                         "chords": "acordes"}[role] in q:
            hits = [t for t in ctx.by_role(role) if t.clips] or ctx.by_role(role)
            if hits:
                return hits[0]
    for role in roles:
        hits = [t for t in ctx.by_role(role) if t.clips] or ctx.by_role(role)
        if hits:
            return hits[0]
    return None


def advise(question: str, ctx: Optional[ProjectContext], level: Level) -> CoachAnswer:
    if not question.strip():
        raise CoachError("Ask a question, for example 'my bass sounds muddy'")
    symptom = match_symptom(question)
    if symptom is None:
        item = find_lesson(question)
        if item is None:
            raise CoachError("I don't have guidance on that yet. Try a lesson topic: %s" % ", ".join(
                x["id"] for x in lessons()))
        taught = teach(item["id"], level, ctx)
        return CoachAnswer(question=question, level=level, understood_as="lesson: %s" % item["title"],
                           considerations=[Consideration(topic="project", observation=h, evidence=[Evidence(
                               kind="session_metadata", detail="open set", source="session")], nature="technical_fact")
                                           for h in taught.get("in_your_project", [])],
                           needs_audio=[], suggestions=taught["steps"], lesson=item["id"],
                           try_in_live=[Automation(**item["try_in_live"])] if item.get("try_in_live") else [], limits=LIMITS)
    considerations: List[Consideration] = [Consideration(
        topic="your words", observation="You describe %s" % symptom.understood_as,
        evidence=[Evidence(kind="producer_statement", detail=question.strip()[:200])], nature="musical_observation")]
    target: Optional[Track] = None
    if ctx is not None:
        target = target_track(question, ctx, symptom.roles)
        for check in symptom.checks:
            considerations += check(ctx, target, symptom)
    else:
        considerations.append(Consideration(topic="project", observation="No project is open to the assistant, so this is general advice",
                                            evidence=[Evidence(kind="general_knowledge", detail="no session read")],
                                            nature="technical_fact"))
    try_live: List[Automation] = []
    if symptom.id == "stiff" and target is not None and target.clips:
        try_live.append(Automation(tool="improve_groove", args={"track_index": target.index, "clip_index": min(target.clips),
                                                                "focus": "accents"},
                                   note="writes an improved copy into an empty slot, after your approval"))
    if symptom.id in ("boring", "weak_drop"):
        try_live.append(Automation(tool="teach_transition", args={"kind": "build", "create_in_live": True}))
    if symptom.id in ("boring", "cluttered", "weak_drop", "cpu"):
        try_live.append(Automation(tool="diagnose_project", args={"areas": ["arrangement" if symptom.id != "cpu" else "technical"]}))
    return CoachAnswer(question=question, level=level, understood_as=symptom.understood_as, considerations=considerations,
                       needs_audio=["%s: needs %s" % (n, _LISTEN) for n in symptom.needs_audio],
                       suggestions=list(symptom.suggestions[level]), try_in_live=try_live, lesson=symptom.lesson, limits=LIMITS)


__all__ = ["CoachError", "LEVELS", "LIMITS", "SYMPTOMS", "advise", "find_lesson", "list_lessons", "lessons",
           "match_symptom", "teach"]
