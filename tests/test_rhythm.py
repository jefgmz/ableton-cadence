"""Rhythm engine: grids, metric weight, euclidean, syncopation, swing, feels, evolution, drums."""

import pytest

from aca.rhythm import (DRUMS, Grid, displace, double_time, euclidean, evolve, generate_drums, half_time, render,
                        syncopation)


def test_grid_sizes_for_simple_and_compound_meters():
    assert (Grid().bar_beats, Grid().steps_per_bar) == (4.0, 16)
    assert (Grid(3, 4).steps_per_bar, Grid(7, 8, 4).bar_beats) == (12, 3.5)
    six_eight = Grid(6, 8, 2)
    assert six_eight.bar_beats == 3.0 and six_eight.steps_per_bar == 6
    assert [six_eight.metric_weight(s) for s in range(6)] == [4, 1, 1, 3, 1, 1]


def test_metric_weight_ranks_downbeat_beats_and_offbeats():
    weights = [Grid().metric_weight(s) for s in range(16)]
    assert weights == [4, 0, 1, 0, 2, 0, 1, 0, 3, 0, 1, 0, 2, 0, 1, 0]


@pytest.mark.parametrize("hits,steps,expected", [
    (3, 8, [1, 0, 0, 1, 0, 0, 1, 0]),                    # tresillo
    (4, 16, [1, 0, 0, 0] * 4),
    (0, 4, [0, 0, 0, 0]),
])
def test_euclidean(hits, steps, expected):
    assert euclidean(hits, steps) == expected
    assert sum(euclidean(5, 16, rotation=3)) == 5


def test_euclidean_rejects_impossible():
    with pytest.raises(ValueError):
        euclidean(5, 4)


def test_syncopation_orders_straight_below_offbeat():
    g = Grid()
    straight = syncopation([0, 4, 8, 12], g)
    tresillo = syncopation([0, 6, 12], g)
    offbeats = syncopation([2, 6, 10, 14], g)
    assert straight == 0.0 < tresillo < offbeats


def test_swing_delays_only_odd_subdivisions():
    g = Grid()
    notes = render({42: [0, 1, 2, 3]}, g, 1, swing=0.6)
    starts = [n["start_time"] for n in notes]
    assert starts[0] == 0.0 and starts[2] == 0.5
    assert starts[1] > 0.25 and starts[3] > 0.75


def test_humanize_keeps_strong_beats_anchored_and_is_deterministic():
    g = Grid()
    a = render({36: [0, 4, 8, 12], 42: [2, 6]}, g, 2, humanize=1.0, seed=7)
    b = render({36: [0, 4, 8, 12], 42: [2, 6]}, g, 2, humanize=1.0, seed=7)
    assert a == b
    kicks_on_beats = [n["start_time"] for n in a if n["pitch"] == 36 and n["start_time"] % 2 == 0]
    assert all(t == int(t) for t in kicks_on_beats)
    assert any(n["start_time"] not in (0.5, 1.5, 4.5, 5.5) for n in a if n["pitch"] == 42)


def test_feels_and_displacement():
    g = Grid()
    assert half_time([0, 4, 8, 12], g) == [0, 8]
    assert double_time([0, 8], g) == [0, 4, 8, 12]
    assert displace([0, 15], g, 1) == [0, 1]


def test_evolve_varies_weak_positions_only_and_is_seeded():
    g = Grid()
    base = [0, 2, 4, 6, 8, 10, 12, 14]
    a = evolve([base] * 8, g, 0.9, seed=3)
    assert a == evolve([base] * 8, g, 0.9, seed=3)
    assert a[0] == base
    for bar in a:
        assert {0, 4, 8, 12} <= set(bar)                 # strong beats survive
    assert any(bar != base for bar in a[1:])


def _pitches(notes, pitch):
    return sorted({round(n["start_time"] % 4, 2) for n in notes if n["pitch"] == pitch})


def test_four_on_floor_house():
    notes = generate_drums({"kick": "four_on_floor", "snare": "clap_2_4", "hats": "sixteenth", "open_hat_offbeat": True},
                           Grid(), 4, seed=1, humanize=0)
    assert _pitches(notes, DRUMS["kick"]) == [0.0, 1.0, 2.0, 3.0]
    assert _pitches(notes, DRUMS["clap"]) == [1.0, 3.0]
    assert _pitches(notes, DRUMS["hat_open"]) == [0.5, 1.5, 2.5, 3.5]


def test_one_drop_has_no_downbeat_kick():
    notes = generate_drums({"kick": "one_drop", "snare": "one_drop", "snare_voice": "rim"}, Grid(), 2, humanize=0.3)
    assert _pitches(notes, DRUMS["kick"]) == [2.0]
    assert _pitches(notes, DRUMS["rim"]) == [2.0]


def test_dembow_and_percussion_layers():
    notes = generate_drums({"kick": "dembow", "snare": "dembow", "percussion": [{"voice": "clave", "hits": 3}]},
                           Grid(), 1, humanize=0)
    assert _pitches(notes, DRUMS["snare"]) == [0.75, 1.5, 2.75, 3.5]
    clave = _pitches(notes, DRUMS["clave"])
    assert len(clave) == 3 and clave[0] == 0.0


def test_low_energy_thins_hats_and_fill_lands_in_last_beat():
    busy = generate_drums({"hats": "sixteenth"}, Grid(), 2, energy=0.9, humanize=0, evolve_rate=0)
    calm = generate_drums({"hats": "sixteenth"}, Grid(), 2, energy=0.2, humanize=0, evolve_rate=0)
    hats = DRUMS["hat"]
    assert sum(n["pitch"] == hats for n in calm) < sum(n["pitch"] == hats for n in busy)
    filled = generate_drums({}, Grid(), 2, fill=True)
    assert any(n["pitch"] == DRUMS["tom_low"] and n["start_time"] >= 7 for n in filled)


def test_drums_in_odd_meter_stay_inside_the_bar():
    g = Grid(7, 8, 4)
    notes = generate_drums({"kick": "four_on_floor", "hats": "eighth"}, g, 3, humanize=0.2)
    assert notes and all(n["start_time"] < 3 * g.bar_beats for n in notes)
    assert all(0 < n["velocity"] <= 127 for n in notes)


def test_generate_drums_deterministic():
    conv = {"kick": "breakbeat", "snare": "backbeat", "hats": "sixteenth", "swing": 0.5}
    assert generate_drums(conv, Grid(), 4, seed=9) == generate_drums(conv, Grid(), 4, seed=9)
    assert generate_drums(conv, Grid(), 4, seed=9) != generate_drums(conv, Grid(), 4, seed=10)
