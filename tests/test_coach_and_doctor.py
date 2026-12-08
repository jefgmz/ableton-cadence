"""Music Coach and Project Doctor: level adaptation, context retrieval, evidence, accuracy, read-only
behavior, error handling and unsupported (audio) analysis."""

import copy
import re

import pytest

from aca import patterns as pl
from aca.analysis import audio, context, doctor, music
from aca.coach import CoachError, LEVELS, advise, find_lesson, lessons, match_symptom, teach
from aca.coach import create
from aca.contracts.coach import AudioAnalysisResult
from aca.integrations.fake import FakeAdapter, FakeClip, FakeDevice

LIB = pl.library()


def _render(pid, key="A", scale="minor", prog="i VI III VII", bars=4, var="A", **kw):
    return pl.render(LIB.get(pid), var, bars, pl.context(key, scale, prog, **kw))


def _set(fake, idx, name, slot, notes, length=16.0, instrument=True, kind=None):
    t = fake.tracks[idx]
    t.name = name
    if kind:
        t.kind = kind
    if instrument and not t.devices:
        t.devices.append(FakeDevice("Drift", 1))
    t.clips[slot] = FakeClip(name="%s %d" % (name, slot), length=length, notes=len(notes), note_list=list(notes))


@pytest.fixture
def band():
    """Drums, bass and keys in two scenes; scene 2 is an exact copy of scene 1."""
    f = FakeAdapter()
    drums, bass, keys = _render("drums/pop_backbeat"), _render("bass/root_eighths"), _render("chords/sustained")
    for slot in (0, 1):
        _set(f, 0, "Drums", slot, drums)
        _set(f, 1, "Bass", slot, bass)
        _set(f, 2, "Keys", slot, keys, kind="midi")
    f.scenes[0], f.scenes[1] = "Verse", "Chorus"
    return f


def _snapshot(f):
    return copy.deepcopy(([(t.name, [d.name for d in t.devices], {k: (c.length, list(c.note_list)) for k, c in t.clips.items()})
                           for t in f.tracks], [r.name for r in f.returns], list(f.scenes), f.tempo))


# ── context retrieval ────────────────────────────────────────────────────

def test_context_reads_tracks_clips_notes_scenes_and_roles(band):
    ctx = context.gather(band)
    assert [t.name for t in ctx.tracks][:3] == ["Drums", "Bass", "Keys"]
    assert ctx.scenes[:2] == ["Verse", "Chorus"] and ctx.used_scenes() == [0, 1]
    bass = ctx.track("Bass")
    assert bass.clips[0].length == 16.0 and bass.clips[0].notes and bass.role == "bass" and bass.role_source == "name"
    assert ctx.track("Keys").role == "chords"
    assert context.infer_role("Track 9", [], _render("bass/sub_long")) == ("bass", "register")
    assert context.infer_role("Track 9", [{"type": "drum_machine", "class_name": "DrumGroupDevice"}], []) == ("drums", "device")


def test_context_survives_read_failures():
    class Broken(FakeAdapter):
        def inspect(self, queries):
            raise RuntimeError("bridge hiccup")
    f = Broken()
    f.tracks[0].clips[0] = FakeClip("x", 4.0, 0)
    ctx = context.gather(f)
    assert ctx.read_errors and "bridge hiccup" in ctx.read_errors[0]
    report = doctor.diagnose(ctx)
    assert any("bridge hiccup" in n.reason for n in report.not_checked)


# ── analysis accuracy ────────────────────────────────────────────────────

@pytest.mark.parametrize("key, scale, prog", [("A", "minor", "i VI III VII"), ("C", "major", "I V vi IV"),
                                              ("D", "minor", "i iv v i"), ("G", "major", "I IV V I"),
                                              ("E", "minor", "i iv VI VII"), ("F", "major", "I vi IV V")])
def test_key_estimate_matches_the_written_key(key, scale, prog):
    notes = _render("chords/sustained", key, scale, prog) + _render("bass/root_eighths", key, scale, prog)
    est = music.estimate_key(notes)
    assert (est["root"], est["scale"]) == (key, scale)
    assert est["confidence"] in ("high", "medium")


def test_chords_per_bar_and_roman_numerals():
    notes = _render("chords/sustained", "C", "major", "I V vi IV")
    chords = music.chords_per_bar(notes, 4.0, 16.0)
    assert chords == ["C", "G", "Am", "F"]
    assert [music.roman(c, 0, "major") for c in chords] == ["I", "V", "vi", "IV"]
    assert music.roman("Bb", 0, "major") == "bVII"
    assert music.estimate_key(notes[:3]) is None                    # too little to judge


def test_rhythm_facts_are_exact():
    f = music.rhythm_facts(_render("drums/four_on_floor", bars=1), 4.0, 4.0)
    assert f["on_16th_grid"] == 1.0 and f["notes"] > 0
    kicks = [n for n in _render("drums/four_on_floor", bars=1) if n["pitch"] == 36]
    assert music.rhythm_facts(kicks, 4.0, 4.0)["on_beats"] == 1.0


# ── project doctor: evidence and rules ───────────────────────────────────

def _ids(report):
    return {r.id for r in report.recommendations}


def test_every_recommendation_is_complete_and_honest(band):
    from aca.mcp import server
    tools = set(server.mcp._tool_manager._tools)
    band.tracks[3].solo = True
    report = doctor.diagnose(context.gather(band))
    assert report.read_only is True and report.recommendations
    for r in report.recommendations:
        assert r.finding and r.evidence and r.why_it_matters and r.suggestion and r.expected_benefit
        assert r.confidence in ("high", "medium", "low")
        assert r.nature in ("technical_fact", "musical_observation", "creative_suggestion")
        assert r.automatable == (r.automation is not None)
        if r.automation:
            assert r.automation.tool in tools, r.automation.tool
        assert all(e.kind != "audio_analysis" for e in r.evidence)      # no audio was analyzed
    natures = [r.nature for r in report.recommendations]
    assert natures == sorted(natures, key=["technical_fact", "musical_observation", "creative_suggestion"].index)
    assert {n.check for n in report.not_checked} >= {"missing media", "CPU and disk load"}


def test_doctor_rules_fire_on_their_evidence(band):
    f = band
    f.tracks[3].kind = "midi"
    f.tracks[3].name = "Keys"                                           # duplicate name, empty
    f.tracks[1].clips[1] = FakeClip("short", 8.0, 1, note_list=_render("bass/root_eighths", bars=2))
    f.tracks[2].devices = [FakeDevice("Drift", 1)] + [FakeDevice("EQ Eight", 2) for _ in range(9)]
    report = doctor.diagnose(context.gather(f))
    ids = _ids(report)
    assert {"org.duplicate_names", "org.empty_tracks", "arr.mixed_clip_lengths", "tech.long_chain",
            "mus.key_estimate", "arr.session_only"} <= ids
    key = next(r for r in report.recommendations if r.id == "mus.key_estimate")
    assert "A minor" in key.finding and key.evidence[0].kind == "midi_content"
    assert report.facts["key_estimate"]["root"] == "A"
    assert report.facts["progressions"]["Keys / scene 1"] == ["Am", "F", "C", "G"]


def test_repetition_and_static_parts_are_observed(band):
    for slot in (2,):
        for i, pid in ((0, "drums/pop_backbeat"), (1, "bass/root_eighths"), (2, "chords/sustained")):
            _set(band, i, band.tracks[i].name, slot, _render(pid))
    ids = _ids(doctor.diagnose(context.gather(band)))
    assert {"arr.identical_scenes", "arr.static_part", "arr.flat_density", "mus.same_progression"} <= ids


def test_technical_facts(band):
    band.tracks[0].devices = []                                        # MIDI clips, no instrument
    report = doctor.diagnose(context.gather(band), ["technical"])
    rec = next(r for r in report.recommendations if r.id == "tech.no_instrument")
    assert rec.nature == "technical_fact" and rec.confidence == "high" and rec.automation.tool == "insert_device"
    assert all(r.area == "technical" for r in report.recommendations)


def test_redundant_double_and_outside_key(band):
    _set(band, 3, "Keys Copy", 0, _render("chords/sustained"), kind="midi")
    _set(band, 3, "Keys Copy", 1, _render("chords/sustained"), kind="midi")
    report = doctor.diagnose(context.gather(band))
    assert "org.redundant_tracks" in _ids(report)
    chromatic = [{"pitch": p, "start_time": i * 0.5, "duration": 0.5, "velocity": 100} for i, p in enumerate([61, 63, 66, 68, 70] * 4)]
    band.tracks[3].clips = {0: FakeClip("weird", 16.0, len(chromatic), note_list=chromatic)}
    band.tracks[3].name = "Lead"
    outside = [r for r in doctor.diagnose(context.gather(band)).recommendations if r.id == "mus.outside_key"]
    assert outside and "Lead" in outside[0].finding


def test_empty_set_and_unknown_area():
    report = doctor.diagnose(context.gather(FakeAdapter()))
    assert "arr.no_material" in _ids(report) and "org.empty_tracks" in _ids(report)
    with pytest.raises(ValueError):
        doctor.diagnose(context.gather(FakeAdapter()), ["vibes"])


# ── read-only ────────────────────────────────────────────────────────────

def test_analysis_and_coaching_never_change_the_project(band):
    before = _snapshot(band)
    ctx = context.gather(band)
    doctor.diagnose(ctx)
    advise("my bass sounds muddy", ctx, "advanced")
    advise("this is boring", ctx, "beginner")
    teach("groove", "intermediate", ctx)
    create.explain_notes(ctx.track("Drums").clips[0].notes, 16.0, 4.0, "drums", "advanced")
    create.improve_groove(ctx.track("Drums").clips[0].notes, 16.0, 4.0, "ghost_notes", "drums")
    create.exercise(ctx, "intermediate")
    assert band.calls == [] and _snapshot(band) == before


def test_read_only_view_exposes_no_way_to_change_anything():
    from aca.mcp.tools.coach import ReadOnlyView
    view = ReadOnlyView(FakeAdapter())
    assert not hasattr(view, "execute") and not hasattr(view, "browse")
    assert {m for m in dir(view) if not m.startswith("_")} == {"overview", "inspect", "clip_notes"}


# ── music coach: levels and context ──────────────────────────────────────

def test_curriculum_covers_every_level_and_topic():
    ids = {x["id"]: x["level"] for x in lessons()}
    beginner = {"ableton_basics", "midi_audio", "clips_tracks", "instruments_effects", "drum_programming",
                "music_theory_basics", "chord_progressions", "song_structure", "mixing_basics"}
    intermediate = {"groove_development", "harmonic_development", "bass_drum_interaction", "sound_selection",
                    "arrangement_transitions", "automation", "effects_chains", "mixing_techniques"}
    advanced = {"advanced_routing", "resampling", "sound_design", "parallel_processing", "complex_automation",
                "dynamic_arrangements", "production_workflows"}
    assert {k for k, v in ids.items() if v == "beginner"} == beginner
    assert {k for k, v in ids.items() if v == "intermediate"} == intermediate
    assert {k for k, v in ids.items() if v == "advanced"} == advanced
    for x in lessons():
        assert x["steps"] and x["example"] and set(x["see_also"]) <= set(ids)


def test_beginner_lessons_use_plain_language():
    jargon = {"lufs", "transient", "sidechain", "parallel", "dynamic eq", "oversampling", "phase", "modulation"}
    for x in lessons():
        if x["level"] != "beginner":
            continue
        text = (x["summary"] + " " + " ".join(x["steps"])).lower()
        assert not [w for w in jargon if w in text], x["id"]
        sentences = [s for s in re.split(r"[.!?]", x["summary"]) if s.strip()]
        assert sum(len(s.split()) for s in sentences) / len(sentences) < 26, x["id"]


def test_lessons_adapt_to_the_level():
    adv_for_beginner = teach("parallel processing", "beginner")
    assert "advanced material" in adv_for_beginner["note"] and len(adv_for_beginner["steps"]) <= 3
    basic_for_advanced = teach("drum programming", "advanced")
    assert "short version" in basic_for_advanced["note"] and len(basic_for_advanced["steps"]) <= 2
    assert basic_for_advanced["go_further"]
    same = teach("groove_development", "intermediate")
    assert "note" not in same and len(same["steps"]) == 4
    assert find_lesson("how do I resample my synth").get("id") == "resampling"


def test_coach_answers_adapt_to_level_and_cite_the_project(band):
    ctx = context.gather(band)
    answers = {lvl: advise("my bass sounds muddy", ctx, lvl) for lvl in LEVELS}
    assert len({tuple(a.suggestions) for a in answers.values()}) == 3
    a = answers["intermediate"]
    assert a.understood_as.startswith("a low end")
    kinds = {e.kind for c in a.considerations for e in c.evidence}
    assert {"producer_statement", "session_metadata", "midi_content"} <= kinds and "audio_analysis" not in kinds
    text = " ".join(c.observation for c in a.considerations)
    assert "'Bass'" in text and "Drift" in text and "EQ on the track: none" in text
    assert a.needs_audio and all("needs listening" in n for n in a.needs_audio)
    assert "can't hear" in a.limits


def test_coach_finds_the_track_the_question_names(band):
    ctx = context.gather(band)
    a = advise("the Keys feel stiff and robotic", ctx, "beginner")
    assert match_symptom("the Keys feel stiff and robotic").id == "stiff"
    assert any("'Keys'" in c.observation for c in a.considerations)
    assert any(t.tool == "improve_groove" for t in a.try_in_live)


def test_coach_without_a_project_says_so():
    a = advise("mi mezcla suena embarrada", None, "beginner")
    assert a.understood_as.startswith("a low end")
    assert any(e.kind == "general_knowledge" for c in a.considerations for e in c.evidence)
    lesson_answer = advise("how does automation work", None, "intermediate")
    assert lesson_answer.lesson == "automation"
    with pytest.raises(CoachError):
        advise("   ", None, "beginner")
    with pytest.raises(CoachError):
        advise("qwzx plorf", None, "beginner")


# ── learning through creation ────────────────────────────────────────────

def test_improve_groove_focuses():
    notes = _render("drums/pop_backbeat", bars=2)
    flat = [dict(n, velocity=100) for n in notes]
    acc, changes = create.improve_groove(flat, 8.0, 4.0, "accents", "drums")
    assert music.rhythm_facts(acc, 4, 8)["velocity_spread"] > 10 and changes
    ghosts, _ = create.improve_groove(notes, 8.0, 4.0, "ghost_notes", "drums", amount=1.0)
    assert len(ghosts) > len(notes) and min(n["velocity"] for n in ghosts) < 50
    swung, _ = create.improve_groove(_render("drums/four_on_floor", "A", var="B", bars=1), 4.0, 4.0, "swing", "drums", 1.0)
    assert music.rhythm_facts(swung, 4, 4)["on_16th_grid"] < 1.0
    human, _ = create.improve_groove(notes, 8.0, 4.0, "humanize", "drums", 1.0, seed=3)
    assert all(abs(h["start_time"] - n["start_time"]) < 0.02 for h, n in zip(human, sorted(notes, key=lambda n: (n["start_time"], n["pitch"]))))
    varied, _ = create.improve_groove(notes, 8.0, 4.0, "variation", "drums")
    assert all(n["start_time"] < 8.0 for n in varied)
    with pytest.raises(create.CreateError):
        create.improve_groove(notes, 8.0, 4.0, "ghost_notes", "bass")
    with pytest.raises(create.CreateError):
        create.improve_groove(notes, 8.0, 4.0, "cowbell", "drums")


def test_progression_lesson_by_level():
    beg = create.progression_lesson("I V vi IV", "C", "major", "beginner")
    assert beg["explanation"][0] == "C (I): home (rest)" and "softer rest" in beg["explanation"][2]
    adv = create.progression_lesson("I V vi IV", "C", "major", "advanced")
    assert any("Common tones" in line for line in adv["explanation"])
    assert beg["demo"]["length"] == 16.0 and len(beg["demo"]["bass"]) == 4
    with pytest.raises(create.CreateError):
        create.progression_lesson("I Q", "C", "major", "beginner")


def test_transition_lessons_and_demos(band):
    build = create.transition_lesson("build", "intermediate")
    snare = build["demo"]["Snare Build"]["notes"]
    first_bar = [n for n in snare if n["start_time"] < 4]
    last_bar = [n for n in snare if n["start_time"] >= 12]
    assert len(last_bar) > len(first_bar) and all(n["start_time"] < 16 for n in snare)
    assert create.transition_lesson("filter_sweep", "advanced")["manual"]
    drop = create.transition_lesson("drop", "beginner", context.gather(band))
    assert drop["in_your_project"] and not drop["demo"]
    with pytest.raises(create.CreateError):
        create.transition_lesson("teleport", "beginner")


def test_exercises_use_the_project(band):
    ctx = context.gather(band)
    ex = create.exercise(ctx, "beginner", "drums")
    assert ex["based_on"]["track"] == "Drums" and ex["setup"]["clips"][0]["notes"]
    assert create.exercise(ctx, "advanced", "arrangement")["based_on"]["parts_per_scene"]
    assert "A minor" in create.exercise(ctx, "intermediate", "harmony")["title"]
    assert create.exercise(None, "beginner")["based_on"]["example"]


def test_new_track_requests_only_create():
    reqs = create.new_track_requests(7, "Lesson", [{"notes": [], "length": 4.0}, {"notes": [], "length": 8.0}], ("Drift", "instruments"))
    assert [r["op"] for r in reqs] == ["track.create_midi", "track.set_properties", "device.load",
                                       "clip.create_with_notes", "clip.create_with_notes"]
    assert all(r["args"].get("track_index", 7) == 7 for r in reqs)


# ── audio analysis roadmap ───────────────────────────────────────────────

@pytest.fixture
def no_analyzers():
    audio.unregister_all()
    yield
    audio.unregister_all()


def test_no_audio_analysis_is_claimed_without_an_analyzer(no_analyzers):
    for kind in ("spectral", "loudness", "phase", "masking", "transients", "mix"):
        res = audio.request(kind)
        assert res.status == "unavailable" and res.how_to_enable and not res.metrics
    assert audio.request("vibe_check").status == "unavailable"


def test_registered_analyzer_is_used_only_with_real_audio(no_analyzers, tmp_path):
    class Loudness:
        name = "test-loudness"
        kinds = {"loudness"}

        def analyze(self, a, kind):
            return AudioAnalysisResult(kind=kind, status="completed", analyzer=self.name, metrics={"lufs": -9.1})

    class Empty(Loudness):
        name = "empty"
        kinds = {"phase"}

        def analyze(self, a, kind):
            return AudioAnalysisResult(kind=kind, status="completed", analyzer=self.name)

    audio.register(Loudness())
    audio.register(Empty())
    from aca.contracts.coach import AudioInput
    assert audio.request("loudness").status == "unavailable"                         # no audio given
    assert audio.request("loudness", AudioInput(path=str(tmp_path / "nope.wav"))).status == "unavailable"
    wav = tmp_path / "mix.wav"
    wav.write_bytes(b"RIFF")
    done = audio.request("loudness", AudioInput(path=str(wav)))
    assert done.status == "completed" and done.metrics == {"lufs": -9.1}
    assert audio.request("phase", AudioInput(path=str(wav))).status == "failed"      # no measurements, no claim
    assert audio.request("spectral", AudioInput(path=str(wav))).status == "unavailable"


def test_key_mode_is_unclear_without_a_third():
    fifths = [{"pitch": p, "start_time": i * 0.5, "duration": 0.5, "velocity": 100}
              for i, p in enumerate([45, 52, 59, 50] * 6)]                  # A, E, B, D: no C or C#
    est = music.estimate_key(fifths)
    assert est["root"] == "A" and est["mode_unclear"] and est["confidence"] == "low"
