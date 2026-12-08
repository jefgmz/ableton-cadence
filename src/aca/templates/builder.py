"""Universal template builder: adapt a template, preview it, compile it into build steps.

    customize(doc, options)            -> Concrete (what this producer gets: level, complexity,
                                          tracks, sections, variation scenes, devices, notes)
    preview(concrete, env, session)    -> Preview (structure, groups, tracks, tempo, key,
                                          devices and their resolution, missing dependencies,
                                          generated MIDI, sections, manual steps)
    build_spec(concrete, env, target)  -> a build spec for aca.templates.engine.plan_build, whose
                                          steps go through the verified operation engine

Targets: "new" (an empty set: tempo, key and meter are applied) and "add" (an existing set:
everything is appended after the producer's work, the set's tempo and key stay unless asked).
Partial builds (some groups, tracks or sections) are options. Nothing here touches Live.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Literal, Optional, Sequence, Tuple

from aca import patterns as pl
from aca.contracts.templates import (
    LEVEL_TIER, TIER_ORDER, ClipSpec, DeviceSpec, Level, RouteSpec, SectionSpec, TemplateDoc, TemplateOptions,
    Tier, TrackSpec,
)
from aca.devices.drum_map import DrumMap, fit, layout, voices_in
from aca.devices.resolver import DeviceResolution, Environment, catalog_entry, resolve
from aca.theory.core import chord_from_numeral, normalize_scale, note_to_pc

Target = Literal["new", "add"]
GROUP_COLORS = [69, 26, 13, 4, 44, 52, 17, 9]
_CATEGORIES = {"instrument": ["instruments", "sounds", "user_library", "packs", "plugins"],
               "drum_kit": ["drums", "user_library", "packs"],
               "audio_effect": ["audio_effects", "user_library", "packs", "plugins"],
               "midi_effect": ["midi_effects", "user_library", "packs"]}
_DEFAULT_TRACK = re.compile(r"^\d+[- ](MIDI|Audio)$", re.IGNORECASE)
_DEFAULT_RETURN = re.compile(r"^[A-L]-(Reverb|Delay)$", re.IGNORECASE)
_PROCESSING_TIER: Dict[str, Optional[Tier]] = {"none": None, "minimal": "minimal", "standard": "standard",
                                                "advanced": "advanced"}


class BuildError(ValueError):
    pass


def _ok(tier: Tier, limit: Optional[Tier]) -> bool:
    return limit is not None and TIER_ORDER[tier] <= TIER_ORDER[limit]


@dataclass
class Scene:
    name: str
    section: SectionSpec
    variation: int                              # 0 = the section itself, 1.. = variation scenes


@dataclass
class Concrete:
    doc: TemplateDoc
    level: Level
    complexity: Tier
    arrangement: Tier
    processing: str
    midi: str
    groups_on: bool
    variations: int
    tempo: float
    key: Optional[Tuple[str, str]]
    progression: List[str]
    seed: int
    tracks: List[TrackSpec]
    effects: Dict[str, List[DeviceSpec]]        # track name -> included effects
    returns: List[Any]
    sends: Dict[str, Dict[str, float]]
    scenes: List[Scene]
    routes: List[RouteSpec]
    notes: List[str]
    left_out: List[str]
    instrumentation: Dict[str, List[str]] = field(default_factory=lambda: {})
    partial: bool = False


# ── customization ────────────────────────────────────────────────────────

def _level_defaults(level: Level) -> Dict[str, Any]:
    tier = LEVEL_TIER[level]
    return {"complexity": tier, "arrangement": tier, "processing": tier,
            "midi": "basic" if level == "beginner" else "full",
            "variations": {"beginner": 1, "intermediate": 2, "advanced": 3}[level], "groups": True}


def customize(doc: TemplateDoc, options: Optional[TemplateOptions] = None) -> Concrete:
    """Apply level, complexity and customization options. Raises BuildError on impossible requests."""
    o = options or TemplateOptions()
    level: Level = o.level or doc.level
    if level not in doc.levels:
        raise BuildError("'%s' is written for %s, not %s" % (doc.name, ", ".join(doc.levels), level))
    d = _level_defaults(level)
    complexity: Tier = o.complexity or d["complexity"]
    arrangement: Tier = o.arrangement or (o.complexity or d["arrangement"])
    processing: str = o.processing or (o.complexity or d["processing"])
    midi: str = o.midi or d["midi"]
    variations = 1 if midi == "basic" else (o.variations or (d["variations"] if o.complexity is None else
                                                              {"minimal": 1, "standard": 2, "advanced": 3}[o.complexity]))
    groups_on = d["groups"] if o.groups is None else o.groups
    left_out: List[str] = []

    tracks = [t.model_copy(deep=True) for t in doc.tracks]
    for extra in o.add_tracks:
        if any(t.name.lower() == extra.name.lower() for t in tracks):
            raise BuildError("A track named '%s' already exists in the template" % extra.name)
        tracks.append(extra.model_copy(update={"tier": "minimal"}))
    names = {t.name.lower() for t in tracks}
    for n in o.remove_tracks + o.only_tracks:
        if n.lower() not in names:
            raise BuildError("No track named '%s' (tracks: %s)" % (n, ", ".join(t.name for t in tracks)))
    group_names = {g.name.lower() for g in doc.groups}
    for g in o.only_groups:
        if g.lower() not in group_names:
            raise BuildError("No group named '%s' (groups: %s)" % (g, ", ".join(x.name for x in doc.groups) or "none"))
    section_names = {s.name.lower() for s in doc.sections}
    for s in o.only_sections:
        if s.lower() not in section_names:
            raise BuildError("No section named '%s' (sections: %s)" % (s, ", ".join(x.name for x in doc.sections)))

    included_groups = {g.name for g in doc.groups if TIER_ORDER[g.tier] <= TIER_ORDER[complexity]}
    kept: List[TrackSpec] = []
    for t in tracks:
        why = None
        if t.name.lower() in {n.lower() for n in o.remove_tracks}:
            why = "removed by request"
        elif o.only_tracks and t.name.lower() not in {n.lower() for n in o.only_tracks}:
            why = "not in only_tracks"
        elif o.only_groups and (t.group or "").lower() not in {g.lower() for g in o.only_groups}:
            why = "not in the requested groups"
        elif not o.only_tracks and TIER_ORDER[t.tier] > TIER_ORDER[complexity]:
            why = "%s complexity" % t.tier
        elif t.group and t.group not in included_groups and not o.only_tracks:
            why = "its group '%s' is %s complexity" % (t.group, next(g.tier for g in doc.groups if g.name == t.group))
        if why:
            left_out.append("track %s: %s" % (t.name, why))
        else:
            kept.append(t)
    if o.max_tracks is not None and len(kept) > o.max_tracks:
        ranked = sorted(kept, key=lambda t: (t.priority, TIER_ORDER[t.tier], [x.name for x in kept].index(t.name)))
        keep_names = {t.name for t in ranked[: o.max_tracks]}
        left_out += ["track %s: over the %d-track limit" % (t.name, o.max_tracks) for t in kept if t.name not in keep_names]
        kept = [t for t in kept if t.name in keep_names]
    if not kept:
        raise BuildError("Nothing left to build with these options")

    if groups_on:                               # keep each group's tracks together, in first-seen order
        order: List[str] = []
        for t in kept:
            key = t.group or "\0" + t.name
            if key not in order:
                order.append(key)
        kept = sorted(kept, key=lambda t: order.index(t.group or "\0" + t.name))

    proc_tier = _PROCESSING_TIER[processing]
    effects: Dict[str, List[DeviceSpec]] = {}
    for t in kept:
        effects[t.name] = [fx for fx in t.effects if _ok(fx.tier, proc_tier)]
        dropped = [fx.function for fx in t.effects if not _ok(fx.tier, proc_tier)]
        if dropped:
            left_out.append("%s effects (%s): processing '%s'" % (t.name, ", ".join(dropped), processing))
    returns = [r for r in doc.returns if _ok(r.tier, proc_tier)]
    left_out += ["return %s: processing '%s'" % (r.name, processing) for r in doc.returns if r not in returns]
    return_names = {r.name for r in returns}
    sends = {t.name: {k: v for k, v in t.mixer.sends.items() if k in return_names} for t in kept}

    sections = [s for s in doc.sections if TIER_ORDER[s.tier] <= TIER_ORDER[arrangement]]
    left_out += ["section %s: %s arrangement" % (s.name, s.tier) for s in doc.sections if s not in sections]
    if o.only_sections:
        wanted = {n.lower() for n in o.only_sections}
        sections = [s for s in doc.sections if s.name.lower() in wanted]
    if not sections:
        raise BuildError("No sections left with these options")
    scenes: List[Scene] = []
    for s in sections:
        scenes.append(Scene(s.name, s, 0))
        if s.vary and midi != "none":
            for v in range(1, variations):
                scenes.append(Scene("%s %s" % (s.name, "BCD"[v - 1]), s, v))

    routes = [r for r in doc.routing if _ok(r.tier, complexity)]
    kept_names = {t.name for t in kept}
    routes = [r for r in routes if r.source in kept_names or r.target in kept_names or r.kind == "input"]

    key = None
    if o.key is not None:
        key = (o.key.root, normalize_scale(o.key.scale))
    elif doc.key is not None:
        key = (doc.key.root, normalize_scale(doc.key.scale))
    tempo = float(o.tempo if o.tempo is not None else doc.tempo.default())
    if doc.tempo.range and not doc.tempo.range[0] <= tempo <= doc.tempo.range[1]:
        left_out.append("note: %s BPM is outside this template's usual %s-%s" % (tempo, *doc.tempo.range))
    progression = list(o.progression) if o.progression is not None else list(doc.progression)
    if progression and key:
        for numeral in progression:
            try:
                chord_from_numeral(numeral, key[0], key[1])
            except ValueError as e:
                raise BuildError(str(e))

    notes = list(doc.production_notes) + list(doc.notes_by_level.get(level, []))
    if level == "beginner":
        notes += ["%s: %s" % (t.name, t.notes) for t in kept if t.notes]
        notes += ["%s: %s" % (s.name, s.notes) for s in sections if s.notes]
    instrumentation = {k.lower(): v for k, v in o.instrumentation.items()}
    partial = bool(o.only_groups or o.only_tracks or o.only_sections)
    return Concrete(doc=doc, level=level, complexity=complexity, arrangement=arrangement, processing=processing,
                    midi=midi, groups_on=groups_on, variations=variations, tempo=tempo, key=key,
                    progression=progression, seed=doc.seed if o.seed is None else o.seed, tracks=kept, effects=effects,
                    returns=returns, sends=sends, scenes=scenes, routes=routes, notes=notes, left_out=left_out,
                    instrumentation=instrumentation, partial=partial)


# ── MIDI ─────────────────────────────────────────────────────────────────

@dataclass
class RenderedClip:
    track: str
    scene: str
    clip: ClipSpec
    notes: List[Dict[str, Any]]
    length: float
    label: str


def _clip_for(track: TrackSpec, scene: Scene) -> Optional[ClipSpec]:
    s = scene.section
    if s.tracks is not None and track.name not in s.tracks:
        return None
    if s.name in track.clips:
        return track.clips[s.name]
    return track.clip


def render_clips(c: Concrete, library: Optional[pl.PatternLibrary] = None) -> List[RenderedClip]:
    """Every clip the build will create, rendered (deterministic per seed)."""
    lib = library or pl.library()
    out: List[RenderedClip] = []
    if c.midi == "none":
        return out
    meter = (int(c.doc.time_signature[0]), int(c.doc.time_signature[1]))
    root, scale = c.key or ("C", "major")
    for ti, t in enumerate(c.tracks):
        if t.type != "midi":
            continue
        for si, scene in enumerate(c.scenes):
            spec = _clip_for(t, scene)
            if spec is None or spec.source == "empty":
                continue
            bars = spec.length_bars or scene.section.bars
            length = pl.clip_length(bars, meter)
            seed = c.seed + 31 * ti + 7 * si
            if spec.source == "notes":
                notes = [n.model_dump() for n in spec.notes if n.start_time < length]
                label = "notes"
            else:
                assert spec.pattern is not None
                p = lib.get(spec.pattern)
                names = pl.variation_names(p)
                start = names.index(spec.variation) if spec.variation in names else 0
                variation = names[(start + scene.variation) % len(names)]
                ctx = pl.RenderContext(
                    key=root, scale=scale, progression=tuple(c.progression or ["I"]), bars_per_chord=c.doc.bars_per_chord,
                    meter=meter, center=spec.center, voice_map={**pl.GM_VOICES, **spec.voice_map}, swing=c.doc.swing,
                    humanize=c.doc.humanize, transpose=spec.transpose + 12 * spec.octave, seed=seed)
                notes = pl.render(p, variation, bars, ctx, fill=spec.fill and c.midi == "full", voices=spec.voices)
                label = "%s %s" % (spec.pattern, variation)
            out.append(RenderedClip(t.name, scene.name, spec, notes, length, label))
    return out


# ── devices ──────────────────────────────────────────────────────────────

def _owner_requirements(c: Concrete) -> List[Tuple[str, str, DeviceSpec]]:
    reqs: List[Tuple[str, str, DeviceSpec]] = []
    for t in c.tracks:
        if t.instrument is not None and t.type == "midi":
            spec = t.instrument
            override = c.instrumentation.get(t.name.lower()) or c.instrumentation.get(t.role.lower())
            if override:
                spec = spec.model_copy(update={"preferred": list(override) + [p for p in spec.preferred if p not in override]})
            reqs.append((t.name, t.role, spec))
        for fx in c.effects[t.name]:
            reqs.append((t.name, t.role, fx))
    for r in c.returns:
        for fx in r.effects:
            reqs.append((r.name, "return", fx))
    return reqs


def resolve_devices(c: Concrete, env: Environment) -> List[DeviceResolution]:
    return [resolve(spec, owner, role, env) for owner, role, spec in _owner_requirements(c)]


# ── session state and protection ─────────────────────────────────────────

def is_blank_set(session: Dict[str, Any]) -> Tuple[bool, List[str]]:
    """True for a set with no clips and only Live's default empty tracks and returns."""
    reasons: List[str] = []
    if any(s.get("has_clips") for s in session.get("scenes", [])):
        reasons.append("it has clips")
    named = [n for n in session.get("track_names", []) if not _DEFAULT_TRACK.match(str(n))]
    if named:
        reasons.append("it has named tracks (%s)" % ", ".join(named[:4]))
    returns = [n for n in session.get("return_names", []) if not _DEFAULT_RETURN.match(str(n))]
    if returns:
        reasons.append("it has custom returns (%s)" % ", ".join(returns[:4]))
    return not reasons, reasons


def check_protection(steps: Sequence[Dict[str, Any]], session: Dict[str, Any], first_scene: int) -> List[str]:
    """Violations of 'never touch existing work' in a list of build steps (empty = safe)."""
    problems: List[str] = []
    track_base = int(session.get("track_count", 0))
    for s in steps:
        cmd = str(s.get("command", ""))
        p: Dict[str, Any] = dict(s.get("params") or {})
        if "delete" in cmd or s.get("op") == "delete":
            problems.append("deletes something: %s" % s.get("label"))
        if cmd in ("create_clip_with_notes", "set_clip_properties"):
            if int(p.get("track_index", -1)) < track_base or int(p.get("clip_index", -1)) < first_scene:
                problems.append("writes a clip outside the new tracks or scenes: %s" % s.get("label"))
            if p.get("replace"):
                problems.append("replaces clip content: %s" % s.get("label"))
        if cmd == "set_track_properties" and p.get("track_kind", "track") == "track" \
                and int(p.get("track_index", -1)) < track_base:
            problems.append("changes an existing track: %s" % s.get("label"))
        if s.get("op") == "scene" and int(p.get("index", -1)) < first_scene:
            problems.append("renames an existing scene: %s" % s.get("label"))
    return problems


# ── compiling ────────────────────────────────────────────────────────────

def _device_step_spec(res: DeviceResolution, spec: DeviceSpec) -> Dict[str, Any]:
    """The build loads what the preview showed: the resolved device first, never a candidate the preview
    skipped (a prefix search at build time once turned 'Accordion' into 'Accordion Unisono Pad', D16)."""
    if res.chosen and res.status not in ("missing", "unconfirmed"):
        names = [res.chosen]
    else:
        names = list(res.candidates[:6])
    return {"candidates": names, "category": _CATEGORIES[spec.kind], "params": dict(spec.params)}


DRUM_ROLES = ("drums", "percussion")


def drum_maps(c: Concrete, resolutions: Sequence[DeviceResolution],
              clips: Sequence[RenderedClip]) -> Dict[str, Optional[DrumMap]]:
    """Per drum track: how its voices will land on the kit (from the kit's recorded pad layout), for the
    preview. The build itself fits the notes after loading, from the pads Live reports (drums.fit_pads).
    None means the layout is not recorded: the preview says the pads are read after loading."""
    by_owner: Dict[str, DeviceResolution] = {}
    for r in resolutions:
        by_owner.setdefault(r.owner, r)
    out: Dict[str, Optional[DrumMap]] = {}
    for t in c.tracks:
        if t.type != "midi" or t.role not in DRUM_ROLES or t.instrument is None:
            continue
        res = by_owner.get(t.name)
        if res is None or not res.chosen or res.status == "missing":
            continue
        pads = layout(res.chosen)
        if pads is None:
            out[t.name] = None
            continue
        voices = voices_in([n for rc in clips if rc.track == t.name for n in rc.notes])
        out[t.name] = fit(pads, voices, kit=res.chosen)
    return out


def group_colors(c: Concrete) -> Dict[str, int]:
    colors: Dict[str, int] = {}
    for i, g in enumerate(c.doc.groups):
        colors[g.name] = g.color_index if g.color_index is not None else GROUP_COLORS[i % len(GROUP_COLORS)]
    return colors


def build_spec(c: Concrete, env: Environment, target: Target = "add",
               apply_song_settings: Optional[bool] = None, clips: Optional[List[RenderedClip]] = None) -> Dict[str, Any]:
    """The engine build spec (aca.templates.engine) for this concrete template."""
    clips = render_clips(c) if clips is None else clips
    by_track: Dict[str, Dict[str, RenderedClip]] = {}
    for rc in clips:
        by_track.setdefault(rc.track, {})[rc.scene] = rc
    resolutions = iter(resolve_devices(c, env))
    colors = group_colors(c)
    tracks: List[Dict[str, Any]] = []
    for t in c.tracks:
        entry: Dict[str, Any] = {"name": t.name, "type": t.type}
        color = t.color_index if t.color_index is not None else colors.get(t.group or "")
        if color is not None:
            entry["color_index"] = color
        mixer: Dict[str, Any] = {k: v for k, v in (("volume", t.mixer.volume), ("pan", t.mixer.pan)) if v is not None}
        if c.sends.get(t.name):
            mixer["sends"] = dict(c.sends[t.name])
        if mixer:
            entry["mixer"] = mixer
        if t.instrument is not None and t.type == "midi":
            res = next(resolutions)
            if res.candidates and res.status != "missing":
                entry["instrument"] = _device_step_spec(res, t.instrument)
        fx_specs: List[Dict[str, Any]] = []
        for fx in c.effects[t.name]:
            res = next(resolutions)
            if res.candidates and res.status != "missing":
                fx_specs.append(_device_step_spec(res, fx))
        entry["effects"] = fx_specs
        mine = by_track.get(t.name, {})
        if t.type == "midi" and mine:
            entry["part"] = {"kind": "notes"}
            per: Dict[str, Any] = {}
            for scene in c.scenes:
                rc = mine.get(scene.name)
                per[scene.name] = None if rc is None else {
                    "notes": rc.notes, "length": rc.length,
                    "guide": rc.clip.guide,
                    "clip_name": rc.clip.name or ("%s · %s" % (scene.name, t.name) if c.level == "beginner"
                                                  else "%s %s" % (scene.name, t.name))}
            entry["sections"] = per
        tracks.append(entry)
    returns: List[Dict[str, Any]] = []
    for r in c.returns:
        fxs: List[Dict[str, Any]] = []
        for fx in r.effects:
            res = next(resolutions)
            if res.candidates and res.status != "missing":
                fxs.append(_device_step_spec(res, fx))
        entry = {"name": r.name, "effects": fxs}
        if r.volume is not None:
            entry["volume"] = r.volume
        returns.append(entry)
    song = (target == "new") if apply_song_settings is None else apply_song_settings
    spec: Dict[str, Any] = {
        "name": c.doc.id, "description": c.doc.description, "genre": c.doc.genre or "custom",
        "tempo": c.tempo, "time_signature": list(c.doc.time_signature), "seed": c.seed, "humanize": 0.0,
        "song_settings": song, "reuse_returns": True,
        "sections": [{"name": sc.name, "bars": sc.section.bars,
                      **({"color_index": sc.section.color_index} if sc.section.color_index is not None else {})}
                     for sc in c.scenes],
        "returns": returns, "tracks": tracks,
    }
    if c.key:
        spec["key"], spec["scale"] = c.key
    return spec


def build_steps(c: Concrete, env: Environment, session: Dict[str, Any], target: Target = "add",
                apply_song_settings: Optional[bool] = None) -> List[Dict[str, Any]]:
    """Ordered engine steps for the session state, refusing anything that would touch existing work."""
    from aca.templates import engine
    if target == "new":
        blank, reasons = is_blank_set(session)
        if not blank:
            raise BuildError("This set already has work in it (%s). Open a new Live Set, or build with "
                             "target 'add' to append without touching it." % "; ".join(reasons))
    plan = engine.plan_build(build_spec(c, env, target, apply_song_settings), session)
    problems = check_protection(plan["steps"], session, plan["first_scene"])
    if problems:
        raise BuildError("Refusing to build: " + "; ".join(problems))
    steps: List[Dict[str, Any]] = list(plan["steps"])
    steps += [{"op": "noop", "label": "Manual: " + m} for m in manual_steps(c, session)]
    return steps


# ── manual steps, dependencies, preview ──────────────────────────────────

def manual_steps(c: Concrete, session: Optional[Dict[str, Any]] = None) -> List[str]:
    """What the producer does by hand because this integration cannot (said plainly, never hidden)."""
    steps: List[str] = []
    base = int((session or {}).get("track_count", 0))
    if c.groups_on:
        positions = {t.name: base + i + 1 for i, t in enumerate(c.tracks)}
        for g in c.doc.groups:
            members = [t.name for t in c.tracks if t.group == g.name]
            if members:
                first, last = positions[members[0]], positions[members[-1]]
                where = "track %d" % first if first == last else "tracks %d-%d" % (first, last)
                steps.append("group %s (%s) as '%s': select %s and press Cmd+G (Ctrl+G on Windows); "
                             "Live's API cannot create groups" % (where, ", ".join(members), g.name,
                                                                 "it" if first == last else "them"))
    for r in c.routes:
        what = {"sidechain": "set %s's sidechain input to %s" % (r.target, r.source),
                "input": "set %s's input to %s" % (r.target, r.source),
                "output": "route %s's output to %s" % (r.source, r.target),
                "resample": "set %s's input to Resampling to record %s" % (r.target, r.source)}[r.kind]
        steps.append(what + (" (%s)" % r.notes if r.notes else "") + "; routing is not available through this integration")
    for t in c.tracks:
        if t.arm:
            steps.append("arm '%s' when you are ready to record (check monitoring first to avoid feedback)" % t.name)
    return steps


def required_capabilities(c: Concrete, clips: Sequence[RenderedClip]) -> List[str]:
    caps = {"session.read", "scene.create", "scene.set_properties", "track.set_properties"}
    caps |= {"track.create_%s" % t.type for t in c.tracks}
    if clips:
        caps.add("clip.create_with_notes")
    if any(rc.clip.guide for rc in clips):
        caps.add("clip.set_properties")
    if _owner_requirements(c):
        caps.add("device.load")
    if c.returns:
        caps.add("return.create")
    caps |= set(c.doc.dependencies.capabilities)
    return sorted(caps)


def _version(v: Optional[str]) -> Tuple[int, ...]:
    return tuple(int(x) for x in re.findall(r"\d+", str(v or ""))[:3])


@dataclass
class Preview:
    data: Dict[str, Any]
    resolutions: List[DeviceResolution]
    clips: List[RenderedClip]

    @property
    def blocking(self) -> List[str]:
        return list(self.data["missing_dependencies"]["blocking"])


def preview(c: Concrete, env: Environment, session: Optional[Dict[str, Any]] = None,
            target: Target = "add", library: Optional[pl.PatternLibrary] = None) -> Preview:
    clips = render_clips(c, library)
    resolutions = resolve_devices(c, env)
    if session is not None:                    # a return that already exists is reused: nothing is loaded on it
        from aca.templates.engine import return_key
        existing = {return_key(n): str(n) for n in session.get("return_names", [])}
        returns = {r.name for r in c.returns}
        for i, r in enumerate(resolutions):
            if r.owner in returns and return_key(r.owner) in existing:
                resolutions[i] = DeviceResolution(
                    owner=r.owner, kind=r.kind, function=r.function, requested=r.requested, status="reused",
                    chosen=existing[return_key(r.owner)], source="your set", alternatives=[], differences=[],
                    explanation="Your return '%s' is reused; nothing is loaded on it" % existing[return_key(r.owner)],
                    candidates=r.candidates, optional=r.optional)
    res_by_owner: Dict[str, List[DeviceResolution]] = {}
    for r in resolutions:
        res_by_owner.setdefault(r.owner, []).append(r)
    colors = group_colors(c)

    def track_row(t: TrackSpec) -> Dict[str, Any]:
        rs = res_by_owner.get(t.name, [])
        inst = rs[0] if t.instrument is not None and t.type == "midi" and rs else None
        fx = rs[1:] if inst else rs
        return {"name": t.name, "role": t.role, "type": t.type,
                "instrument": None if inst is None else {"wants": t.instrument.function if t.instrument else None,
                                                         "chosen": inst.chosen, "status": inst.status},
                "effects": [{"function": r.function, "chosen": r.chosen, "status": r.status} for r in fx],
                "sends": c.sends.get(t.name, {}), "notes": t.notes if c.level == "beginner" else ""}

    structure: List[Dict[str, Any]] = []
    for g in c.doc.groups:
        members = [track_row(t) for t in c.tracks if t.group == g.name]
        if members:
            structure.append({"group": g.name if c.groups_on else None, "color_index": colors[g.name],
                              "notes": g.notes, "tracks": members})
    loose = [track_row(t) for t in c.tracks if not t.group or t.group not in colors]
    if loose:
        structure.append({"group": None, "tracks": loose})

    blocking: List[str] = []
    advisory: List[str] = []
    need = c.doc.dependencies.min_live_version
    if need and env.live_version and _version(env.live_version) < _version(need):
        blocking.append("needs Live %s or newer (this is Live %s)" % (need, env.live_version))
    caps = required_capabilities(c, clips)
    if env.capabilities is not None:
        blocking += ["this setup cannot do '%s'" % op for op in caps if op not in env.capabilities]
    missing_devices = [r.as_dict() for r in resolutions if r.status == "missing"]
    for r in resolutions:
        if r.status == "missing":
            advisory.append("%s: %s" % (r.owner, r.explanation))
        elif r.status == "different":
            advisory.append("%s: %s" % (r.owner, r.explanation))
        elif r.status == "unconfirmed" and r.chosen and catalog_entry(r.chosen) is None:
            advisory.append("%s: %s" % (r.owner, r.explanation))
    for pack in c.doc.dependencies.packs:
        advisory.append("some preferred sounds come from the '%s' pack (optional; natives are used without it)" % pack)

    warnings: List[str] = []
    if session is not None and target == "add":
        tempo = session.get("tempo")
        if tempo is not None and abs(float(tempo) - c.tempo) > 0.01:
            warnings.append("The open set is at %s BPM; this template is written for %s BPM and the set's tempo "
                            "stays unless you ask to apply the template's settings" % (tempo, c.tempo))
    if session is not None and target == "new":
        blank, reasons = is_blank_set(session)
        if not blank:
            blocking.append("target 'new' needs an empty set, but %s" % "; ".join(reasons))
        elif session.get("track_names"):
            warnings.append("Live's default empty tracks are left in place; delete them yourself if you don't need them")
    if c.key is None and any(rc.clip.source == "pattern" and not rc.label.startswith(("drums/", "percussion/"))
                             for rc in clips):
        warnings.append("No key set: melodic patterns are rendered in C major")
    notes_clips = [rc for rc in clips if rc.clip.source == "notes"]
    if notes_clips and (c.key != ((c.doc.key.root, normalize_scale(c.doc.key.scale)) if c.doc.key else None)
                        or c.progression != c.doc.progression):
        warnings.append("%d clip(s) hold fixed notes and do not follow the new key or progression" % len(notes_clips))

    drum_fit: List[Dict[str, Any]] = []
    for track, dmap in drum_maps(c, resolutions, clips).items():
        if dmap is None:
            kit = next((r.chosen for r in resolutions if r.owner == track), None)
            drum_fit.append({"track": track, "kit": kit, "layout": "read after loading",
                             "note": "the kit's pads are read once it is loaded and each voice moves to its pad"})
            continue
        if dmap.missing:
            warnings.append("%s: %s has no pad for %s; those hits will be left out" % (
                track, dmap.kit, ", ".join(v.replace("_", " ") for v in dmap.missing)))
        drum_fit.append({"track": track, "kit": dmap.kit, "layout": "recorded", "voices": dict(dmap.pads),
                         "missing": list(dmap.missing)})

    midi = [{"track": rc.track, "scene": rc.scene, "content": rc.label, "notes": len(rc.notes),
             "length_beats": rc.length,
             "pitch_range": [min(n["pitch"] for n in rc.notes), max(n["pitch"] for n in rc.notes)] if rc.notes else None,
             "guide": rc.clip.guide} for rc in clips]
    key = None if c.key is None else {"root": c.key[0], "scale": c.key[1], "pc": note_to_pc(c.key[0])}
    data: Dict[str, Any] = {
        "template": {"id": c.doc.id, "name": c.doc.name, "version": c.doc.version, "category": c.doc.category,
                     "genre": c.doc.genre, "subgenre": c.doc.subgenre, "mood": c.doc.mood},
        "settings": {"level": c.level, "complexity": c.complexity, "arrangement": c.arrangement,
                     "processing": c.processing, "midi": c.midi, "variations": c.variations, "groups": c.groups_on,
                     "target": target, "partial": c.partial},
        "project": {"tempo": c.tempo, "time_signature": list(c.doc.time_signature), "key": key,
                    "progression": c.progression},
        "structure": structure,
        "track_count": len(c.tracks),
        "returns": [{"name": r.name, "effects": [x.chosen for x in res_by_owner.get(r.name, [])]} for r in c.returns],
        "sections": [{"scene": sc.name, "section": sc.section.name, "kind": sc.section.kind, "bars": sc.section.bars,
                      "energy": sc.section.energy, "variation": sc.variation,
                      "tracks": [rc.track for rc in clips if rc.scene == sc.name]} for sc in c.scenes],
        "midi": midi,
        "devices": [r.as_dict() for r in resolutions],
        "drum_fit": drum_fit,
        "missing_dependencies": {"blocking": blocking, "advisory": advisory, "devices": missing_devices},
        "required_capabilities": caps,
        "manual_steps": manual_steps(c, session),
        "left_out": c.left_out,
        "notes": c.notes,
        "warnings": warnings,
        "device_check": "live" if env.online else "offline (connect Live to confirm what is installed)",
    }
    return Preview(data, resolutions, clips)


def describe(p: Preview) -> str:
    """The preview as readable text."""
    d = p.data
    t, s, pr = d["template"], d["settings"], d["project"]
    key = pr["key"]
    lines = ["%s v%s (%s%s)" % (t["name"], t["version"], t["category"], ", " + t["genre"] if t["genre"] else ""),
             "Level %s · complexity %s · arrangement %s · processing %s · MIDI %s" % (
                 s["level"], s["complexity"], s["arrangement"], s["processing"], s["midi"]),
             "Tempo %s BPM · %d/%d%s" % (pr["tempo"], pr["time_signature"][0], pr["time_signature"][1],
                                         " · %s %s" % (key["root"], key["scale"]) if key else ""), ""]
    for block in d["structure"]:
        lines.append("[%s]" % block["group"] if block["group"] else "[no group]")
        for tr in block["tracks"]:
            inst = tr["instrument"]
            lines.append("  %s (%s)%s" % (tr["name"], tr["role"], " — %s [%s]" % (inst["chosen"] or "nothing",
                                                                                  inst["status"]) if inst else ""))
            for fx in tr["effects"]:
                lines.append("    + %s [%s]" % (fx["chosen"] or fx["function"], fx["status"]))
    if d["returns"]:
        lines.append("Returns: " + ", ".join(r["name"] for r in d["returns"]))
    lines.append("")
    lines.append("Sections: " + ", ".join("%s (%d bars)" % (x["scene"], x["bars"]) for x in d["sections"]))
    lines.append("MIDI clips: %d" % len(d["midi"]))
    for label, items in (("Cannot build until fixed", d["missing_dependencies"]["blocking"]),
                         ("Check", d["missing_dependencies"]["advisory"]), ("By hand", d["manual_steps"]),
                         ("Left out", d["left_out"]), ("Warnings", d["warnings"])):
        if items:
            lines.append("%s:" % label)
            lines += ["  - %s" % i for i in items]
    return "\n".join(lines)


__all__ = ["BuildError", "Concrete", "Preview", "RenderedClip", "Scene", "Target", "build_spec", "build_steps",
           "check_protection", "customize", "describe", "is_blank_set", "manual_steps", "preview", "render_clips",
           "required_capabilities", "resolve_devices"]
