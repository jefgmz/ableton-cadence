"""Production Plan Generator: CreativeIntent -> ProductionPlan -> DAW-neutral build spec.

Three separate layers, so musical intent never mixes with DAW instructions:
  1. intent (what the producer asked for; aca.intent)
  2. ProductionPlan (musical decisions: style, key, harmony, form, parts, explanations,
     validation; contracts.music)
  3. build spec (a template spec the template engine turns into verified Live operations)

Deterministic: the same intent and seed give the same plan. A seed is derived from the text
when none is given, so retrying the same words reproduces the result.
"""

from __future__ import annotations

from dataclasses import replace

import re
import zlib
from typing import Any, Dict, List, Optional, Sequence, Tuple

from aca.arrange import arrange
from aca.compose import (ROLE_RANGES, Context, PartSpec, choose_key, choose_progression, choose_tempo, ensemble,
                         generate_part, make_context)
from aca.contracts.music import (CreativeIntent, KeySpec, DeviceRequirement, Explanation, MidiPattern, ProductionPlan,
                                 SectionPlan, TrackPlan)
from aca.intent import INSTRUMENTS, interpret
from aca.styles import Profile, StyleLibrary, blend, library
from aca.theory.core import NOTE_NAMES, chord_from_numeral, spell
from aca.theory.harmony import explain_progression
from aca.validation import validate_plan

ROLE_ORDER = ["drums", "percussion", "bass", "chords", "keys", "pad", "lead", "arp", "fx"]
TRACK_NAMES = {"drums": "Drums", "percussion": "Percussion", "bass": "Bass", "chords": "Chords", "keys": "Keys",
               "pad": "Pad", "lead": "Lead", "arp": "Arp", "fx": "FX"}
OUTPUT_ROLES: Dict[str, List[str]] = {
    "drums": ["drums", "percussion"], "bass": ["bass"], "chords": ["chords", "keys"], "melody": ["lead"],
    "arpeggio": ["arp"], "pad": ["pad"],
}
# instrument words -> preferred native sounds when the style has none for that role
WORD_SOUNDS: Dict[str, List[str]] = {
    "rhodes": ["E-Piano Rhodish", "E-Piano MKI Mellow", "Electric"], "piano": ["Grand Piano"],
    "organ": ["Organ Soft", "Organ Basic", "Organ Percussive"], "clav": ["Clav Clean"],
    "808": ["Sub 808 Bass", "808 Pure"], "strings": ["Strings Basis Pad", "Orchestral Sweep Pad"],
    "flute": ["Air Flute Magnus"], "horns": ["Basic Silk Horns"], "brass": ["Basic Silk Horns"], "guitar": ["Clean Basic Guitar"],
    "plucks": ["Basic Pluck Arp"], "pluck": ["Basic Pluck Arp"], "upright bass": ["Upright Bass"],
}
# An instrument word can also say how the part is played, depending on the style family.
WORD_STYLES: Dict[str, Dict[str, str]] = {
    "organ": {"reggae": "bubble", "dancehall": "bubble", "*": "sustained"},
    "rhodes": {"*": "broken"}, "e-piano": {"*": "broken"}, "epiano": {"*": "broken"},
    "guitar": {"reggae": "skank", "dancehall": "skank"},
    "clav": {"*": "stabs"}, "piano": {"*": "broken"},
}
WORD_ALIASES = {"organo": "organ", "guitarra": "guitar", "vientos": "horns", "metales": "brass", "flauta": "flute",
                "teclado": "keys", "e-piano": "rhodes", "epiano": "rhodes"}
WORD_NAMES = {"organo": "Organ", "guitarra": "Guitar", "epiano": "E-Piano", "e-piano": "E-Piano", "808": "808"}
NATIVE_FLOOR = {"drums": ["808 Core Kit", "909 Core Kit", "Drum Rack"],
                "percussion": ["Percussion Core Kit", "Drum Rack"], "bass": ["Operator", "Analog"],
                "chords": ["Electric", "Analog"], "keys": ["Electric", "Grand Piano"], "pad": ["Wavetable", "Analog"],
                "lead": ["Analog", "Wavetable"], "arp": ["Wavetable", "Operator"], "fx": ["Wavetable"]}
ROLE_EFFECTS: Dict[str, List[Tuple[str, List[str]]]] = {
    "drums": [("audio_effect", ["Drum Buss", "Glue Compressor"])], "bass": [("audio_effect", ["Saturator"])],
    "chords": [("audio_effect", ["Auto Filter"])], "pad": [("audio_effect", ["Auto Filter"])],
    "lead": [("audio_effect", ["Echo", "Delay"])], "arp": [("audio_effect", ["Echo", "Delay"])],
}
SENDS = {"chords": {"Reverb": 0.2, "Delay": 0.12}, "keys": {"Reverb": 0.22}, "pad": {"Reverb": 0.4},
         "lead": {"Reverb": 0.18, "Delay": 0.22}, "arp": {"Reverb": 0.2, "Delay": 0.25}, "percussion": {"Reverb": 0.08}}
VOLUMES = {"drums": 0.82, "percussion": 0.62, "bass": 0.78, "chords": 0.64, "keys": 0.64, "pad": 0.52, "lead": 0.66,
           "arp": 0.56, "fx": 0.5}
MAX_CLIP_BARS = 8                     # longer sections loop their clip in Session View


def derive_seed(intent: CreativeIntent) -> int:
    if intent.seed is not None:
        return int(intent.seed)
    return zlib.crc32((intent.text or intent.genre or "aca").lower().encode("utf-8")) % 100000


def _chord_name(numeral: str, key: KeySpec, extensions: str) -> str:
    """The chord as it will sound: with the diatonic 7th (and 9th) the context adds."""
    from aca.analysis.music import name_chord
    from aca.compose import _extend  # pyright: ignore[reportPrivateUsage]
    info = chord_from_numeral(numeral, key.root, key.scale)
    base = NOTE_NAMES[info["root"] % 12] + _quality(numeral)
    if extensions == "triads":
        return base
    pitches = _extend(list(info["pitches"]), key, extensions)
    named = name_chord({p % 12: 1.0 for p in pitches}, info["root"] % 12)
    return named[0] if named and named[1] == info["root"] % 12 else base


def resolve_profile(intent: CreativeIntent, styles: StyleLibrary) -> Tuple[Profile, List[str]]:
    notes: List[str] = []
    if intent.genre:
        profile = styles.resolve(intent.genre, intent.subgenre)
    else:
        profile = styles.resolve("electronic")
        notes.append("Style defaulted to Electronic")
    for secondary in intent.secondary_genres:
        fam, _, sub = secondary.partition("/")
        try:
            other = styles.resolve(fam, sub or None)
        except KeyError:
            notes.append("Secondary style '%s' not found and ignored" % secondary)
            continue
        text = (intent.text or "").lower()
        if intent.subgenre and "fusion" in intent.subgenre:
            text = text.replace("fusion", "")              # "reggae fusion" names the subgenre, it doesn't ask for a 50/50 blend
        weight = 0.5 if re.search(r"meets|fusion|hybrid|h[ií]brid|mezcla|mix|x |\+|con |with", text) else 0.35
        profile = blend(profile, other, weight)
        notes.append("Hybrid: %s keeps its groove, %s colors harmony and instruments (weight %.2f)" % (
            profile["hybrid_of"][0], other["id"], weight))
    return profile, notes


def choose_roles(profile: Profile, intent: CreativeIntent) -> List[str]:
    roles = [r for r in ROLE_ORDER if r in profile["roles"]]
    text = " " + " ".join(intent.instrumentation).lower() + " "
    for role, words in INSTRUMENTS.items():
        if role not in roles and any(re.search(r"(?<![a-z0-9])%s(?![a-z0-9])" % re.escape(w), text) for w in words):
            roles.append(role)
    if intent.output in OUTPUT_ROLES:
        wanted = OUTPUT_ROLES[intent.output]
        roles = [r for r in roles if r in wanted] or wanted[:1]
    roles = [r for r in roles if r not in intent.exclude]
    if intent.complexity == "simple" or (intent.level == "beginner" and intent.output in (None, "loop")):
        essentials = ["drums", "bass", "chords", "keys", "lead"]
        kept = [r for r in roles if r in essentials]
        harmony = [r for r in kept if r in ("chords", "keys")]
        if len(harmony) > 1:
            kept.remove(harmony[1])
        roles = kept or roles
    if intent.percussion == "rich" and "percussion" not in roles and intent.output in (None, "loop", "song", "section", "drums"):
        roles.append("percussion")
    if intent.percussion == "minimal":
        roles = [r for r in roles if r != "percussion"]
    asked_lead = any(w in INSTRUMENTS["lead"] for w in intent.instrumentation)
    if "bass" in intent.emphasis and not asked_lead and intent.output != "melody":
        roles = [r for r in roles if r != "lead"]      # the bass carries the melody: no second lead competing
    return sorted(dict.fromkeys(roles), key=ROLE_ORDER.index)


# Extra layers when more percussion is asked for and the style has none of its own: a hand-drum pulse, a repeater
# answering it, a shaker and a tambourine on the backbeat (written in the spirit of nyabinghi and roots percussion).
RICH_PERCUSSION: List[Dict[str, Any]] = [
    {"voice": "conga_low", "steps": "x.......x......."},
    {"voice": "bongo_high", "steps": "..x...x.x.x...x."},
    {"voice": "conga_open", "steps": "......x.......x."},
    {"voice": "shaker", "steps": "xoxoxoxoxoxoxoxo"},
    {"voice": "tambourine", "steps": "....x.......x..."},
]


def _family(profile: Profile) -> str:
    return str(profile["id"]).split("/")[0].split("+")[0]


def choose_parts(profile: Profile, intent: CreativeIntent, roles: Sequence[str]) -> List[Tuple[str, Optional[str], str]]:
    """(role, instrument word, track name) for every track. Two instruments named for one role (\"rhodes and
    organ\") get a track each instead of the second one being dropped."""
    words = [w.lower() for w in intent.instrumentation]
    parts: List[Tuple[str, Optional[str], str]] = []
    for role in roles:
        named = [WORD_ALIASES.get(w, w) for w in words if w in INSTRUMENTS.get(role, [])]
        named = list(dict.fromkeys(w for w in named if w in WORD_SOUNDS or w in WORD_STYLES))
        if len(named) <= 1:
            parts.append((role, named[0] if named else None, TRACK_NAMES[role]))
            continue
        for w in named:
            parts.append((role, w, WORD_NAMES.get(w, w.title())))
    return parts


def _word_style(word: Optional[str], profile: Profile) -> Optional[str]:
    if not word or word not in WORD_STYLES:
        return None
    styles = WORD_STYLES[word]
    return styles.get(_family(profile), styles.get("*"))


def _style_priority(word: Optional[str], profile: Profile) -> int:
    """2: the words ask for this genre's own way of playing (organ in reggae: the bubble); 1: the style's
    default; 0: a generic habit of the instrument (Rhodes: broken chords)."""
    if word and word in WORD_STYLES:
        return 2 if _family(profile) in WORD_STYLES[word] else 0
    return 1


def _device(role: str, profile: Profile, intent: CreativeIntent, word: Optional[str] = None) -> DeviceRequirement:
    spec: Dict[str, Any] = profile["roles"].get(role, {})
    preferred: List[str] = []
    words = [word] if word else [WORD_ALIASES.get(w, w) for w in intent.instrumentation]
    for w in words:
        role_words = INSTRUMENTS.get(role, [])
        if (w in role_words or any(WORD_ALIASES.get(r) == w for r in role_words)) and w in WORD_SOUNDS:
            preferred += WORD_SOUNDS[w]
    preferred += [s for s in spec.get("sound", []) if s not in preferred]
    preferred += [s for s in NATIVE_FLOOR.get(role, []) if s not in preferred]
    kind = "drum_kit" if role in ("drums", "percussion") else "instrument"
    if kind == "drum_kit" and "Drum Rack" in preferred:
        # An empty Drum Rack makes no sound: it is the last resort, after every kit that has sounds in it.
        preferred = [p for p in preferred if p != "Drum Rack"] + ["Drum Rack"]
    return DeviceRequirement(role=role, kind=kind, character=list(intent.mood), preferred=preferred)


def _effects(role: str) -> List[DeviceRequirement]:
    return [DeviceRequirement(role=role, kind="audio_effect", preferred=names) for _, names in ROLE_EFFECTS.get(role, [])]


def _energy_bias(energy: Optional[str]) -> float:
    return {"low": -0.15, "high": 0.1}.get(energy or "", 0.0)


def _pattern_seed(base: int, role: str, section: SectionPlan, track: str = "") -> int:
    varied = "variation" in section.notes
    own = "" if track in ("", TRACK_NAMES.get(role, "")) else track
    return (base + zlib.crc32((role + own + section.kind + (section.name if varied else "")).encode())) % 1000003


def plan_from_intent(intent: CreativeIntent, styles: Optional[StyleLibrary] = None,
                     assumptions: Sequence[str] = ()) -> Tuple[ProductionPlan, Profile, Context]:
    lib = styles or library()
    seed = derive_seed(intent)
    profile, style_notes = resolve_profile(intent, lib)
    made: List[str] = list(assumptions) + style_notes
    tempo = choose_tempo(profile, intent.energy, intent.tempo_bpm)
    key = choose_key(profile, intent.mood, intent.key, seed)
    if intent.key is None:
        made.append("Key %s %s chosen from the style's scales%s" % (key.root, key.scale.replace("_", " "),
                                                                    " and the mood" if intent.mood else ""))
    if intent.tempo_bpm is None:
        made.append("Tempo %g BPM from the style's range %s" % (tempo, profile["tempo"]["range"]))
    meter = intent.time_signature or (int(profile["meter"][0]), int(profile["meter"][1]))
    numerals = choose_progression(profile, key, seed)
    complexity = intent.complexity or ("simple" if intent.level == "beginner" else "moderate")
    ctx = make_context(profile, key, numerals, seed, complexity=complexity, meter=meter, rhythm_words=intent.rhythm)
    if intent.extensions:                                  # the producer's words win over the style's default
        ctx = replace(ctx, extensions=intent.extensions)
    roles = choose_roles(profile, intent)
    ctx = replace(ctx, roles=tuple(roles), emphasis=tuple(intent.emphasis), deep_bass=intent.deep_bass)
    if intent.percussion == "rich":
        have = {str(p["voice"]) for p in list(profile["rhythm"].get("percussion", [])) + list(ctx.rhythm.get("percussion", []))}
        extra = [p for p in RICH_PERCUSSION if p["voice"] not in have]
        ctx = replace(ctx, rhythm={**ctx.rhythm, "percussion": list(profile["rhythm"].get("percussion", [])) + extra})
    elif intent.percussion == "minimal":
        ctx = replace(ctx, rhythm={**ctx.rhythm, "percussion": [], "open_hat_offbeat": False})
    unit = int(profile["arrangement"].get("section_bars", 8))
    output = intent.output or "loop"
    kinds = [s.name for s in intent.sections] or None
    sections = arrange(str(profile["arrangement"]["form"]), roles, unit=min(unit, 16), output=output, kinds=kinds,
                       total_bars=intent.bars)
    bias = _energy_bias(intent.energy)
    sections = [s.model_copy(update={"energy": round(max(0.05, min(1.0, s.energy + bias)), 2)}) for s in sections]

    tracks: List[TrackPlan] = []
    has_perc_track = "percussion" in roles
    parts = choose_parts(profile, intent, roles)
    specs: List[PartSpec] = ensemble([(r, _word_style(w, profile), name) for r, w, name in parts], profile,
                                     priority=[_style_priority(w, profile) for _, w, _ in parts])
    for (role, word, _), part in zip(parts, specs):
        patterns: Dict[str, MidiPattern] = {}
        for i, section in enumerate(sections):
            if role not in section.roles:
                continue
            nxt = sections[i + 1] if i + 1 < len(sections) else None
            fill = role == "drums" and nxt is not None and nxt.energy - section.energy >= 0.2
            clip_bars = min(section.bars, MAX_CLIP_BARS)
            style = "melody" if role == "lead" and intent.output == "melody" else (part.style or None)
            patterns[section.name] = generate_part(role, profile, ctx, clip_bars, energy=section.energy,
                                                   seed=_pattern_seed(seed, role, section, part.name), fill=fill,
                                                   with_percussion_track=has_perc_track, style=style,
                                                   center=part.center, under_melody="lead" in section.roles)
        tracks.append(TrackPlan(name=part.name, role=role, instrument=_device(role, profile, intent, word),
                                effects=_effects(role), pitch_range=ROLE_RANGES[role], patterns=patterns))

    tracks = _lead_on_top(tracks, sections)
    chord_names = [spell(_chord_name(n, key, ctx.extensions), key.root, key.scale) for n in numerals]
    explanations = [
        Explanation(topic="style", text="%s: %s at %g BPM in %d/%d. Form: %s." % (
            profile["name"], ", ".join(profile["rhythm"].get("feel", [])) or "groove", tempo, meter[0], meter[1],
            str(profile["arrangement"]["form"]).replace("_", " "))),
        Explanation(topic="harmony", text="; ".join(explain_progression(numerals, key.root, key.scale))),
        Explanation(topic="groove", text="Kick %s, snare %s, hats %s, swing %.2f." % tuple(
            [str({**profile["rhythm"], **ctx.rhythm}.get(k)) for k in ("kick", "snare", "hats")] +
            [float({**profile["rhythm"], **ctx.rhythm}.get("swing", 0))])),
        Explanation(topic="arrangement", text=" → ".join("%s (%d bars, energy %.1f)" % (s.name, s.bars, s.energy)
                                                         for s in sections)),
    ]
    if intent.references:
        explanations.append(Explanation(topic="references", text=(
            "References (%s) were read as descriptive attributes only: no melody, lyric, chord sequence or "
            "recording from them is reproduced." % ", ".join(intent.references))))
    title = intent.text.strip()[:60] if intent.text else "%s idea" % profile["name"]
    plan = ProductionPlan(
        title=title, intent=intent, genre_profile=str(profile["id"]), tempo_bpm=tempo, time_signature=meter, key=key,
        progression=list(numerals), chord_names=chord_names, sections=sections, tracks=tracks,
        production_notes=list(profile.get("production", [])), explanations=explanations,
        constraints=["Session View: one scene per section, one clip per track and section",
                     "Clips longer than %d bars loop inside their section" % MAX_CLIP_BARS,
                     "Generated material is a draft until reviewed by ear"],
        assumptions=made)
    plan.validation = validate_plan(plan, profile, ctx)
    return plan, profile, ctx


def _lead_on_top(tracks: List[TrackPlan], sections: Sequence[SectionPlan]) -> List[TrackPlan]:
    """The melody sits above the harmony: where a lead's middle falls within three semitones of (or under)
    a harmony part's, the lead moves up an octave if it still fits its range. Arrangers do this first."""
    from statistics import median
    out: List[TrackPlan] = []
    for track in tracks:
        if track.role != "lead":
            out.append(track)
            continue
        patterns = dict(track.patterns)
        for section in sections:
            lead = patterns.get(section.name)
            if lead is None or not lead.notes:
                continue
            harmony = [t.patterns[section.name] for t in tracks if t.role in ("chords", "keys", "pad")
                       and section.name in t.patterns and t.patterns[section.name].notes]
            if not harmony:
                continue
            top = max(median(n.pitch for n in h.notes) for h in harmony)
            if median(n.pitch for n in lead.notes) - top < 3 and max(n.pitch for n in lead.notes) + 12 <= track.pitch_range[1]:
                patterns[section.name] = lead.model_copy(update={"notes": [n.model_copy(update={"pitch": n.pitch + 12})
                                                                           for n in lead.notes]})
        out.append(track.model_copy(update={"patterns": patterns}))
    return out


def _quality(numeral: str) -> str:
    core = re.sub(r"^[b#]?", "", numeral)
    suffix = ""
    if "°" in core or "dim" in core:
        suffix = "dim"
    elif core[:1].islower():
        suffix = "m"
    for ext in ("maj7", "m7", "7", "9", "6"):
        if core.endswith(ext):
            return (suffix if ext != "m7" else "m") + ext
    return suffix


def plan_from_text(text: str, styles: Optional[StyleLibrary] = None, seed: Optional[int] = None,
                   overrides: Optional[Dict[str, Any]] = None) -> Tuple[ProductionPlan, Profile, Context]:
    """Interpret words, apply structured overrides (they win), then plan."""
    lib = styles or library()
    result = interpret(text, lib, seed=seed)
    intent = result.intent
    assumptions = list(result.assumptions)
    if overrides:
        data = intent.model_dump()
        given = {k: v for k, v in overrides.items() if v is not None}
        data.update(given)
        intent = CreativeIntent.model_validate(data)
        stale = {"tempo_bpm": "No tempo given", "key": "No key given", "output": "No output type given"}
        assumptions = [a for a in assumptions if not any(k in given and a.startswith(p) for k, p in stale.items())]
    return plan_from_intent(intent, lib, assumptions=assumptions)


# ── DAW-neutral build spec ───────────────────────────────────────────────

def _volume(role: str, intent: CreativeIntent) -> float:
    """Mixer level per role; a part the producer wants in front comes up, the harmony steps back."""
    level = VOLUMES.get(role, 0.6)
    if "bass" in intent.emphasis:
        if role == "bass":
            return 0.9
        if role in ("chords", "keys", "pad", "lead", "arp"):
            return round(level * 0.88, 2)
    return level


def to_build_spec(plan: ProductionPlan, include_effects: bool = True) -> Dict[str, Any]:
    """A template-engine spec (notes parts per section), so the existing verified build path applies."""
    tracks: List[Dict[str, Any]] = []
    for i, track in enumerate(plan.tracks):
        by_section: Dict[str, Any] = {}
        for section in plan.sections:
            pattern = track.patterns.get(section.name)
            by_section[section.name] = None if pattern is None else {
                "notes": [n.model_dump() for n in pattern.notes], "length": pattern.length_beats}
        category = ["drums", "user_library", "packs"] if track.instrument.kind == "drum_kit" else [
            "sounds", "instruments", "user_library", "packs"]
        entry: Dict[str, Any] = {
            "name": track.name, "type": "midi", "color_index": 1 + i * 7 % 60,
            "instrument": {"category": category, "candidates": track.instrument.preferred},
            "mixer": {"volume": _volume(track.role, plan.intent)},
            "part": {"kind": "notes"}, "sections": by_section,
        }
        sends = SENDS.get(track.role)
        if sends:
            entry["mixer"]["sends"] = dict(sends)
        if include_effects and track.effects:
            entry["effects"] = [{"candidates": e.preferred} for e in track.effects]
        tracks.append(entry)
    return {
        "name": re.sub(r"[^a-z0-9]+", "_", plan.title.lower()).strip("_")[:40] or "idea",
        "description": "Generated from: %s" % (plan.intent.text or plan.genre_profile),
        "genre": plan.genre_profile, "tempo": plan.tempo_bpm, "time_signature": list(plan.time_signature),
        "key": plan.key.root, "scale": plan.key.scale, "seed": derive_seed(plan.intent),
        "sections": [{"name": s.name, "bars": s.bars} for s in plan.sections],
        "returns": [{"name": "Reverb", "effects": [{"name": "Reverb", "params": {"Dry/Wet": "100%"}}]},
                    {"name": "Delay", "effects": [{"candidates": ["Echo", "Delay"], "params": {"Dry/Wet": "100%"}}]}],
        "tracks": tracks,
    }


def summary(plan: ProductionPlan) -> Dict[str, Any]:
    """Compact plan view for a model or a person (no note lists)."""
    return {
        "title": plan.title, "style": plan.genre_profile, "tempo_bpm": plan.tempo_bpm,
        "time_signature": "%d/%d" % plan.time_signature, "key": "%s %s" % (spell(plan.key.root, plan.key.root, plan.key.scale), plan.key.scale.replace("_", " ")),
        "progression": plan.progression, "chords": plan.chord_names,
        "sections": [{"name": s.name, "bars": s.bars, "energy": s.energy, "roles": s.roles} for s in plan.sections],
        "tracks": [{"name": t.name, "role": t.role, "sound": t.instrument.preferred[:3],
                    "clips": {k: {"bars": v.bars, "notes": len(v.notes), "description": v.description}
                              for k, v in t.patterns.items()}} for t in plan.tracks],
        "explanations": [e.model_dump() for e in plan.explanations],
        "production_notes": plan.production_notes, "assumptions": plan.assumptions, "constraints": plan.constraints,
        "validation": {k: v for k, v in plan.validation.items() if k != "checks"} | {
            "issues": [c for c in plan.validation.get("checks", []) if c["status"] != "pass"][:12]},
    }
