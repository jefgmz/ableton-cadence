"""Project Doctor: read-only findings with evidence over a ProjectContext.

Each recommendation carries its finding, the evidence it rests on, why it matters, a suggested
improvement, the expected benefit, a confidence, whether the assistant could apply it (always as
an approvable plan) and its nature: a technical fact, a musical observation or a subjective
creative suggestion. Nothing about the sound is concluded: the context holds no audio.
"""

from __future__ import annotations

from collections import Counter
from typing import Any, Callable, Dict, List, Optional, Sequence

from aca.analysis import music
from aca.analysis.context import ProjectContext, Track
from aca.contracts.coach import (
    Area, Automation, Confidence, DoctorReport, Evidence, Nature, NotChecked, Recommendation,
)

AREAS: tuple[str, ...] = ("organization", "arrangement", "musical", "technical")
LIMITS = ("Read from Live's session: names, devices, clips, scenes and MIDI notes. No audio is analyzed, so nothing "
          "here says how the project sounds; mix and tone questions need listening or a future audio analyzer.")
HEAVY = {"hybrid reverb", "wavetable", "meld", "roar", "spectral time", "spectral resonator", "convolution reverb",
         "granulator iii", "sampler", "multiband dynamics", "vocoder"}
MAX_CHAIN = 8


def _rec(rid: str, area: Area, nature: Nature, finding: str, evidence: List[Evidence], why: str, suggestion: str,
         benefit: str, confidence: Confidence, automation: Optional[Automation] = None, **where: Any) -> Recommendation:
    return Recommendation(id=rid, area=area, nature=nature, finding=finding, evidence=evidence, why_it_matters=why,
                          suggestion=suggestion, expected_benefit=benefit, confidence=confidence,
                          automatable=automation is not None, automation=automation, where=where)


def _meta(detail: str, source: str) -> Evidence:
    return Evidence(kind="session_metadata", detail=detail, source=source)


def _midi(detail: str, source: str) -> Evidence:
    return Evidence(kind="midi_content", detail=detail, source=source)


def _content(t: Track) -> bool:
    return bool(t.clips) or bool(t.arrangement_clips)


# ── organization ─────────────────────────────────────────────────────────

def organization(c: ProjectContext) -> List[Recommendation]:
    out: List[Recommendation] = []
    defaults = [t for t in c.tracks if t.is_default_name and (_content(t) or t.devices)]
    if defaults:
        out.append(_rec(
            "org.default_names", "organization", "technical_fact",
            "%d track(s) in use still have Live's default name" % len(defaults),
            [_meta("'%s' (track %d) has %d device(s) and %d clip(s)" % (t.name, t.index + 1, len(t.devices), len(t.clips)),
                   "tracks[%d].name" % t.index) for t in defaults[:6]],
            "Names are how you find parts quickly and how collaborators read the set.",
            "Name each track after its role (Kick, Bass, Keys, Lead Vox).",
            "A set you can navigate at a glance.", "high",
            Automation(tool="rename_track", note="one rename per track, after you choose the names"),
            tracks=[t.index for t in defaults]))
    names = Counter(t.name for t in c.tracks)
    for name, n in sorted(names.items()):
        if n > 1:
            idx = [t.index for t in c.tracks if t.name == name]
            out.append(_rec(
                "org.duplicate_names", "organization", "technical_fact", "%d tracks are named '%s'" % (n, name),
                [_meta("tracks %s share the name" % ", ".join(str(i + 1) for i in idx), "tracks[*].name")],
                "Identical names make automation, sends and edits easy to apply to the wrong track.",
                "Give each one a distinct name (e.g. 'Pad Low', 'Pad High').", "No mix-ups when editing.", "high",
                Automation(tool="rename_track"), tracks=idx))
    empty = [t for t in c.tracks if not t.devices and not _content(t) and t.kind != "group"]
    if empty:
        out.append(_rec(
            "org.empty_tracks", "organization", "technical_fact", "%d empty track(s)" % len(empty),
            [_meta("'%s' has no devices and no clips in Session or Arrangement" % t.name, "tracks[%d]" % t.index)
             for t in empty[:6]],
            "Empty tracks add scrolling and visual noise.", "Use them for a planned part or delete them.",
            "A shorter, clearer track list.", "high",
            Automation(tool="delete_track", note="deleting needs your explicit confirmation"),
            tracks=[t.index for t in empty]))
    sigs: Dict[Any, List[Track]] = {}
    for t in c.tracks:
        if t.kind == "midi" and t.clips and all(cl.notes_read for cl in t.clips.values()):
            key = (tuple(d.get("name") for d in t.devices),
                   tuple((s, music.content_signature(cl.notes)) for s, cl in sorted(t.clips.items())))
            sigs.setdefault(key, []).append(t)
    for group in sigs.values():
        if len(group) > 1 and any(cl.notes for t in group for cl in t.clips.values()):
            out.append(_rec(
                "org.redundant_tracks", "organization", "musical_observation",
                "%s play the same notes with the same devices" % " and ".join("'%s'" % t.name for t in group),
                [_midi("identical note content in every clip slot and identical device names", "tracks[%s].clips" %
                       ",".join(str(t.index) for t in group))],
                "Exact doubles usually just add level (and CPU), not a new layer.",
                "If the double is intentional, change its sound or octave; otherwise remove one.",
                "Fewer tracks doing the same job.", "medium", tracks=[t.index for t in group]))
    muted = [t for t in c.tracks if t.mute and _content(t)]
    if muted:
        out.append(_rec(
            "org.muted_with_content", "organization", "musical_observation",
            "%d muted track(s) still hold material" % len(muted),
            [_meta("'%s' is muted and has %d clip(s)" % (t.name, len(t.clips)), "tracks[%d].mute" % t.index) for t in muted[:6]],
            "Muted parts may be leftovers or ideas you forgot about.",
            "Decide: bring it back, keep it as an alternative, or remove it.", "A set that contains what the song uses.",
            "medium", tracks=[t.index for t in muted]))
    if len(c.tracks) >= 8 and not any(t.kind == "group" for t in c.tracks):
        out.append(_rec(
            "org.no_groups", "organization", "creative_suggestion", "%d tracks and no groups" % len(c.tracks),
            [_meta("no group tracks among %d tracks" % len(c.tracks), "tracks[*].kind")],
            "Groups give you one fader per family (drums, music, vocals) and a place for bus processing.",
            "Group tracks by family: select them and press Cmd+G (Ctrl+G on Windows).",
            "Faster balancing and room for bus compression.", "medium"))
    roles = [t.role for t in c.tracks if t.role != "unknown"]
    scattered = [r for r in set(roles) if roles.count(r) > 1 and not _adjacent(c, r)]
    if scattered:
        out.append(_rec(
            "org.scattered_roles", "organization", "creative_suggestion",
            "Tracks of the same family are spread out (%s)" % ", ".join(sorted(scattered)),
            [_meta("%s tracks at positions %s (role guessed from names and devices)" % (
                r, ", ".join(str(t.index + 1) for t in c.by_role(r))), "tracks[*].name") for r in sorted(scattered)],
            "Keeping families together makes the set read top to bottom like a score.",
            "Drag related tracks next to each other (Live's API cannot reorder tracks).", "Easier navigation.", "low"))
    return out


def _adjacent(c: ProjectContext, role: str) -> bool:
    idx = [t.index for t in c.tracks if t.role == role]
    return max(idx) - min(idx) + 1 <= len(idx) + 1


# ── arrangement ──────────────────────────────────────────────────────────

def arrangement(c: ProjectContext) -> List[Recommendation]:
    out: List[Recommendation] = []
    scenes = c.used_scenes()
    if not scenes:
        if not any(t.arrangement_clips for t in c.tracks):
            return [_rec("arr.no_material", "arrangement", "technical_fact", "The set has no clips yet",
                         [_meta("no Session clips and no Arrangement clips", "tracks[*]")],
                         "There is nothing to arrange yet.", "Start with a groove or a template.",
                         "A first idea to build on.", "high",
                         Automation(tool="build_template", note="or generate_drum_groove / plan_from_idea"))]
        return out
    lengths: Dict[int, List[float]] = {s: [t.clips[s].length for t in c.tracks if s in t.clips] for s in scenes}
    for s, ls in lengths.items():
        if len({round(x, 2) for x in ls}) > 1:
            out.append(_rec(
                "arr.mixed_clip_lengths", "arrangement", "technical_fact",
                "Scene %d%s mixes clip lengths %s" % (s + 1, _sname(c, s), ", ".join(_bars(c, x) for x in sorted(set(ls)))),
                [_meta("clip lengths in scene %d: %s" % (s + 1, sorted(set(ls))), "clip_slots[%d].length" % s)],
                "Shorter clips loop inside longer ones; intentional for polymeter, otherwise parts drift out of phrase.",
                "Check that each part loops where you expect; match lengths if they should line up.",
                "Phrases that start together.", "medium", scene=s))
    unnamed = [s for s in scenes if not (c.scenes[s] if s < len(c.scenes) else "").strip() or
               (c.scenes[s] if s < len(c.scenes) else "").strip().isdigit()]
    if unnamed and len(scenes) > 1:
        out.append(_rec(
            "arr.unnamed_scenes", "arrangement", "technical_fact", "%d scene(s) with clips have no name" % len(unnamed),
            [_meta("scenes %s have clips and no name" % ", ".join(str(s + 1) for s in unnamed[:8]), "scenes[*].name")],
            "Named scenes (Intro, Verse, Drop) turn Session View into a map of the song.",
            "Name scenes after the section they hold (double-click the scene name in Live).",
            "Clear song structure while you perform or arrange.", "high", scenes=unnamed))
    sig_by_scene = {s: tuple((t.index, music.content_signature(t.clips[s].notes)) for t in c.tracks
                             if s in t.clips and t.clips[s].is_midi) for s in scenes}
    seen: Dict[Any, int] = {}
    for s in scenes:
        key = sig_by_scene[s]
        if key and key in seen and all(t.clips[s].notes_read for t in c.tracks if s in t.clips and t.clips[s].is_midi):
            out.append(_rec(
                "arr.identical_scenes", "arrangement", "musical_observation",
                "Scene %d%s repeats scene %d exactly" % (s + 1, _sname(c, s), seen[key] + 1),
                [_midi("same tracks with identical MIDI notes in both scenes", "scenes[%d], scenes[%d]" % (seen[key], s))],
                "A section that is an exact copy adds length without development.",
                "Change one element: drop a part, add a fill, vary the bass or the top line.",
                "The listener hears the song move forward.", "medium", scene=s))
        elif key:
            seen.setdefault(key, s)
    density = {s: len(c.scene_tracks(s)) for s in scenes}
    if len(scenes) >= 3 and len(set(density.values())) == 1:
        out.append(_rec(
            "arr.flat_density", "arrangement", "creative_suggestion",
            "Every scene uses the same number of parts (%d)" % next(iter(density.values())),
            [_meta("active tracks per scene: %s" % density, "clip_slots")],
            "Contrast in density (fewer parts in a breakdown, more in a chorus or drop) is a main source of energy change.",
            "Take parts out of one section and bring them back in the next.",
            "Clearer builds and releases.", "medium"))
    always = [t for t in c.tracks if len(scenes) >= 3 and all(s in t.clips for s in scenes)]
    for t in always:
        sigs = {music.content_signature(t.clips[s].notes) for s in scenes} if t.kind == "midi" else {None}
        if len(sigs) == 1 and t.kind == "midi" and t.clips[scenes[0]].notes_read:
            out.append(_rec(
                "arr.static_part", "arrangement", "creative_suggestion",
                "'%s' plays the same clip in every scene" % t.name,
                [_midi("identical notes in all %d used scenes" % len(scenes), "tracks[%d].clips" % t.index)],
                "A part that never changes or rests can make sections sound alike.",
                "Give it a variation, a rest, or a fill in at least one section.", "More variety between sections.",
                "low", Automation(tool="generate_midi_variations", args={"track_index": t.index,
                                                                         "clip_index": scenes[0]}),
                track_index=t.index, track=t.name))
    ordered = [density[s] for s in scenes]
    if len(scenes) >= 3 and not any(b < a for a, b in zip(ordered, ordered[1:])):
        out.append(_rec(
            "arr.no_release", "arrangement", "creative_suggestion",
            "Parts are only added from scene to scene, never taken away",
            [_meta("active parts per scene in order: %s" % ordered, "clip_slots")],
            "Without a section that thins out (breakdown, bridge) the arrangement has no tension and release.",
            "Plan a breakdown before the biggest section.", "A bigger impact when everything returns.", "low"))
    total = sum(max(ls) for ls in lengths.values() if ls)
    for s, ls in lengths.items():
        if ls and len(scenes) >= 3 and max(ls) > 0.5 * total:
            out.append(_rec(
                "arr.dominant_section", "arrangement", "musical_observation",
                "Scene %d%s is over half of the material's length" % (s + 1, _sname(c, s)),
                [_meta("its longest clip is %s of %s in all scenes" % (_bars(c, max(ls)), _bars(c, total)), "clip lengths")],
                "One very long section next to short ones can feel unbalanced, unless it is a deliberate long build.",
                "Check whether it should be split into two sections with a change between them.",
                "A more balanced form.", "low", scene=s))
    session = sum(len(t.clips) for t in c.tracks)
    arranged = sum(int(t.arrangement_clips or 0) for t in c.tracks)
    if session and not arranged:
        out.append(_rec(
            "arr.session_only", "arrangement", "technical_fact", "Everything is in Session View; the Arrangement is empty",
            [_meta("%d Session clips, 0 Arrangement clips" % session, "tracks[*].arrangement_clips")],
            "A finished song lives in the Arrangement, where it can be automated and exported start to end.",
            "When the scenes work, record them into the Arrangement (Arrangement Record).",
            "A complete, exportable song.", "high"))
    if arranged and not c.cue_points:
        out.append(_rec(
            "arr.no_locators", "arrangement", "technical_fact", "No locators in the Arrangement",
            [_meta("%d Arrangement clips, 0 locators" % arranged, "cue_points")],
            "Locators mark sections, so you can jump and loop while arranging.", "Add a locator for each section.",
            "Faster navigation.", "high", Automation(tool="add_arrangement_marker")))
    return out


def _sname(c: ProjectContext, s: int) -> str:
    name = c.scenes[s] if s < len(c.scenes) else ""
    return " ('%s')" % name if name.strip() and not name.strip().isdigit() else ""


def _bars(c: ProjectContext, beats: float) -> str:
    bars = beats / c.bar_beats
    return "%g bar%s" % (round(bars, 2), "" if bars == 1 else "s")


# ── musical context ──────────────────────────────────────────────────────

def harmonic_notes(c: ProjectContext) -> List[Dict[str, Any]]:
    return [n for t in c.tracks if t.role not in ("drums", "fx") and t.kind == "midi"
            for cl in t.clips.values() if not cl.muted for n in cl.notes]


def facts(c: ProjectContext) -> Dict[str, Any]:
    notes = harmonic_notes(c)
    key = music.estimate_key(notes)
    progressions: Dict[str, List[Optional[str]]] = {}
    for t in c.tracks:
        if t.role in ("drums", "fx") or t.kind != "midi":
            continue
        for s, cl in sorted(t.clips.items()):
            if len(cl.notes) >= 3:
                chords = music.chords_per_bar(cl.notes, c.bar_beats, cl.length or c.bar_beats)
                if sum(1 for ch in chords if ch) >= max(1, len(chords) // 2):
                    progressions["%s / scene %d" % (t.name, s + 1)] = chords
    live_scale = None
    if c.root_note is not None and c.scale_name:
        live_scale = "%s %s" % (music.NOTE_NAMES[int(c.root_note) % 12], c.scale_name)
    return {"tempo": c.tempo, "time_signature": list(c.time_signature), "live_scale_setting": live_scale,
            "key_estimate": key, "progressions": progressions,
            "roles": {t.name: {"role": t.role, "from": t.role_source or "unknown"} for t in c.tracks},
            "tracks": len(c.tracks), "scenes_used": len(c.used_scenes()), "returns": [r.get("name") for r in c.returns]}


def musical(c: ProjectContext, f: Optional[Dict[str, Any]] = None) -> List[Recommendation]:
    f = f or facts(c)
    out: List[Recommendation] = []
    key = f["key_estimate"]
    notes = harmonic_notes(c)
    if key is not None:
        conf: Confidence = key["confidence"]
        out.append(_rec(
            "mus.key_estimate", "musical", "musical_observation",
            ("The MIDI parts center on %s; major or minor is unclear (they never play the third)" % key["root"])
            if key.get("mode_unclear") else "The MIDI parts point to %s %s" % (key["root"], key["scale"]),
            [_midi("pitch-class durations of %d notes on non-drum tracks; best match %.2f, next %s" % (
                len(notes), key["score"], key["runner_up"]), "clips[*].notes")],
            "Knowing the key lets new parts, samples and tuned drums fit.",
            "Confirm it by ear; set Live's Scale to it if you use scale-aware devices.",
            "Parts written in the same key.", conf))
        outside = [(t, music.outside_key([n for cl in t.clips.values() for n in cl.notes], key["pc"], key["scale"]))
                   for t in c.tracks if t.role not in ("drums", "fx") and t.kind == "midi" and t.clips]
        for t, share in outside:
            if share > 0.25:
                out.append(_rec(
                    "mus.outside_key", "musical", "musical_observation",
                    "'%s' spends %d%% of its note time outside %s %s" % (t.name, round(share * 100), key["root"], key["scale"]),
                    [_midi("note durations outside the estimated scale", "tracks[%d].clips" % t.index)],
                    "Out-of-key notes are either colour you chose or clashes; both are worth knowing.",
                    "Listen to this part against the others; keep the notes you like, fix the ones that clash.",
                    "Intentional harmony.", "low" if conf == "low" else "medium", track_index=t.index, track=t.name))
        live = f["live_scale_setting"]
        if live and key["confidence"] != "low" and not live.lower().startswith("%s %s" % (key["root"].lower(), key["scale"])):
            out.append(_rec(
                "mus.scale_setting_differs", "musical", "musical_observation",
                "Live's Scale setting (%s) differs from the key the notes suggest" % live,
                [_meta("song root_note / scale_name = %s" % live, "song"),
                 _midi("estimate %s %s" % (key["root"], key["scale"]), "clips[*].notes")],
                "Scale-aware devices and Live 12's scale tools follow the Scale setting.",
                "Set Live's Scale to the song's key if you rely on it.", "Scale tools that agree with the music.",
                "low"))
    if c.used_scenes() and not c.by_role("bass") and any(t.clips for t in c.tracks if t.role != "drums"):
        lows = [t for t in c.tracks if t.kind == "midi" and (music.pitch_range([n for cl in t.clips.values() for n in cl.notes]) or (99, 99))[0] < 48]
        if not lows:
            out.append(_rec(
                "mus.no_low_part", "musical", "musical_observation", "No part plays below C3",
                [_meta("no track looks like a bass by name or device", "tracks[*]"),
                 _midi("lowest MIDI note on any track is at or above C3", "clips[*].notes")],
                "Most styles carry their foundation in a bass part; audio tracks may already cover it (not checked).",
                "If the low end feels empty when you listen, add a bass or a sub layer.", "A fuller foundation.", "low"))
    progs: Dict[str, List[Optional[str]]] = f["progressions"]
    by_track: Dict[str, List[tuple[Optional[str], ...]]] = {}
    for label, chords in progs.items():
        by_track.setdefault(label.split(" / scene")[0], []).append(tuple(chords))
    for name, loops in by_track.items():
        if len(loops) >= 3 and len(set(loops)) == 1:
            out.append(_rec(
                "mus.same_progression", "musical", "creative_suggestion",
                "'%s' plays the same progression (%s) in every scene" % (name, " ".join(ch or "-" for ch in loops[0])),
                [_midi("chords read per bar from %d clips" % len(loops), "tracks[%s].clips" % name)],
                "Many songs change harmony between sections (verse vs chorus) to mark them.",
                "Try a different progression or a new bass note under the same chords in one section.",
                "Sections that feel distinct.", "low"))
    return out


# ── technical context ────────────────────────────────────────────────────

def technical(c: ProjectContext) -> List[Recommendation]:
    out: List[Recommendation] = []
    for t in c.tracks:
        if t.kind == "midi" and not t.has_instrument() and t.clips:
            out.append(_rec(
                "tech.no_instrument", "technical", "technical_fact", "'%s' has MIDI clips but no instrument" % t.name,
                [_meta("%d clip(s); devices: %s" % (len(t.clips), ", ".join(d["name"] for d in t.devices) or "none"),
                       "tracks[%d].devices" % t.index)],
                "MIDI clips make no sound without an instrument (unless routed to another track, not checked).",
                "Load an instrument, or route the track's output to one.", "The part becomes audible.", "high",
                Automation(tool="insert_device", args={"track_index": t.index}), track_index=t.index, track=t.name))
        for d in t.devices:
            if d.get("origin") == "plugin" and int(d.get("parameter_count", 0)) <= 1:
                out.append(_rec(
                    "tech.plugin_no_parameters", "technical", "technical_fact",
                    "Plugin '%s' on '%s' exposes no parameters" % (d["name"], t.name),
                    [_meta("parameter_count %s" % d.get("parameter_count"), "tracks[%d].devices[%d]" % (t.index, d["index"]))],
                    "It may be missing, not authorized, or simply not configured; Live then cannot automate it.",
                    "Open it: if it shows as missing, reinstall or replace it; otherwise use Configure to expose parameters.",
                    "Automation and recall work.", "medium", track_index=t.index, track=t.name))
        if len(t.devices) > MAX_CHAIN:
            out.append(_rec(
                "tech.long_chain", "technical", "technical_fact", "'%s' has %d devices in its chain" % (t.name, len(t.devices)),
                [_meta(", ".join(d["name"] for d in t.devices), "tracks[%d].devices" % t.index)],
                "Long chains are harder to judge and cost CPU and latency (not measured here).",
                "Check each device does something you can hear; freeze or resample the track if it is finished.",
                "A lighter, clearer chain.", "medium", track_index=t.index, track=t.name))
        if t.solo:
            out.append(_rec(
                "tech.soloed", "technical", "technical_fact", "'%s' is soloed" % t.name,
                [_meta("solo = on", "tracks[%d].solo" % t.index)],
                "A forgotten solo silences the rest of the set when you play or export.", "Unsolo it when done.",
                "You hear (and export) the whole set.", "high", track_index=t.index, track=t.name))
    heavy = [(t.name, d["name"]) for t in c.tracks for d in t.devices if str(d["name"]).lower() in HEAVY]
    heavy += [(str(r.get("name")), d["name"]) for r in c.returns for d in r.get("devices", []) if str(d["name"]).lower() in HEAVY]
    total = sum(len(t.devices) for t in c.tracks) + sum(len(r.get("devices", [])) for r in c.returns)
    if len(heavy) >= 6 or total >= 60:
        out.append(_rec(
            "tech.many_heavy_devices", "technical", "musical_observation",
            "%d devices in the set, %d of them typically CPU-heavy" % (total, len(heavy)),
            [_meta("; ".join("%s on %s" % (d, t) for t, d in heavy[:8]) or "device count", "tracks[*].devices")],
            "These are counts, not a measurement: Live's CPU load is not readable here. Heavy devices are the usual "
            "first suspects when the set crackles.",
            "If you hear dropouts, move long reverbs to returns, freeze finished tracks or raise the buffer size.",
            "Fewer dropouts.", "low"))
    if not c.returns:
        out.append(_rec(
            "tech.no_returns", "technical", "creative_suggestion", "No return tracks",
            [_meta("0 return tracks", "return_tracks")],
            "Shared reverb and delay on returns use less CPU than one per track and glue parts into one space.",
            "Add a reverb and a delay return and send to them.", "A more coherent space, lighter CPU.", "medium"))
    return out


def not_checked(c: ProjectContext) -> List[NotChecked]:
    items = [
        NotChecked(check="missing media", reason="Live's API through this integration does not expose audio file paths or "
                   "their status; open the set's File Manager in Live to find missing files"),
        NotChecked(check="missing plugins", reason="Only hinted at: a plugin exposing no parameters may be missing; Live's "
                   "own missing-plugin notice is not readable"),
        NotChecked(check="CPU and disk load", reason="not readable through Live's API; device counts are reported instead"),
        NotChecked(check="routing", reason="track input and output routing are not read by this integration"),
        NotChecked(check="sound: tone, loudness, masking, phase, transients, mix balance",
                   reason="no audio is analyzed (see analyze_audio)"),
        NotChecked(check="audio clip content", reason="audio clips are counted, but their sound is not analyzed"),
    ]
    if c.truncated:
        items.append(NotChecked(check="clips beyond the first %d" % sum(len(t.clips) for t in c.tracks),
                                reason="the set is large; only the first clips were read"))
    for e in c.read_errors:
        items.append(NotChecked(check="part of the session", reason=e))
    return items


RULES: Dict[str, Callable[[ProjectContext], List[Recommendation]]] = {
    "organization": organization, "arrangement": arrangement, "musical": musical, "technical": technical}
_ORDER = {"technical_fact": 0, "musical_observation": 1, "creative_suggestion": 2}
_CONF = {"high": 0, "medium": 1, "low": 2}


def diagnose(c: ProjectContext, areas: Sequence[str] = ()) -> DoctorReport:
    unknown = [a for a in areas if a not in RULES]
    if unknown:
        raise ValueError("Unknown area(s) %s; choose from %s" % (", ".join(unknown), ", ".join(AREAS)))
    wanted = list(areas) or list(AREAS)
    f = facts(c)
    recs: List[Recommendation] = []
    for area in wanted:
        recs += musical(c, f) if area == "musical" else RULES[area](c)
    recs.sort(key=lambda r: (_ORDER[r.nature], _CONF[r.confidence], AREAS.index(r.area) if r.area in AREAS else 9))
    counts = Counter(r.nature for r in recs)
    summary = "%d finding(s): %d technical fact(s), %d musical observation(s), %d creative suggestion(s)." % (
        len(recs), counts["technical_fact"], counts["musical_observation"], counts["creative_suggestion"])
    return DoctorReport(summary=summary, facts=f, recommendations=recs, not_checked=not_checked(c), limits=LIMITS)


__all__ = ["AREAS", "LIMITS", "diagnose", "facts", "not_checked"]
