"""Music Coach and Project Doctor tools.

Analysis and coaching are read-only: they read the set through a view that has no way to change it.
Examples created in Live ("create_in_live") are separate plans that only add a new track, and they
wait for approval per mode like every other change.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Tuple

from mcp.server.fastmcp import FastMCP

from aca import profile
from aca.analysis import audio, doctor, music
from aca.analysis.context import ProjectContext, gather
from aca.coach import CoachError, LEVELS, advise, concepts, explain_concept, list_lessons, teach
from aca.coach import create
from aca.contracts.coach import AudioInput, Level
from aca.integrations.port import DawAdapter
from aca.mcp.results import Result, error, read_ok
from aca.mcp.service import SERVICE
from aca.mcp.tools.creative import MODE

READ_ONLY = "Read-only: nothing in the set was changed."


class ReadOnlyView:
    """The read methods of an adapter and nothing else (analysis can't change the project, even by mistake)."""

    def __init__(self, adapter: DawAdapter):
        self._a = adapter

    def overview(self) -> dict[str, Any]:
        return self._a.overview()

    def inspect(self, queries: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
        return self._a.inspect(queries)

    def clip_notes(self, track_index: int, clip_index: int) -> list[dict[str, Any]]:
        return self._a.clip_notes(track_index, clip_index)


def _level(level: str) -> Level | Result:
    if level:
        if level not in LEVELS:
            return error("input.invalid", "level must be one of %s" % ", ".join(LEVELS))
        return level  # type: ignore[return-value]
    prof, _ = profile.load()
    return prof.level or "beginner"


def _context(required: bool = True) -> Tuple[Optional[ProjectContext], Optional[DawAdapter], Optional[Result]]:
    live = SERVICE.connected()
    if isinstance(live, dict):
        return None, None, live if required else None
    adapter = live[0]
    try:
        return gather(ReadOnlyView(adapter)), adapter, None
    except Exception as e:  # noqa: BLE001
        failure = error("daw.rejected", "Could not read the session: %s" % e, category="daw", state="failed")
        return None, adapter, failure if required else None


def _clip(ctx: ProjectContext, track_index: int, clip_index: int) -> Tuple[Any, Any] | Result:
    t = ctx.track(track_index)
    if t is None:
        return error("input.invalid", "No track %d (the set has %d)" % (track_index, len(ctx.tracks)))
    clip = t.clips.get(clip_index)
    if clip is None:
        return error("input.invalid", "Track '%s' has no clip in slot %d (clips in %s)" % (
            t.name, clip_index, sorted(t.clips) or "no slots"))
    if not clip.is_midi:
        return error("analysis.unsupported", "Slot %d of '%s' is an audio clip; only MIDI notes can be read, its sound "
                     "is not analyzed" % (clip_index, t.name), category="capability", alternatives=["analyze_audio"])
    return t, clip


def _instrument(role: str) -> Tuple[str, str]:
    return ("808 Core Kit", "drums") if role in ("drums", "percussion") else ("Drift", "instruments")


def _create(adapter: Optional[DawAdapter], name: str, clips: List[Dict[str, Any]], role: str, mode: Optional[str],
            title: str, instrument: Optional[Tuple[str, str]] = None) -> Result:
    if adapter is None:
        live = SERVICE.connected()
        if isinstance(live, dict):
            return live
        adapter = live[0]
    count = len(adapter.session().track_names)
    reqs = create.new_track_requests(count, name, clips, instrument or _instrument(role))
    return SERVICE.change(reqs, mode, title=title)


def _attach(out: Result, data: Dict[str, Any], key: str = "lesson") -> Result:
    out["data"] = dict(out.get("data") or {}, **{key: data})
    return out


def register(mcp: FastMCP) -> None:
    @mcp.tool()
    def diagnose_project(areas: Optional[List[str]] = None, level: str = "") -> Result:
        """Project Doctor (read-only): organization (names, groups, order, empty/duplicate/redundant tracks),
        arrangement (section lengths, repetition, variation, activity, density, transitions, balance), musical
        context (tempo, meter, key estimate, chords, roles, development) and technical context (missing
        instruments, plugins without parameters, long chains, heavy devices). Each recommendation has its
        finding, evidence, why it matters, suggestion, benefit, confidence, nature (fact / observation /
        creative suggestion) and whether it can be automated. Lists what could not be checked."""
        lvl = _level(level)
        if isinstance(lvl, dict):
            return lvl
        ctx, _, failure = _context()
        if failure is not None or ctx is None:
            return failure or error("daw.rejected", "no session")
        try:
            report = doctor.diagnose(ctx, areas or [])
        except ValueError as e:
            return error("input.invalid", str(e))
        data = report.model_dump()
        data["next_steps"] = [r.suggestion for r in report.recommendations if r.confidence != "low"][:5] or [
            "The set looks organized; keep developing the arrangement"]
        if lvl == "beginner":
            data["recommendations"] = data["recommendations"][:10]
            data["shown"] = "the 10 most certain findings first; ask for an area to see more"
        return read_ok(report.summary + " " + READ_ONLY, data, warnings=[report.limits])

    @mcp.tool()
    def ask_coach(question: str, level: str = "") -> Result:
        """Ask the Music Coach ("my bass sounds muddy", "my groove feels stiff", "how do chord progressions
        work?"). The answer uses the open project (track roles, instruments, effects, notes, arrangement) and
        separates what was read from the session, what only listening or audio analysis could confirm, and
        general advice adapted to your level. Read-only."""
        lvl = _level(level)
        if isinstance(lvl, dict):
            return lvl
        ctx, _, _ = _context(required=False)
        try:
            answer = advise(question, ctx, lvl)
        except CoachError as e:
            return error("input.invalid", str(e))
        warnings = [answer.limits] + ([] if ctx is not None else ["Live is not connected: general advice only"])
        return read_ok("Coach (%s): %s." % (lvl, answer.understood_as), answer.model_dump(), warnings=warnings)

    @mcp.tool()
    def get_lesson(topic: str = "", level: str = "") -> Result:
        """A lesson adapted to your level (beginner: Live basics, MIDI and audio, clips and tracks, instruments and
        effects, drums, theory, progressions, structure, mixing; intermediate: groove, harmony, bass and drums,
        sound selection, transitions, automation, effects chains, mixing; advanced: routing, resampling, sound
        design, parallel processing, complex automation, dynamic arrangements, workflows). No topic lists them.
        Mentions your own project when Live is open. Also explains Live concepts: scenes, deactivated clips,
        locators, returns, sends, sidechain, warping, quantize, groove pool, racks, session vs arrangement."""
        lvl = _level(level)
        if isinstance(lvl, dict):
            return lvl
        if not topic.strip():
            rows = list_lessons()
            return read_ok("%d lessons." % len(rows), {"lessons": rows, "your_level": lvl})
        concept = explain_concept(topic)
        ctx, _, _ = _context(required=False)
        try:
            lesson = teach(topic, lvl, ctx)
        except CoachError as e:
            if concept is not None:
                return read_ok("Live concept: %s." % concept["topic"], {"concept": concept})
            return error("topic.unknown", str(e), alternatives=[x["id"] for x in list_lessons(lvl)] + sorted(concepts()))
        if concept is not None and concept["topic"] in topic.lower():
            lesson["concept"] = concept
        return read_ok("Lesson.", lesson)

    @mcp.tool()
    def explain_pattern(track_index: int = -1, clip_index: int = -1, pattern: str = "", level: str = "") -> Result:
        """Explain a MIDI pattern in plain words for your level: one of your clips (track_index, clip_index) or a
        library pattern (pattern="drums/one_drop"). Reads notes only, never the sound."""
        lvl = _level(level)
        if isinstance(lvl, dict):
            return lvl
        try:
            if pattern:
                return read_ok("Pattern %s." % pattern, create.explain_library_pattern(pattern, lvl))
            ctx, _, failure = _context()
            if failure is not None or ctx is None:
                return failure or error("daw.rejected", "no session")
            found = _clip(ctx, track_index, clip_index)
            if isinstance(found, dict):
                return found
            t, clip = found
            key = music.estimate_key(doctor.harmonic_notes(ctx))
            out = create.explain_notes(clip.notes, clip.length, ctx.bar_beats, t.role, lvl, key)
            out["clip"] = {"track": t.name, "slot": clip_index, "name": clip.name, "length_beats": clip.length}
            return read_ok("Explained '%s' slot %d. %s" % (t.name, clip_index, READ_ONLY), out)
        except (create.CreateError, ValueError) as e:
            return error("input.invalid", str(e))

    @mcp.tool(description="Show how a chord progression works: each chord's notes, job (home, moving away, tension) and "
              "tension, adapted to your level. Give progression + key + scale, or read one from your clip "
              "(track_index, clip_index). create_in_live=true adds a demo track with the chords (a plan to approve). " + MODE)
    def explain_progression(progression: str = "", key: str = "", scale: str = "major", track_index: int = -1,
                            clip_index: int = -1, level: str = "", create_in_live: bool = False,
                            mode: Optional[str] = None) -> Result:
        lvl = _level(level)
        if isinstance(lvl, dict):
            return lvl
        adapter = None
        source = "your words"
        if not progression:
            ctx, adapter, failure = _context()
            if failure is not None or ctx is None:
                return failure or error("daw.rejected", "no session")
            found = _clip(ctx, track_index, clip_index)
            if isinstance(found, dict):
                return found
            _, clip = found
            k = music.estimate_key(doctor.harmonic_notes(ctx))
            chords = music.chords_per_bar(clip.notes, ctx.bar_beats, clip.length)
            if k is None or not any(chords):
                return error("analysis.unsupported", "No chords could be read from that clip (it needs 3 or more notes "
                             "sounding together per bar)")
            progression = " ".join(music.roman(c, k["pc"], k["scale"]) for c in chords if c)
            key, scale = k["root"], k["scale"]
            source = "chords read from the clip's notes, key estimated (%s confidence)" % k["confidence"]
        try:
            lesson = create.progression_lesson(progression, key or "C", scale, lvl)
        except create.CreateError as e:
            return error("input.invalid", str(e))
        lesson["source"] = source
        if not create_in_live:
            return read_ok("Progression %s in %s." % (" ".join(lesson["progression"]), lesson["key"]), lesson)
        demo = lesson["demo"]
        out = _create(adapter, "Lesson: %s" % " ".join(lesson["progression"]),
                      [{"name": "Chords", "notes": demo["chords"], "length": demo["length"]},
                       {"name": "Chords + bass", "notes": demo["chords"] + demo["bass"], "length": demo["length"]}],
                      "chords", mode, "progression demo")
        return _attach(out, lesson)

    @mcp.tool(description="Teach a transition (build, fill, breakdown, drop, riser, filter_sweep) step by step for your "
              "level, using your arrangement when Live is open. create_in_live=true adds example clips on a new track "
              "(a plan to approve). " + MODE)
    def teach_transition(kind: str = "build", level: str = "", create_in_live: bool = False,
                         mode: Optional[str] = None) -> Result:
        lvl = _level(level)
        if isinstance(lvl, dict):
            return lvl
        ctx, adapter, _ = _context(required=create_in_live)
        try:
            lesson = create.transition_lesson(kind, lvl, ctx)
        except create.CreateError as e:
            return error("input.invalid", str(e))
        if not create_in_live:
            return read_ok("Transition: %s." % kind, lesson)
        if not lesson["demo"]:
            return _attach(error("analysis.unsupported", "There is no clip to create for '%s'; follow the steps in Live"
                                 % kind, alternatives=["teach_transition kind=build", "kind=fill", "kind=riser"]), lesson)
        clips = [{"name": k, "notes": v["notes"], "length": v["length"]} for k, v in lesson["demo"].items()]
        role = "drums" if kind in ("build", "fill") else "lead"
        return _attach(_create(adapter, "Lesson: %s" % kind, clips, role, mode, "%s example" % kind), lesson)

    @mcp.tool(description="An exercise for your level built from your current project (focus: drums, groove, harmony, "
              "arrangement). create_in_live=true sets it up on a new practice track, copying your material, never "
              "changing it (a plan to approve). " + MODE)
    def create_exercise(focus: str = "", level: str = "", create_in_live: bool = False, mode: Optional[str] = None) -> Result:
        lvl = _level(level)
        if isinstance(lvl, dict):
            return lvl
        ctx, adapter, _ = _context(required=create_in_live)
        ex = create.exercise(ctx, lvl, focus)
        if not create_in_live or not ex.get("setup"):
            note = "" if ex.get("setup") or not create_in_live else " Nothing to set up in Live for this one."
            return read_ok("Exercise: %s.%s" % (ex["title"], note), ex)
        setup = ex["setup"]
        role = "drums" if "Drum" in setup["name"] or ex["focus"] in ("drums", "groove") else "chords"
        inst = None
        if ctx is not None and setup.get("instrument_from") is not None:
            src = ctx.track(setup["instrument_from"])
            name = next((d["name"] for d in (src.devices if src else []) if d.get("type") in
                         ("instrument", "instrument_rack", "drum_machine")), None)
            inst = (name, "drums" if role == "drums" else "instruments") if name else None
        return _attach(_create(adapter, setup["name"], setup["clips"], role, mode, "exercise setup", inst), ex, "exercise")

    @mcp.tool()
    def analyze_audio(kind: str, file: str = "") -> Result:
        """Audio analysis (spectral, loudness, phase, masking, transients, mix). Answers honestly: it runs only
        when an audio analyzer is installed and a suitable exported audio file is given. None ships today, so
        this explains what is missing instead of guessing."""
        res = audio.request(kind, AudioInput(path=file) if file else None)
        if res.status != "completed":
            return error("analysis.unavailable", "%s analysis is not available: %s" % (kind, res.reason),
                         category="capability", detail=res.model_dump(),
                         alternatives=[res.how_to_enable] if res.how_to_enable else [])
        return read_ok("%s analysis by %s." % (kind, res.analyzer), res.model_dump())
