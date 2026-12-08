"""Intent interpreter: deterministic lexicon parsing in English and Spanish."""

import pytest

from aca.intent import interpret, parse_bars, parse_key, parse_meter, parse_tempo


def test_full_english_prompt():
    r = interpret("Dark melodic house at 122 bpm in F# minor with rhodes and plucks, no drums, 16 bars", seed=4)
    i = r.intent
    assert (i.genre, i.subgenre) == ("house", "melodic_house")
    assert i.mood == ["dark"] and i.tempo_bpm == 122
    assert i.key is not None and (i.key.root, i.key.scale) == ("F#", "minor")
    assert {"rhodes", "plucks"} <= set(i.instrumentation)
    assert i.exclude == ["drums"] and i.bars == 16 and i.seed == 4
    assert "genre" in r.inferred


def test_spanish_prompt():
    i = interpret("quiero un reggae roots en la menor, sin bateria, solo bajo, tranquilo").intent
    assert i.genre == "reggae"
    assert i.key is not None and (i.key.root, i.key.scale) == ("A", "minor")
    assert i.exclude == ["drums"] and i.output == "bass"
    assert i.sections == []                                         # "solo" here means "only"
    assert "chill" in i.mood and i.energy == "low"


@pytest.mark.parametrize("text,root,scale", [
    ("in F# minor", "F#", "minor"), ("A dorian groove", "A", "dorian"), ("key of Eb", "D#", "major"),
    ("Cm vamp", "C", "minor"), ("in Bb mixolydian", "A#", "mixolydian"), ("en re menor", "D", "minor"),
    ("in D", "D", "major"),
])
def test_keys(text, root, scale):
    key = parse_key(text)
    assert key is not None and (key.root, key.scale) == (root, scale)


def test_article_a_is_not_a_key():
    assert parse_key("techno in a warehouse") is None


def test_tempo_meter_bars():
    assert parse_tempo(" 128 bpm ") == 128 and parse_tempo(" at 95 ") == 95 and parse_tempo(" 999 bpm ") is None
    assert parse_meter(" in 7/8 ") == (7, 8) and parse_meter(" a waltz ") == (3, 4) and parse_meter(" groove ") is None
    assert parse_bars(" 32 bars ") == 32 and parse_bars(" 8 compases ") == 8


def test_hybrids_and_subgenre_refinement():
    i = interpret("afro house meets jazz, polyrhythmic, high energy loop").intent
    assert i.genre == "afro_house" and i.secondary_genres == ["jazz"]
    assert i.energy == "high" and i.rhythm == ["polyrhythmic"] and i.output == "loop"
    c = interpret("cinematic epic trailer in 6/8").intent
    assert (c.genre, c.subgenre, c.secondary_genres, c.time_signature) == ("cinematic", "epic_trailer", [], (6, 8))


def test_sections_level_and_output():
    i = interpret("a happy pop song in D, intro, verse and chorus, I'm a beginner").intent
    assert [s.name for s in i.sections] == ["intro", "verse", "chorus"]
    assert i.level == "beginner" and i.output == "song" and i.mood == ["happy"]
    assert interpret("just drums for a trap beat").intent.output == "drums"


def test_references_are_descriptive_only():
    r = interpret("lofi beat with swing, inspired by Rainy Afternoons")
    assert r.intent.references == ["Rainy Afternoons"]
    assert r.intent.secondary_genres == []                          # "swing" is a feel, not jazz
    assert any("nothing is copied" in a for a in r.assumptions)


def test_unknown_text_states_assumptions_and_is_deterministic():
    r = interpret("something nice")
    assert r.intent.genre is None
    assert any("No style recognized" in a for a in r.assumptions)
    assert interpret("dark techno 130 bpm").intent == interpret("dark techno 130 bpm").intent


def test_one_drop_is_a_rhythm_not_an_edm_section():
    from aca.intent import interpret
    from aca.styles import library
    r = interpret("roots reggae with a one drop groove", library())
    assert all(s.name != "drop" for s in r.intent.sections)
    assert any(s.name == "drop" for s in interpret("techno with a big drop", library()).intent.sections)
    assert any(s.name == "drop" for s in interpret("one drop riddim, then the drop hits", library()).intent.sections)


def test_overrides_clear_the_assumptions_they_answer():
    from aca.planner import plan_from_text
    plan, _, _ = plan_from_text("reggae fusion", overrides={"tempo_bpm": 76, "output": "song"})
    assert not any(a.startswith(("No tempo given", "No output type given")) for a in plan.assumptions)
    assert plan.tempo_bpm == 76 and len(plan.sections) > 1
