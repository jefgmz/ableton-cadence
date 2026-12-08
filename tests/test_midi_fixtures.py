"""SMF writer/reader round trip, and byte-stable auditionable fixtures (determinism end to end)."""

import importlib.util
from pathlib import Path

import pytest

from aca.midi.smf import read_smf, write_smf

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("make_midi_fixtures", ROOT / "scripts" / "make_midi_fixtures.py")
assert spec and spec.loader
fixtures = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixtures)


def test_round_trip_timing_channels_and_meta():
    parts = [{"name": "Drums", "role": "drums", "notes": [{"pitch": 36, "start_time": 0, "duration": 0.25, "velocity": 110}]},
             {"name": "Bass", "role": "bass", "notes": [{"pitch": 33, "start_time": 1.5, "duration": 0.5, "velocity": 96},
                                                         {"pitch": 40, "start_time": 2.0, "duration": 1.0, "velocity": 90.4,
                                                          "mute": True}]}]
    data = write_smf(parts, 123.0, (7, 8))
    parsed = read_smf(data)
    assert parsed["tempo_bpm"] == pytest.approx(123.0, abs=0.01) and parsed["time_signature"] == (7, 8)
    drums, bass = parsed["tracks"][1], parsed["tracks"][2]
    assert drums["name"] == "Drums" and drums["notes"][0]["channel"] == 9
    assert bass["notes"] == [{"pitch": 33, "start_time": 1.5, "duration": 0.5, "velocity": 96, "channel": 0}]


def test_back_to_back_same_pitch_notes_survive():
    notes = [{"pitch": 60, "start_time": t, "duration": 0.5, "velocity": 100} for t in (0, 0.5, 1.0)]
    parsed = read_smf(write_smf([{"name": "x", "role": "lead", "notes": notes}], 120))
    assert [n["start_time"] for n in parsed["tracks"][1]["notes"]] == [0, 0.5, 1.0]


@pytest.mark.parametrize("name", sorted(fixtures.FIXTURES))
def test_fixtures_are_reproducible(name):
    midi, info = fixtures.build(name, fixtures.FIXTURES[name])
    folder = ROOT / "tests" / "fixtures" / "midi"
    assert midi == (folder / (name + ".mid")).read_bytes(), "regenerate with scripts/make_midi_fixtures.py and review"
    assert info == (folder / (name + ".json")).read_text(encoding="utf-8")
    parsed = read_smf(midi)
    assert sum(len(t["notes"]) for t in parsed["tracks"]) > 0
