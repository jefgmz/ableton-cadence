"""MIDI generator: registers, harmony fit, meters, determinism, melody shape, every style renders."""

import pytest

from aca.compose import (ROLE_RANGES, SUPPORTED_STYLES, choose_key, choose_progression, choose_tempo, fit_register,
                         generate_part, harmony_timeline, make_context, melody, outside_notes)
from aca.contracts.music import KeySpec
from aca.styles import all_role_styles, iter_profiles, library

C_MAJOR = KeySpec(root="C", scale="major")


def _ctx(genre="pop", key=C_MAJOR, numerals=("I", "V", "vi", "IV"), **kw):
    return library().resolve(genre), make_context(library().resolve(genre), key, list(numerals), 5, **kw)


def test_every_profile_role_style_is_supported():
    for role, styles in all_role_styles(library()).items():
        if role in SUPPORTED_STYLES:
            assert styles <= set(SUPPORTED_STYLES[role]), (role, styles - set(SUPPORTED_STYLES[role]))


def test_progressions_fit_the_mode_for_every_style_and_scale():
    for profile in iter_profiles(library()):
        for scale in profile["harmony"].get("scales", ["minor"]) + ["dorian", "lydian", "phrygian"]:
            key = KeySpec(root="E", scale=scale)
            numerals = choose_progression(profile, key, seed=3)
            assert sum(outside_notes(n, key) for n in numerals) == 0, (profile["id"], scale, numerals)


def test_mode_aware_progressions():
    rnb = library().resolve("rnb")
    dorian = choose_progression(rnb, KeySpec(root="C", scale="dorian"), 0)
    assert not any(n.startswith("iv") for n in dorian)              # dorian's IV is major
    lydian = choose_progression(library().resolve("ambient"), KeySpec(root="D", scale="lydian"), 1)
    assert "ii" not in lydian


def test_tempo_and_key_choices():
    house = library().resolve("house")
    assert choose_tempo(house, None, None) == 124
    assert choose_tempo(house, "high", None) > 124 > choose_tempo(house, "low", None)
    assert choose_tempo(house, "high", 130) == 130
    dark = choose_key(library().resolve("pop"), ["dark"], None, 1)
    assert dark.scale == "minor"
    assert choose_key(house, ["dark"], KeySpec(root="F", scale="major"), 1).scale == "major"   # explicit wins


@pytest.mark.parametrize("role", ["drums", "bass", "keys", "pad", "lead"])
def test_parts_stay_in_register_and_inside_the_clip(role):
    profile, ctx = _ctx()
    p = generate_part(role, profile, ctx, 8)
    low, high = ROLE_RANGES[role]
    assert p.notes and p.length_beats == 32 and p.review_status == "draft"
    assert all(low <= n.pitch <= high for n in p.notes)
    assert all(0 <= n.start_time < 32 and n.start_time + n.duration <= 32 + 1e-6 for n in p.notes)


def test_generation_is_deterministic_per_seed():
    profile, ctx = _ctx("house")
    a = generate_part("bass", profile, ctx, 4, seed=11)
    assert a == generate_part("bass", profile, ctx, 4, seed=11)
    lead_a = generate_part("lead", profile, ctx, 4, seed=11, style="melody")
    lead_b = generate_part("lead", profile, ctx, 4, seed=12, style="melody")
    assert lead_a.notes != lead_b.notes


def test_energy_changes_velocity_and_hat_density():
    profile, ctx = _ctx("house")
    calm = generate_part("drums", profile, ctx, 4, energy=0.2)
    loud = generate_part("drums", profile, ctx, 4, energy=0.95)
    assert len(calm.notes) < len(loud.notes)
    assert max(n.velocity for n in calm.notes) < max(n.velocity for n in loud.notes)


def test_percussion_track_does_not_double_the_kit():
    profile, ctx = _ctx("afro_house", key=KeySpec(root="A", scale="minor"), numerals=("i", "VII"))
    kit = generate_part("drums", profile, ctx, 2, with_percussion_track=True)
    perc = generate_part("percussion", profile, ctx, 2)
    assert {n.pitch for n in kit.notes}.isdisjoint({n.pitch for n in perc.notes} - {36, 38, 39, 42, 46})
    assert 36 not in {n.pitch for n in perc.notes}


@pytest.mark.parametrize("meter", [(3, 4), (6, 8), (7, 8), (5, 4)])
def test_odd_meters(meter):
    profile, ctx = _ctx(meter=meter)
    for role in ("drums", "bass", "keys", "lead"):
        p = generate_part(role, profile, ctx, 4)
        assert p.length_beats == pytest.approx(4 * ctx.bar_beats)
        assert p.notes and all(n.start_time < p.length_beats for n in p.notes)


def test_extensions_add_diatonic_sevenths():
    profile, ctx = _ctx(numerals=("I", "V"))
    from dataclasses import replace
    timeline = harmony_timeline(replace(ctx, extensions="sevenths"), 2)
    assert [p % 12 for p in timeline[0]["pitches"]] == [0, 4, 7, 11]   # Cmaj7, not C7
    assert [p % 12 for p in timeline[1]["pitches"]] == [7, 11, 2, 5]    # G7


def test_melody_phrasing():
    profile, ctx = _ctx()
    timeline = harmony_timeline(ctx, 8)
    notes = melody(timeline, ctx, 8, center=72, density=0.5, phrase_bars=2, seed=4)
    by_time = sorted(notes, key=lambda n: n["start_time"])
    leaps = [abs(b["pitch"] - a["pitch"]) for a, b in zip(by_time, by_time[1:])]
    assert max(leaps) <= 12
    answer_end = [n for n in by_time if 4 <= n["start_time"] < 16][-1]  # phrase A' (bars 3-4) closes on the tonic
    assert answer_end["pitch"] % 12 == 0


def test_fit_register_folds_octaves():
    notes = fit_register([{"pitch": 20}, {"pitch": 100}], 28, 55)
    assert [n["pitch"] for n in notes] == [32, 52]
