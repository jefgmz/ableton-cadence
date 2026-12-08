"""Theory, pattern rendering and the template engine — no Live needed."""

import json

import json
from pathlib import Path

import pytest

from aca.midi import patterns as pat
from aca.theory.core import chord_from_numeral, note_to_pc, parse_progression
from aca.templates import engine


# ── theory ───────────────────────────────────────────────────────────────

V1 = Path(__file__).resolve().parent / "fixtures" / "templates_v1"


def _v1(name):
    """v1 build specs (formerly built in), kept as fixtures for the low-level engine."""
    return json.loads((V1 / ("%s.json" % name)).read_text(encoding="utf-8"))


def test_note_names_and_flats():
    assert note_to_pc("C") == 0
    assert note_to_pc("bb") == 10
    assert note_to_pc("F#") == 6
    with pytest.raises(ValueError):
        note_to_pc("H")


@pytest.mark.parametrize("numeral,key,scale,expected", [
    ("I", "C", "major", [60, 64, 67]),
    ("vi", "C", "major", [69, 72, 76]),
    ("V7", "C", "major", [67, 71, 74, 77]),
    ("bVII", "C", "major", [70, 74, 77]),
    ("i", "A", "minor", [69, 72, 76]),
    ("VI", "A", "minor", [77, 81, 84]),
    ("ii°", "C", "major", [62, 65, 68]),
    ("Imaj7", "C", "major", [60, 64, 67, 71]),
])
def test_chord_from_numeral(numeral, key, scale, expected):
    assert chord_from_numeral(numeral, key, scale)["pitches"] == expected


def test_parse_progression_accepts_strings_and_lists():
    assert parse_progression("I V vi IV") == ["I", "V", "vi", "IV"]
    assert parse_progression("i-iv | v") == ["i", "iv", "v"]
    assert parse_progression(["ii", "V"]) == ["ii", "V"]


# ── patterns ─────────────────────────────────────────────────────────────

def _starts(notes, pitch):
    return sorted(n["start_time"] for n in notes if n["pitch"] == pitch)


def test_one_drop_puts_kick_and_rim_on_beat_three_only():
    notes = pat.render_drums("one_drop", bars=2, swing=0)
    assert _starts(notes, pat.DRUM_NOTES["kick"]) == [2.0, 6.0]
    assert _starts(notes, pat.DRUM_NOTES["rim"]) == [2.0, 6.0]


def test_dembow_snare_is_three_three_two():
    notes = pat.render_drums("dembow", bars=1)
    assert _starts(notes, pat.DRUM_NOTES["snare"]) == [0.75, 1.5, 2.75, 3.5]
    assert _starts(notes, pat.DRUM_NOTES["kick"]) == [0.0, 1.0, 2.0, 3.0]


def test_swing_delays_offbeat_sixteenths_only():
    straight = pat.render_drums({"voices": {"hat": "xxxx"}}, bars=1, swing=0)
    swung = pat.render_drums({"voices": {"hat": "xxxx"}}, bars=1, swing=0.6)
    assert [n["start_time"] for n in straight][:2] == [0.0, 0.25]
    assert swung[0]["start_time"] == 0.0 and swung[1]["start_time"] > 0.25


def test_unknown_pattern_lists_known_ones():
    with pytest.raises(ValueError, match="one_drop"):
        pat.render_drums("polka", bars=1)


@pytest.mark.parametrize("style", sorted(pat.BASS_STYLES))
def test_every_bass_style_stays_inside_the_clip(style):
    tl = pat.chord_timeline("i iv v i", "A", "minor", bars=4)
    notes = pat.render_bass(style, tl, "A", "minor")
    assert notes
    assert all(0 <= n["start_time"] < 16 and n["start_time"] + n["duration"] <= 16.001 for n in notes)
    assert all(24 <= n["pitch"] <= 60 for n in notes)


@pytest.mark.parametrize("style", sorted(pat.CHORD_STYLES))
def test_every_chord_style_renders(style):
    tl = pat.chord_timeline("I V vi IV", "C", "major", bars=4)
    notes = pat.render_chords(style, tl)
    assert notes and all(n["start_time"] < 16 for n in notes)


@pytest.mark.parametrize("style", sorted(pat.LEAD_STYLES))
def test_every_lead_style_uses_scale_tones(style):
    tl = pat.chord_timeline("I V vi IV", "C", "major", bars=4)
    notes = pat.render_lead(style, tl, "C", "major")
    c_major = {0, 2, 4, 5, 7, 9, 11}
    assert notes and all(n["pitch"] % 12 in c_major for n in notes)


def test_skank_hits_beats_two_and_four():
    tl = pat.chord_timeline("i", "A", "minor", bars=1)
    starts = sorted({n["start_time"] for n in pat.render_chords("skank", tl)})
    assert starts == [1.0, 3.0]


def test_rendering_is_deterministic_for_a_seed():
    tl = pat.chord_timeline("i iv", "A", "minor", bars=4)
    a = pat.render_bass("reggae", tl, "A", "minor", humanize=0.5, seed=4)
    b = pat.render_bass("reggae", tl, "A", "minor", humanize=0.5, seed=4)
    assert a == b


# ── engine ───────────────────────────────────────────────────────────────

EMPTY = {"track_count": 0, "return_count": 0, "return_names": [], "scenes": [{"name": "", "has_clips": False}] * 8}


def test_all_builtin_templates_plan():
    templates = {p.stem: json.loads(p.read_text()) for p in V1.glob("*.json")}
    assert {"pop", "reggae_one_drop", "house", "reggaeton", "trap", "lofi", "hiphop_boom_bap"} <= set(templates)
    for spec in templates.values():
        plan = engine.plan_build(spec, EMPTY)
        clips = [s for s in plan["steps"] if s.get("command") == "create_clip_with_notes"]
        assert clips, spec["name"]
        for c in clips:
            length = c["params"]["length"]
            assert all(n["start_time"] < length for n in c["params"]["notes"]), (spec["name"], c["label"])


def test_section_override_null_leaves_scene_empty():
    spec = _v1("reggae_one_drop")
    plan = engine.plan_build(spec, EMPTY)
    bass_clips = [s for s in plan["steps"] if s.get("command") == "create_clip_with_notes" and "Bass" in s["params"]["name"]]
    assert "Intro Bass" not in {c["params"]["name"] for c in bass_clips}
    assert any(c["params"]["name"] == "Dub Bass" for c in bass_clips)


def test_scenes_start_after_used_scenes_and_tracks_append():
    session = {
        "track_count": 3, "return_count": 2, "return_names": ["A-Reverb", "B-Delay"],
        "scenes": [{"name": "Idea", "has_clips": True}, {"name": "", "has_clips": True},
                   {"name": "", "has_clips": False}, {"name": "4", "has_clips": False}],
    }
    plan = engine.plan_build(_v1("pop"), session)
    assert plan["first_scene"] == 2 and plan["track_base"] == 3
    first_track = next(s for s in plan["steps"] if s.get("command") == "create_midi_track")
    assert first_track["expect_index"] == 3
    # Live's default A-Reverb / B-Delay are reused instead of duplicated.
    assert not any(s.get("command") == "create_return_track" for s in plan["steps"])
    mixer = next(s for s in plan["steps"] if s.get("command") == "set_track_properties" and s["params"].get("name") == "Drums")
    assert mixer["params"]["sends"] == {"0": 0.1}


def test_new_returns_are_indexed_after_existing_unrelated_ones():
    session = {"track_count": 0, "return_count": 2, "return_names": ["A-Vocals", "B-Parallel"], "scenes": []}
    plan = engine.plan_build(_v1("pop"), session)
    assert [s["params"]["name"] for s in plan["steps"] if s.get("command") == "create_return_track"] == ["Reverb", "Delay"]
    mixer = next(s for s in plan["steps"] if s.get("command") == "set_track_properties" and s["params"].get("name") == "Lead")
    assert mixer["params"]["sends"] == {"2": 0.2, "3": 0.2}
    spec = dict(_v1("pop"), reuse_returns=False)
    plan = engine.plan_build(spec, {"track_count": 0, "return_count": 2, "return_names": ["A-Reverb", "B-Delay"], "scenes": []})
    assert len([s for s in plan["steps"] if s.get("command") == "create_return_track"]) == 2


def test_validation_catches_bad_specs():
    base = {"name": "x", "sections": [{"name": "A", "bars": 4}], "tracks": []}
    engine.validate_spec(base)
    for bad in (
        {**base, "sections": []},
        {**base, "sections": [{"name": "A", "bars": 4}, {"name": "A", "bars": 2}]},
        {**base, "key": "H"},
        {**base, "tracks": [{"name": "T", "part": {"kind": "kazoo"}}]},
        {**base, "tracks": [{"name": "T", "mixer": {"sends": {"Nope": 0.2}}}]},
        {**base, "tracks": [{"name": "T", "sections": {"B": None}}]},
    ):
        with pytest.raises(engine.TemplateError):
            engine.validate_spec(bad)


def test_voice_lead_keeps_empty_chords_empty():
    from aca.theory.core import voice_lead
    assert voice_lead([[60, 64, 67], [], [62, 65, 69]])[1] == []


@pytest.mark.parametrize("sig,beats", [((4, 4), 4), ((3, 4), 3), ((6, 8), 3), ((7, 8), 3.5), ((2, 2), 4)])
def test_bar_length_follows_live_quarter_note_beats(sig, beats):
    from aca.theory.core import bar_length_beats
    assert bar_length_beats(*sig) == beats


def test_six_eight_setup_without_parts_places_locators_on_three_beat_bars():
    spec = {"name": "waltzish", "time_signature": [6, 8], "locators": True,
            "sections": [{"name": "A", "bars": 4}, {"name": "B", "bars": 2}],
            "tracks": [{"name": "Keys"}]}
    plan = engine.plan_build(spec, {"track_count": 0, "return_count": 0, "scenes": []})
    [loc] = [s for s in plan["steps"] if s.get("command") == "create_locators"]
    assert [l["time"] for l in loc["params"]["locators"]] == [0.0, 12.0]


def test_generated_parts_refuse_non_four_four():
    spec = dict(_v1("pop"), time_signature=[6, 8])
    with pytest.raises(engine.TemplateError, match="4/4"):
        engine.validate_spec(spec)
