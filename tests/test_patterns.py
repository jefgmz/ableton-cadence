"""MIDI pattern library: validation, timing, meters, key independence, voice maps, user patterns."""

import json

import pytest

from aca import patterns as pl


@pytest.fixture
def lib():
    return pl.PatternLibrary()


def test_builtin_library_is_valid_and_covers_every_role(lib):
    assert lib.load_errors == []
    roles = {p["role"] for p in lib.patterns.values()}
    assert roles == set(pl.ROLES)
    for p in lib.patterns.values():
        assert len(pl.variation_names(p)) >= 2, p["id"]          # multiple variations everywhere


def test_every_pattern_renders_inside_its_clip_in_every_declared_meter(lib):
    for p in lib.patterns.values():
        for meter in p.get("meters", [[4, 4]]):
            m = (int(meter[0]), int(meter[1]))
            for v in p["variations"]:
                ctx = pl.context("D", "minor", "i iv VII III", meter=m)
                notes = pl.render(p, v, 4, ctx)
                length = pl.clip_length(4, m)
                assert notes, (p["id"], v)
                for n in notes:
                    assert 0 <= n["start_time"] < length
                    assert n["start_time"] + n["duration"] <= length + 1e-6
                    assert 0 <= n["pitch"] <= 127 and 1 <= n["velocity"] <= 127


def test_drum_steps_land_exactly_on_the_grid(lib):
    notes = pl.render(lib.get("drums/four_on_floor"), "A", 2, pl.context())
    kicks = [n["start_time"] for n in notes if n["pitch"] == pl.GM_VOICES["kick"]]
    assert kicks == [0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0]
    claps = [n["start_time"] for n in notes if n["pitch"] == pl.GM_VOICES["clap"]]
    assert claps == [1.0, 3.0, 5.0, 7.0]


def test_swing_delays_only_off_steps(lib):
    straight = pl.render(lib.get("drums/boom_bap"), "A", 1, pl.context())
    swung = pl.render(lib.get("drums/boom_bap"), "A", 1, pl.context(swing=0.6))
    kicks = lambda ns: [n["start_time"] for n in ns if n["pitch"] == 36]
    assert kicks(straight)[0] == kicks(swung)[0] == 0.0
    shifted = [b - a for a, b in zip(kicks(straight), kicks(swung))]
    assert any(d > 0 for d in shifted)                       # the step-7 kick is an off step
    assert all(abs(d) < 0.06 for d in shifted)


def test_three_four_and_six_eight_bars(lib):
    waltz = pl.render(lib.get("drums/waltz"), "A", 2, pl.context(meter=(3, 4)))
    assert max(n["start_time"] for n in waltz) < 6.0
    assert [n["start_time"] for n in waltz if n["pitch"] == 36] == [0.0, 3.0]
    six = pl.render(lib.get("drums/six_eight"), "A", 1, pl.context(meter=(6, 8)))
    assert [n["start_time"] for n in six if n["pitch"] == 38] == [1.5]
    with pytest.raises(pl.PatternError):
        pl.render(lib.get("drums/four_on_floor"), "A", 1, pl.context(meter=(3, 4)))


def test_melodic_patterns_follow_key_and_progression(lib):
    bass = lib.get("bass/root_eighths")
    in_c = pl.render(bass, "A", 1, pl.context("C", "major", "I"))
    in_d = pl.render(bass, "A", 1, pl.context("D", "major", "I"))
    assert {n["pitch"] % 12 for n in in_c} == {0} and {n["pitch"] % 12 for n in in_d} == {2}
    two = pl.render(bass, "A", 2, pl.context("C", "major", "I IV"))
    assert {n["pitch"] % 12 for n in two if n["start_time"] >= 4} == {5}
    chords = pl.render(lib.get("chords/sustained"), "A", 1, pl.context("A", "minor", "i"))
    assert {n["pitch"] % 12 for n in chords} == {9, 0, 4}
    melody = pl.render(lib.get("melody/hook"), "A", 1, pl.context("E", "minor", "i"))
    e_minor = {4, 6, 7, 9, 11, 0, 2}
    assert {n["pitch"] % 12 for n in melody} <= e_minor


def test_voice_map_and_voice_filter_keep_patterns_instrument_independent(lib):
    p = lib.get("drums/four_on_floor")
    remapped = pl.render(p, "A", 1, pl.context(voice_map={**pl.GM_VOICES, "kick": 48}))
    assert 48 in {n["pitch"] for n in remapped} and 36 not in {n["pitch"] for n in remapped}
    kick_only = pl.render(p, "A", 1, pl.context(), voices=["kick"])
    assert {n["pitch"] for n in kick_only} == {36}


def test_rendering_is_deterministic_and_fills_replace_the_last_bar(lib):
    p = lib.get("drums/rock_beat")
    a = pl.render(p, "A", 4, pl.context(humanize=0.5, seed=3))
    assert a == pl.render(p, "A", 4, pl.context(humanize=0.5, seed=3))
    filled = pl.render(p, "A", 4, pl.context(), fill=True)
    toms = [n for n in filled if n["pitch"] in (41, 45)]
    assert toms and all(n["start_time"] >= 12 for n in toms)


def test_validation_catches_bad_definitions():
    bad = {"id": "drums/bad", "role": "drums", "variations": {"A": {"kick": "x..."}}}
    assert any("steps" in p for p in pl.validate_pattern(bad))
    assert pl.validate_pattern({"id": "Bad", "role": "drums", "variations": {}})
    unknown = {"id": "drums/x", "role": "drums", "variations": {"A": {"cymbal_z": "x" * 16}}}
    assert any("unknown drum voice" in p for p in pl.validate_pattern(unknown))
    melodic = {"id": "bass/x", "role": "bass", "variations": {"A": {"events": [{"at": 20, "len": 1, "tone": "root"}]}}}
    assert any("outside" in p for p in pl.validate_pattern(melodic))


def test_user_patterns_load_override_and_report_errors(tmp_path):
    (tmp_path / "mine.json").write_text(json.dumps({"patterns": [
        {"id": "drums/my_beat", "role": "drums", "variations": {"A": {"kick": "x.x.x.x.x.x.x.x."}, "B": {"kick": "x" * 16}}},
        {"id": "drums/broken", "role": "drums", "variations": {"A": {"kick": "x"}}},
    ]}))
    lib = pl.PatternLibrary([tmp_path])
    assert lib.get("drums/my_beat")["source"] == "user"
    assert any("broken" in e for e in lib.load_errors)
    with pytest.raises(pl.PatternError):
        lib.get("drums/nope")
