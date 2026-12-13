"""Musical quality rules: voicing, feel (swing, humanisation), phrasing, ensemble, and fitting a part to the set.

These are the rules a player would apply without thinking; the tests check the rules, not taste. Whether the
result sounds good is still decided by ear (DECISIONS D12).
"""

import pytest

from aca import patterns as pl
from aca.analysis import context, fit
from aca.compose import SLOTS, ensemble, generate_part, make_context
from aca.contracts.music import KeySpec
from aca.integrations.fake import FakeAdapter, FakeClip, FakeDevice
from aca.midi import patterns as mp
from aca.planner import plan_from_text
from aca.rhythm import feel
from aca.styles import library as styles
from aca.theory import voicing
from aca.theory.core import chord_from_numeral

LIB = pl.library()


def _chords(prog, key="D", scale="major"):
    return [chord_from_numeral(n, key, scale)["pitches"] for n in prog]


def _groups(notes):
    out = {}
    for n in notes:
        out.setdefault(round(n["start_time"], 2), []).append(n["pitch"])
    return {k: sorted(v) for k, v in out.items()}


# ── voicing ──────────────────────────────────────────────────────────────

@pytest.mark.parametrize("prog, key, scale", [
    (["Imaj7", "ii7", "Imaj7", "IVmaj7"], "D", "major"), (["ii7", "V7", "Imaj7", "vi7"], "C", "major"),
    (["i", "VI", "III", "VII"], "A", "minor"), (["i7", "iv7", "VIImaj7", "IIImaj7"], "E", "minor"),
    (["Imaj7", "IVmaj7", "iii7", "vi7"], "F", "major")])
@pytest.mark.parametrize("style, bass", [("close", False), ("close", True), ("spread", False)])
def test_voicings_have_no_clusters_and_respect_low_limits(prog, key, scale, style, bass):
    for v in voicing.lead(_chords(prog, key, scale), 50, 76, style, bass):
        assert not voicing.has_cluster(v), v
        assert voicing.respects_low_limits(v), v


def test_the_dmaj7_cluster_from_the_live_test_is_gone():
    """The first reggae test voiced Dmaj7 as A3-C#4-D4-F#4 (a half step at the bottom)."""
    notes = pl.render(LIB.get("chords/offbeat_stabs"), "A", 4, pl.context("D", "major", "Imaj7 ii7 Imaj7 IVmaj7"))
    for chord in _groups(notes).values():
        assert not voicing.has_cluster(chord), chord


def test_third_and_seventh_are_always_kept_and_the_root_goes_first_over_a_bass():
    for chord in _chords(["Imaj7", "ii7", "V7", "vi7"]):
        for v in voicing.lead([chord], 52, 76, "close", bass_present=True):
            pcs = {p % 12 for p in v}
            assert chord[1] % 12 in pcs and chord[3] % 12 in pcs
    over_bass = voicing.lead(_chords(["Imaj7"]), 52, 76, "close", bass_present=True)[0]
    assert 2 not in {p % 12 for p in over_bass}            # D dropped: the bass plays it


def test_voice_leading_moves_less_than_root_position_blocks():
    prog = _chords(["I", "vi", "IV", "V"], "C")
    led = voicing.lead(prog, 52, 76)
    blocks = [sorted(p % 12 + 60 for p in c) for c in prog]
    def motion(seq):
        return sum(sum(abs(a - b) for a, b in zip(x, y)) for x, y in zip(seq, seq[1:] + seq[:1]) if len(x) == len(y))
    assert motion(led) < motion(blocks)


def test_voicing_is_deterministic():
    prog = _chords(["Imaj7", "ii7", "Imaj7", "IVmaj7"])
    assert voicing.lead(prog) == voicing.lead(prog)


# ── feel ─────────────────────────────────────────────────────────────────

def test_swing_moves_only_the_off_subdivision_and_matches_drum_machine_percentages():
    assert feel.swing_time(1.0, 1.0) == 1.0 and feel.swing_time(0.5, 1.0) == 0.5
    assert feel.swing_time(0.25, 1.0) == pytest.approx(1 / 3)             # full triplet
    assert feel.swing_time(0.25, 0.3) == pytest.approx(0.25 + 0.3 * 0.25 / 3)
    assert feel.swing_percent(0) == 50 and feel.swing_percent(1) == 67
    assert feel.from_percent(58) == pytest.approx(0.48, abs=0.01)
    assert feel.swing_time(0.5, 1.0, unit=0.5) == pytest.approx(2 / 3)    # eighth-note swing


def test_swung_notes_do_not_overlap_and_keep_order():
    notes = [{"pitch": 42, "start_time": i * 0.25, "duration": 0.24, "velocity": 90} for i in range(16)]
    swung = feel.apply_swing(notes, 1.0)
    for a, b in zip(swung, swung[1:]):
        assert a["start_time"] < b["start_time"]
        assert a["start_time"] + a["duration"] <= b["start_time"] + 1e-6


def test_humanize_keeps_chords_together_and_beats_in_place():
    chord = [{"pitch": p, "start_time": t, "duration": 0.2, "velocity": 90} for t in (0.5, 1.0, 1.75) for p in (60, 64, 67)]
    out = feel.humanize(chord, 1.0, seed=3)
    starts = _groups(out)
    assert len(starts) == 3                                                # each chord still starts as one
    assert 1.0 in starts                                                   # the beat stays on the beat
    assert feel.humanize(chord, 1.0, seed=3) == out                        # seeded


def test_trim_overlaps_shortens_same_pitch_collisions():
    out = feel.trim_overlaps([{"pitch": 42, "start_time": 0.0, "duration": 0.6, "velocity": 90},
                              {"pitch": 42, "start_time": 0.5, "duration": 0.2, "velocity": 90}])
    assert out[0]["start_time"] + out[0]["duration"] <= 0.5


# ── pattern library: phrasing, accents, feel ─────────────────────────────

def test_auto_phrase_answers_every_fourth_bar_and_respects_patterns_that_must_not_alternate():
    assert pl.phrase_plan(LIB.get("chords/skank"), "A", 8) == ["A", "A", "A", "B"] * 2
    assert pl.phrase_plan(LIB.get("chords/skank"), "A", 2) == ["A", "A"]
    assert pl.phrase_plan(LIB.get("chords/skank"), "A", 8, "loop") == ["A"] * 8
    assert pl.phrase_plan(LIB.get("chords/skank"), "A", 4, "AB") == ["A", "B", "A", "B"]
    assert pl.phrase_plan(LIB.get("percussion/clave_son"), "A", 8) == ["A"] * 4    # 3-2 never flips to 2-3
    with pytest.raises(pl.PatternError):
        pl.phrase_plan(LIB.get("chords/skank"), "A", 4, "AZ")


def test_hats_lean_on_the_beat():
    notes = pl.render(LIB.get("drums/one_drop"), "A", 1, pl.context(humanize=0.0, swing=0.0))
    hats = {n["start_time"]: n["velocity"] for n in notes if n["pitch"] == pl.GM_VOICES["hat_closed"]}
    assert hats[0.0] > hats[0.5]


def test_patterns_bring_their_own_swing_and_the_context_overrides_it():
    p = LIB.get("chords/organ_bubble")
    assert pl.feel_for(p, pl.context()).swing == 0.3
    assert pl.feel_for(p, pl.context(swing=0.0)).swing == 0.0
    straight = pl.render(p, "A", 1, pl.context(swing=0.0, humanize=0.0))
    swung = pl.render(p, "A", 1, pl.context(humanize=0.0))
    assert {n["start_time"] for n in straight} != {n["start_time"] for n in swung}
    assert 0.5 in {n["start_time"] for n in swung}                         # the off-beat eighth stays put


def test_every_builtin_pattern_still_validates_and_renders_clean():
    for pid, p in LIB.patterns.items():
        assert not pl.validate_pattern(p), pid
        meter = tuple(p.get("meters", [[4, 4]])[0])
        notes = pl.render(p, pl.variation_names(p)[0], 8, pl.context("A", "minor", "i VI III VII", meter=meter))
        length = pl.clip_length(8, meter)
        assert all(0 <= n["start_time"] < length for n in notes), pid
        if p["role"] == "chords":
            for c in _groups(notes).values():
                if len(c) >= 3:
                    assert not voicing.has_cluster(c), (pid, c)


# ── compose: bass, phrase endings, ensemble ──────────────────────────────

def test_bass_roots_move_by_the_nearest_octave():
    tl = mp.chord_timeline("I ii IV V", "D", "major", 4)
    roots = mp.bass_roots(tl)
    assert all(abs(a - b) <= 7 for a, b in zip(roots, roots[1:]))
    assert all(28 <= r <= 45 for r in roots)


def test_bass_walks_into_the_next_phrase():
    tl = mp.chord_timeline("I IV V I", "C", "major", 8)
    notes = mp.render_bass("root_quarters", tl, "C", "major")
    pickup = [n for n in notes if n["start_time"] == 15.5]
    assert pickup and pickup[0]["pitch"] % 12 in (11, 0 - 1 + 12)          # B: the step below the next C


def test_comping_parts_interlock_instead_of_doubling():
    prof = styles().resolve("reggae", "reggae_fusion")
    parts = ensemble([("chords", None, "Chords"), ("keys", "broken", "Rhodes"), ("keys", "bubble", "Organ")], prof,
                     priority=[1, 0, 2])
    styles_by_name = {p.name: p.style for p in parts}
    assert styles_by_name["Organ"] == "bubble"                              # the genre's own part keeps its style
    taken = [set(SLOTS[p.style]) - {"downbeat"} for p in parts]
    for i in range(len(taken)):
        for j in range(i + 1, len(taken)):
            assert not taken[i] & taken[j], styles_by_name


def test_chords_may_drop_their_root_only_over_a_bass():
    dmaj7 = _chords(["Imaj7"])[0]
    alone = voicing.candidates(dmaj7, 52, 76, "close", bass_present=False)
    band = voicing.candidates(dmaj7, 52, 76, "close", bass_present=True)
    assert all(2 in {p % 12 for p in v} for v in alone)
    assert any(2 not in {p % 12 for p in v} for v in band)


def test_parts_of_a_piece_know_about_the_bass():
    prof = styles().resolve("reggae")
    ctx = make_context(prof, KeySpec(root="D", scale="major"), ["Imaj7", "ii7"], 1)
    from dataclasses import replace
    band = generate_part("chords", prof, replace(ctx, roles=("bass", "chords")), 2, style="skank")
    assert band.notes and all(n.pitch >= 52 for n in band.notes)


# ── planner: the parts the words asked for ───────────────────────────────

def test_two_instruments_for_one_role_get_a_track_each():
    plan, _, _ = plan_from_text("quiero un track de reggae fusion con rhodes, organo, guitarra y vientos en D mayor")
    names = [t.name for t in plan.tracks]
    assert "Rhodes" in names and "Organ" in names
    organ = next(t for t in plan.tracks if t.name == "Organ")
    assert organ.instrument.preferred[0].startswith("Organ")
    assert any("bubble" in p.description for p in organ.patterns.values())
    lead = next(t for t in plan.tracks if t.role == "lead")
    assert lead.instrument.preferred[0] == "Basic Silk Horns"                # "vientos" asked for horns


@pytest.mark.parametrize("text", ["roots reggae song in D minor", "deep house loop in A minor", "neo soul loop",
                                  "jazz head in F", "lofi hip hop beat with rhodes", "happy pop song in G major",
                                  "experimental idm loop in 7/8", "dark cinematic loop in 6/8"])
def test_plans_have_clean_voicings_and_one_shared_feel(text):
    plan, _, _ = plan_from_text(text, seed=7)
    bad = [c for c in plan.validation["checks"] if c["area"] in ("voicing", "feel") and c["status"] != "pass"]
    assert not bad, bad


# ── fitting a part to the set ────────────────────────────────────────────

def _band():
    f = FakeAdapter(browser={"Drift": 1, "Organ Soft.adv": 1, "808 Core Kit.adg": 1})
    f.root_note, f.scale_name = 2, "Major"                                 # D major in Live
    keys = pl.render(LIB.get("chords/sustained"), "A", 8, pl.context("D", "major", "Imaj7 ii7 Imaj7 IVmaj7"))
    bass = pl.render(LIB.get("bass/root_eighths"), "A", 8, pl.context("D", "major", "I ii I IV"))
    for slot, scene in ((0, "Intro"), (1, "Hook"), (2, "Verse")):
        f.tracks[0].name, f.tracks[1].name = "Keys", "Bass"
        f.tracks[0].devices = [FakeDevice("Drift", 1)]
        f.tracks[1].devices = [FakeDevice("Drift", 1)]
        f.tracks[0].clips[slot] = FakeClip(name="k", length=32.0, notes=len(keys), note_list=list(keys))
        f.tracks[1].clips[slot] = FakeClip(name="b", length=32.0, notes=len(bass), note_list=list(bass))
        f.scenes[slot] = scene
    return f


def test_set_key_and_scene_harmony_come_from_the_set():
    ctx = context.gather(_band())
    assert fit.set_key(ctx)[:2] == ("D", "major")
    fits = fit.fit_scenes(ctx, [0, 1, 2], ("D", "major"), 4, exclude_track=None)
    assert [f.kind for f in fits] == ["intro", "hook", "verse"]
    assert fits[1].bars == 8 and fits[1].progression[:4] == ("Imaj7", "ii7", "Imaj7", "IVmaj7")
    assert fits[1].source.startswith("Keys")
    assert fits[0].velocity_scale < fits[2].velocity_scale < fits[1].velocity_scale


def test_scenes_without_chords_take_the_songs_and_a_bass_line_reads_as_the_keys_own_chords():
    f = _band()
    bass = pl.render(LIB.get("bass/root_eighths"), "A", 4, pl.context("D", "major", "I ii I IV"))
    f.tracks[1].clips[3] = FakeClip(name="b", length=16.0, notes=len(bass), note_list=list(bass))   # outro: bass only
    f.tracks[2].kind = "midi"
    f.tracks[2].name = "Drums"
    f.tracks[2].clips[4] = FakeClip(name="d", length=16.0, notes=1, note_list=[
        {"pitch": 36, "start_time": 0.0, "duration": 0.25, "velocity": 100}])                       # drums only
    f.scenes[3], f.scenes[4] = "Outro", "Intro 2"
    ctx = context.gather(f)
    assert fit.scene_harmony(ctx, 3, ("D", "major"))[0] == ("I", "ii", "I", "IV")                     # ii, not II
    fits = {x.scene: x for x in fit.fit_scenes(ctx, [3, 4], ("D", "major"), 4)}
    assert fits[3].progression[:4] == ("Imaj7", "ii7", "Imaj7", "IVmaj7") and "follows" in fits[3].source
    assert fits[4].progression[:4] == ("Imaj7", "ii7", "Imaj7", "IVmaj7") and "no chords" in fits[4].source


def test_section_kinds_read_spanish_and_english_names():
    assert fit.section_kind("Coro 2") == "hook" and fit.section_kind("Estrofa") == "verse"
    assert fit.section_kind("Drop") == "hook" and fit.section_kind("Scene 4") == "section"


# ── the generate_part tool against a fake Live ───────────────────────────

@pytest.fixture
def band_live(monkeypatch, tmp_path):
    import aca.mcp.server  # noqa: F401 - registers the tools
    from aca.mcp.service import SERVICE
    monkeypatch.setenv("ACA_DATA_DIR", str(tmp_path))
    f = _band()
    monkeypatch.setattr(SERVICE, "adapter_factory", lambda: f)
    SERVICE.last = None
    return f


def _tool(name, **kw):
    import aca.mcp.server as server
    return server.mcp._tool_manager._tools[name].fn(**kw)


def test_one_plan_writes_a_part_into_every_scene_with_each_scenes_chords(band_live):
    out = _tool("generate_part", pattern="chords/organ_bubble", scenes="all",
                write_to={"new_track": "Organ", "instrument": "Organ Soft"})
    assert out["state"] == "awaiting_approval", out
    gen = out["data"]["generated"]
    assert gen["key"] == "D major" and any("song's key" in c for c in gen["context"])
    assert [c["slot"] for c in gen["clips"]] == [0, 1, 2] and all(c["bars"] == 8 for c in gen["clips"])
    assert gen["clips"][1]["progression"].startswith("Imaj7 ii7 Imaj7 IVmaj7")
    assert gen["clips"][0]["phrase"] == "loop" and gen["clips"][1]["phrase"] == "auto"    # intro plays plainer
    assert gen["voicing"] == "rootless over the bass" and gen["feel"]["swing_percent"] == 55
    done = _tool("execute_production_plan", operation_id=out["operation_id"])
    assert done["success"], done
    organ = band_live.tracks[-1]
    assert organ.name == "Organ" and sorted(organ.clips) == [0, 1, 2]
    assert [d.name for d in organ.devices] == ["Organ Soft"]


def test_occupied_slots_are_skipped_never_overwritten(band_live):
    band_live.tracks[2].kind = "midi"
    band_live.tracks[2].clips[1] = FakeClip(name="mine", length=8.0, notes=1,
                                            note_list=[{"pitch": 60, "start_time": 0.0, "duration": 1.0, "velocity": 90}])
    out = _tool("generate_part", pattern="bass/one_drop", scenes=[0, 1, 2], write_to={"track_index": 2})
    gen = out["data"]["generated"]
    assert [c["slot"] for c in gen["clips"]] == [0, 2] and gen["skipped_occupied"] == [2]
    assert any("left alone" in w for w in out["warnings"])
    _tool("execute_production_plan", operation_id=out["operation_id"])
    assert band_live.tracks[2].clips[1].name == "mine"


def test_without_live_the_part_is_only_previewed_in_the_given_key():
    out = _tool("generate_part", pattern="chords/skank", key="A", scale="minor", progression="i iv", bars=8)
    assert out["success"] and out["data"]["key"] == "A minor" and out["data"]["notes"]
    assert out["data"]["clips"][0]["phrase"] == "auto"


# ── Latin and Caribbean styles (D28) ─────────────────────────────────────

NEW_STYLES = ["salsa en La menor", "salsa en Do mayor", "cumbia en Sol mayor", "cumbia en La menor",
              "bolero romantico en Do mayor", "bachata en Mi menor", "ska en Si bemol mayor", "rocksteady en G"]


@pytest.mark.parametrize("text", NEW_STYLES)
@pytest.mark.parametrize("seed", [1, 7, 13])
def test_new_styles_plan_without_failures(text, seed):
    plan, _, _ = plan_from_text(text, seed=seed)
    fails = [c for c in plan.validation["checks"] if c["status"] == "fail"]
    assert not fails, fails
    assert not any("dim" in c for c in plan.chord_names) or "bolero" in text      # no stray diminished chords


def test_salsa_is_percussion_led_and_the_bass_anticipates():
    plan, _, _ = plan_from_text("salsa en La menor", seed=7)
    roles = [t.role for t in plan.tracks]
    assert "drums" not in roles and "percussion" in roles
    perc = next(t for t in plan.tracks if t.role == "percussion")
    clave = [n for n in next(iter(perc.patterns.values())).notes if n.pitch == 75]
    assert len([n for n in clave if n.start_time < 8]) == 5                           # one son clave per 2 bars
    bass = next(t for t in plan.tracks if t.role == "bass")
    assert not any(n.start_time % 4 < 0.05 for n in next(iter(bass.patterns.values())).notes)   # the tumbao skips the one


def test_son_clave_is_three_two_and_two_three():
    a = pl.render(LIB.get("percussion/clave_son"), "A", 2, pl.context(humanize=0))
    b = pl.render(LIB.get("percussion/clave_son"), "B", 2, pl.context(humanize=0))
    assert [n["start_time"] for n in a] == [0.0, 1.5, 3.0, 5.0, 6.0]
    assert [n["start_time"] for n in b] == [1.0, 2.0, 4.0, 5.5, 7.0]


def test_tumbao_anticipates_the_next_chord_on_four():
    notes = pl.render(LIB.get("bass/tumbao"), "A", 2, pl.context("A", "minor", "i iv", humanize=0))
    on_four = [n for n in notes if n["start_time"] == 3.0][0]
    assert on_four["pitch"] % 12 == 2                                                 # D: the iv arriving early


def test_arpeggio_tones_follow_the_led_voicing():
    notes = pl.render(LIB.get("chords/requinto"), "A", 1, pl.context("A", "minor", "i", humanize=0))
    upper = [n["pitch"] for n in notes][1:4]
    assert upper == sorted(upper) and upper[-1] - upper[0] <= 12                       # rises through one chord


def test_walking_bass_puts_chord_tones_on_strong_beats():
    tl = mp.chord_timeline("ii7 V7 Imaj7 vi7", "F", "major", 4)
    notes = mp.render_bass("walking", tl, "F", "major")
    for c in tl:
        pcs = {p % 12 for p in c["pitches"]}
        strong = [n for n in notes if n["start_time"] in (c["start"], c["start"] + 2)]
        assert all(n["pitch"] % 12 in pcs for n in strong)


def test_keys_are_spelled_for_reading():
    from aca.theory.core import spell
    assert spell("A#maj7", "F", "major") == "Bbmaj7" and spell("D#", "C", "minor") == "Eb"
    assert spell("F#m", "D", "major") == "F#m" and spell("C#", "E", "minor") == "C#"


def test_a_subgenre_can_drop_a_family_role():
    assert "drums" not in styles().resolve("latin", "salsa")["roles"]
    assert "drums" in styles().resolve("latin", "reggaeton")["roles"]


def test_latin_templates_render_their_patterns():
    from aca.contracts.templates import TemplateOptions
    from aca.templates import builder
    from aca.templates.library import TemplateLibrary
    lib = TemplateLibrary()
    for tid in ("cumbia", "salsa", "reggae_fusion"):
        c = builder.customize(lib.get(tid), TemplateOptions(level="advanced"))
        clips = builder.render_clips(c)
        assert clips and all(rc.notes for rc in clips), tid
        for rc in clips:
            for chord in _groups(rc.notes).values():
                if len(chord) >= 3 and rc.clip.pattern and rc.clip.pattern.startswith("chords/"):
                    assert not voicing.has_cluster(chord), (tid, rc.track, chord)


# ── drum voices onto real pads ───────────────────────────────────────────

from aca.devices import drum_map  # noqa: E402
from aca.integrations.fake import FAKE_KITS  # noqa: E402


def test_voices_find_the_pads_that_can_play_them():
    m = drum_map.fit(FAKE_KITS["Percussion Core Kit"], ["guiro_short", "conga_open", "conga_low", "conga_high",
                                                         "clave", "kick", "rim"])
    assert m.pads["guiro_short"] == "Cabasa" and m.pads["conga_open"] == "Conga High"
    assert m.pads["conga_low"] == "Conga Low" and m.pads["conga_high"] == "Conga Mute"
    assert m.notes["clave"] == 37 and "kick" in m.missing                    # a percussion kit has no kick
    out = m.remap([{"pitch": 73, "start_time": 0.0}, {"pitch": 36, "start_time": 1.0}])
    assert [n["pitch"] for n in out] == [42]                                  # cabasa kept, the kick left out


def test_generate_part_writes_onto_the_kit_pads_of_an_existing_track(band_live):
    band_live.tracks[2].kind = "midi"
    band_live.tracks[2].name = "Percusión"
    band_live.tracks[2].devices = [FakeDevice("Percussion Core Kit", 1)]
    out = _tool("generate_part", pattern="percussion/guacharaca", write_to={"track_index": 2, "clip_index": 5})
    gen = out["data"]["generated"]
    assert any("guiro short → Cabasa" in c for c in gen["context"]), gen["context"]
    _tool("execute_production_plan", operation_id=out["operation_id"])
    pitches = {n["pitch"] for n in band_live.tracks[2].clips[5].note_list}
    assert pitches <= {42, 41}                                                # Cabasa (and Egg Shaker), no GM 73


def test_template_preview_reports_the_layout_and_the_build_fits_after_loading(monkeypatch):
    from aca.contracts.templates import TemplateOptions
    from aca.devices.resolver import Environment
    from aca.templates import builder
    from aca.templates.library import TemplateLibrary
    monkeypatch.setattr(drum_map, "known_kits", lambda: {"percussion core kit": FAKE_KITS["Percussion Core Kit"]})
    c = builder.customize(TemplateLibrary().get("cumbia"), TemplateOptions(level="advanced", variations=1))
    env = Environment(inventory=lambda name, kind: name in ("Percussion Core Kit", "808 Core Kit", "Upright Bass",
                                                            "Nylon Basic Guitar", "Reverb", "Echo"))
    clips = builder.render_clips(c)
    maps = builder.drum_maps(c, builder.resolve_devices(c, env), clips)
    assert maps["Llamador"] is not None and maps["Llamador"].pads["conga_open"] == "Conga High"
    spec = builder.build_spec(c, env, "new", clips=clips)
    llamador = next(t for t in spec["tracks"] if t["name"] == "Llamador")
    assert llamador["instrument"]["candidates"] == ["Percussion Core Kit"]     # the build loads what the preview chose
    from aca.templates import engine
    steps = engine.plan_build(spec, {"track_names": [], "return_names": [], "scenes": []})["steps"]
    fits = [s for s in steps if s.get("command") == "fit_drum_pads"]
    assert len(fits) == 3                                                      # Bombo, Llamador, Güiro


def test_fit_pads_runs_inside_the_plan_on_whatever_kit_loaded():
    from aca.contracts.daw import Operation
    from aca.operations import _fit_pads, _verify_fit  # pyright: ignore[reportPrivateUsage]
    f = FakeAdapter()
    f.tracks[0].devices = [FakeDevice("Percussion Core Kit", 1)]
    guac = pl.render(LIB.get("percussion/llamador"), "A", 1, pl.context(humanize=0))
    f.tracks[0].clips[0] = FakeClip(name="ll", length=4.0, notes=len(guac), note_list=list(guac))
    op = Operation(op_id="op1", op="drums.fit_pads", args={"track_index": 0, "clip_indexes": [0]})
    res = _fit_pads(f, op)
    assert res.status == "succeeded" and res.actual["voices"]["conga_open"] == "Conga High"
    assert {n["pitch"] for n in f.tracks[0].clips[0].note_list} <= {36, 38, 40}
    assert _verify_fit(f, op, res) == (True, [])
    f.tracks[1].devices = [FakeDevice("Drift", 1)]                             # no Drum Rack: nothing to fit
    res = _fit_pads(f, Operation(op_id="op2", op="drums.fit_pads", args={"track_index": 1, "clip_indexes": []}))
    assert res.actual.get("skipped") and _verify_fit(f, op, res)[0] is True


def test_recorded_kit_layouts_come_from_live_and_map_the_cumbia_voices():
    kits = drum_map.known_kits()
    assert {"percussion core kit", "808 core kit"} <= set(kits)
    m = drum_map.fit(drum_map.layout("808 Core Kit.adg") or [], ["kick", "rim", "conga_open", "guiro_short"])
    assert m.notes == {"kick": 36, "rim": 37, "conga_open": 43, "guiro_short": 48} and not m.missing


def test_a_new_drum_track_is_fitted_to_its_kit_during_the_build(band_live):
    out = _tool("generate_part", pattern="drums/cumbia", scenes=[1, 2], write_to={"new_track": "Bombo"})
    assert any("fit" in w for w in out["data"]["will_do"]), out["data"]["will_do"]
    done = _tool("execute_production_plan", operation_id=out["operation_id"])
    assert done["success"] and done["verification"]["unverified_operations"] == 0, done
    kit = band_live.tracks[-1]
    assert [d.name for d in kit.devices] == ["808 Core Kit"]
    pads = {p["note"] for p in FAKE_KITS["808 Core Kit"]}
    assert {n["pitch"] for c in kit.clips.values() for n in c.note_list} <= pads


def test_a_kit_without_a_rim_still_plays_the_one_drop_on_its_snare():
    m = drum_map.fit(drum_map.layout("Selectah Kit") or [], ["hat_closed", "rim", "kick", "snare"])
    assert not m.missing and m.pads["kick"] == "Kick"
    assert "snare" in m.pads["rim"].lower() and m.notes["rim"] != m.notes["snare"]


def test_every_style_with_a_drum_kit_track_asks_first_for_a_kit_that_has_a_kick():
    """The cumbia style once asked for the Percussion Core Kit, which has no kick: the bombo vanished."""
    for text in NEW_STYLES + ["roots reggae song", "deep house loop", "pop song"]:
        plan, _, _ = plan_from_text(text, seed=1)
        for t in plan.tracks:
            if t.role == "drums":
                first = t.instrument.preferred[0]
                pads = drum_map.layout(first)
                if pads is not None:
                    assert "kick" not in drum_map.fit(pads, ["kick"]).missing, (text, first)


def test_two_subgenres_of_one_family_make_a_hybrid_but_a_family_word_does_not():
    plan, prof, _ = plan_from_text("un loop hibrido entre cumbia y vallenato", seed=1)
    assert plan.genre_profile == "latin/cumbia+latin/vallenato"
    voices = {p["voice"] for p in prof["rhythm"]["percussion"]}
    assert {"guiro_short", "conga_open", "guiro_long", "bongo_high"} <= voices      # both styles' percussion
    plan, _, _ = plan_from_text("lofi hip hop beat with rhodes", seed=1)
    assert "+" not in plan.genre_profile


# ── a bass that leads, and how much percussion ───────────────────────────

def test_words_ask_for_a_deep_leading_bass_and_an_amount_of_percussion():
    from aca.intent import interpret
    rich = interpret("loop de reggae con un bajo profundo y una línea de bajo protagonista, con más percusiones").intent
    assert rich.deep_bass and rich.emphasis == ["bass"] and rich.percussion == "rich"
    lean = interpret("a reggae loop with a leading bass and minimal percussion").intent
    assert lean.emphasis == ["bass"] and not lean.deep_bass and lean.percussion == "minimal"


def test_a_leading_bass_sings_low_and_the_band_leaves_room():
    plan, _, ctx = plan_from_text("loop de reggae one drop en La menor con bajo profundo y bajo protagonista, poca percusion",
                                  seed=3)
    roles = [t.role for t in plan.tracks]
    assert "lead" not in roles and "percussion" not in roles                 # the bass carries the melody
    bass = next(t for t in plan.tracks if t.role == "bass")
    notes = next(iter(bass.patterns.values())).notes
    assert "reggae_lead" in next(iter(bass.patterns.values())).description
    assert all(26 <= n.pitch <= 45 for n in notes) and len({n.pitch for n in notes}) >= 5
    from aca.planner import to_build_spec
    vols = {t["name"]: t["mixer"]["volume"] for t in to_build_spec(plan)["tracks"]}
    assert vols["Bass"] > max(v for k, v in vols.items() if k != "Bass" and k != "Drums")


def test_more_percussion_adds_a_percussion_track_with_a_kit_that_sounds():
    plan, _, ctx = plan_from_text("loop de reggae steppers con mucha percusion", seed=3)
    perc = next(t for t in plan.tracks if t.role == "percussion")
    assert perc.instrument.preferred[0] == "Percussion Core Kit"
    assert len(ctx.rhythm["percussion"]) >= 4 and next(iter(perc.patterns.values())).notes


def test_adding_an_idea_to_a_set_with_music_keeps_its_tempo_and_labels_the_tracks(band_live):
    out = _tool("build_from_idea", idea="loop de reggae en La menor")
    assert out["state"] == "awaiting_approval", out
    notes = out["data"]["fits_the_set"]
    assert any("tempo" in n for n in notes) and any("labelled" in n for n in notes)
    tempo = band_live.tempo
    _tool("execute_production_plan", operation_id=out["operation_id"])
    names = [t.name for t in band_live.tracks]
    assert "Reggae · Bass" in names and band_live.tempo == tempo
