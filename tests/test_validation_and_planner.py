"""Validation engine and production plan generator, end to end from text."""

import pytest

from aca.compose import make_context
from aca.contracts.music import KeySpec, MidiPattern, Note, SectionPlan
from aca.planner import plan_from_text, summary, to_build_spec
from aca.styles import library
from aca.templates.engine import validate_spec
from aca.validation import (DISCLAIMER, check_harmony, check_masking, check_phrase, check_register, check_rhythm,
                            summarize, validate_arrangement, validate_progression)

POP = library().resolve("pop")
CTX = make_context(POP, KeySpec(root="C", scale="major"), ["I", "V", "vi", "IV"], 1)


def _p(role, notes, bars=1):
    return MidiPattern(role=role, bars=bars, length_beats=4.0 * bars, seed=0,
                       notes=[Note(pitch=p, start_time=t, duration=d, velocity=100) for p, t, d in notes])


def _status(checks, name):
    return next(c["status"] for c in checks if name in c["name"])


def test_register_and_masking_rules():
    assert _status(check_register(_p("bass", [(80, 0, 1)])), "register") == "fail"
    assert _status(check_register(_p("bass", [(36, 0, 1)])), "register") == "pass"
    masking = check_masking([_p("lead", [(60, 0, 1)]), _p("keys", [(72, 0, 1)])])
    assert _status(masking, "lead sits above") == "warn"


def test_harmony_rules_catch_wrong_notes():
    off = _p("keys", [(61, 0, 1), (63, 1, 1), (66, 2, 1)])           # C#, D#, F# over C major
    assert _status(check_harmony(off, CTX), "belong to the key") == "fail"
    good = _p("keys", [(60, 0, 1), (64, 0, 1), (67, 0, 1)])
    assert all(c["status"] == "pass" for c in check_harmony(good, CTX))


def test_phrase_rules():
    leapy = _p("lead", [(60, 0, 0.5), (79, 0.5, 0.5), (60, 1, 0.5), (60, 1.5, 0.5), (60, 2, 0.5), (60, 2.5, 0.5), (60, 3, 0.5)])
    checks = check_phrase(leapy, CTX)
    assert _status(checks, "leaps") == "fail" and _status(checks, "repeated") == "warn"


def test_rhythm_rules_follow_the_style():
    house = library().resolve("house")
    ctx = make_context(house, KeySpec(root="A", scale="minor"), ["i"], 1)
    missing = _p("drums", [(36, 0, 0.2), (36, 2, 0.2)])
    assert _status(check_rhythm(missing, ctx, house), "four-on-the-floor") == "fail"
    reggae = library().resolve("reggae")
    rctx = make_context(reggae, KeySpec(root="A", scale="minor"), ["i"], 1)
    assert _status(check_rhythm(_p("drums", [(36, 0, 0.2)]), rctx, reggae), "one drop") == "fail"


def test_progression_and_arrangement_rules():
    assert _status(validate_progression(["I", "I"]), "moves") == "warn"
    assert _status(validate_progression(["I", "IV", "V"]), "turns around") == "pass"
    flat = [SectionPlan(name=str(i), kind="verse", bars=8, energy=0.5, roles=["drums"], start_bar=8 * i) for i in range(3)]
    checks = validate_arrangement(flat)
    assert _status(checks, "contrast") == "fail" and _status(checks, "instrumentation") == "warn"


def test_summary_always_carries_the_disclaimer():
    report = summarize([])
    assert report["disclaimer"] == DISCLAIMER and report["review_status"] == "draft"


PROMPTS = [
    "Dark melodic house at 122 bpm in F# minor with rhodes and plucks, 16 bars loop",
    "reggae roots song", "afro house meets jazz", "a happy pop song", "lofi hip hop beat, beginner",
    "cinematic epic trailer in 6/8", "just a bassline for tech house", "jazz head", "dub techno",
    "trap beat dark", "bossa nova song", "funk groove", "ambient textures", "experimental idm in 7/8",
    "dancehall riddim", "afrobeat song", "rnb neo soul", "soul song", "rock song", "progressive house song",
]


@pytest.mark.parametrize("text", PROMPTS)
def test_plans_from_text_validate_and_build(text):
    plan, profile, _ = plan_from_text(text)
    assert plan.validation["failures"] == 0, [c for c in plan.validation["checks"] if c["status"] == "fail"]
    assert plan.validation["review_status"] == "draft"
    spec = to_build_spec(plan)
    validate_spec(spec)                                              # the existing build path accepts it
    assert [s["name"] for s in spec["sections"]] == [s.name for s in plan.sections]
    for track in plan.tracks:
        assert track.instrument.preferred, track.name
        for pattern in track.patterns.values():
            assert pattern.bars <= 8


def test_plan_is_deterministic_and_overrides_win():
    a, _, _ = plan_from_text("dark techno")
    b, _, _ = plan_from_text("dark techno")
    assert a == b
    c, _, _ = plan_from_text("dark techno", overrides={"tempo_bpm": 133, "key": {"root": "F", "scale": "minor"}})
    assert c.tempo_bpm == 133 and c.key.root == "F"


def test_plan_explains_itself_and_states_assumptions():
    plan, _, _ = plan_from_text("lofi beat inspired by Rainy Afternoons")
    topics = {e.topic for e in plan.explanations}
    assert {"style", "harmony", "groove", "arrangement", "references"} <= topics
    assert any("Tempo" in a for a in plan.assumptions)
    s = summary(plan)
    assert "'pitch':" not in str(s)                                   # counts only, no note lists


def test_exclusions_and_output_restrict_roles():
    plan, _, _ = plan_from_text("house loop without drums")
    assert "drums" not in [t.role for t in plan.tracks]
    only_bass, _, _ = plan_from_text("just a bassline for deep house")
    assert [t.role for t in only_bass.tracks] == ["bass"]
