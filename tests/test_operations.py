"""Operation engine: plan, approval, execution with read-back, recovery (FakeAdapter)."""

import copy
from datetime import timedelta

import pytest

from aca.contracts.daw import utcnow
import json
from pathlib import Path
from aca.devices import DeviceRegistry
from aca.integrations.fake import FakeAdapter
from aca.operations import PlanStore, execute, plan_operations
from aca.templates import engine

BROWSER = {"Selectah Kit.adg": 1, "Skanker Bass.adg": 1, "Reggae Chords Guitar.adv": 1, "Drift": 1,
           "Glue Compressor": 2, "EQ Eight": 2, "Compressor": 2, "Auto Filter": 2, "Reverb": 2, "Echo": 2}


@pytest.fixture(autouse=True)
def _journal_in_tmp(tmp_path, monkeypatch):
    monkeypatch.setenv("ACA_DATA_DIR", str(tmp_path))


SPECS = Path(__file__).resolve().parent / "fixtures" / "build_specs"


def _spec(name):
    """Build specs the retired genre guides produced, frozen as fixtures for the operation engine."""
    return json.loads((SPECS / ("%s.json" % name)).read_text(encoding="utf-8"))


def _plan(fake, genre="reggae", choices=None, mode="copilot", allow=False):
    resolved = {"spec": _spec(genre)}
    session = fake.session()
    state = {"track_count": len(session.track_names), "return_count": len(session.return_names),
             "return_names": session.return_names,
             "scenes": [{"name": s.name, "has_clips": s.has_clips} for s in session.scenes]}
    steps = engine.plan_build(resolved["spec"], state)["steps"]
    registry = DeviceRegistry(lambda q, c: fake.browse(q, c))
    return plan_operations("test", steps, session, registry, fake.name, mode=mode, allow_substitutions=allow)


def _state(fake):
    return (copy.deepcopy([(t.name, len(t.devices), sorted(t.clips)) for t in fake.tracks]),
            [r.name for r in fake.returns], list(fake.scenes), list(fake.locators), fake.tempo)


def test_plan_lists_operations_substitutions_and_needs_approval_in_copilot():
    plan = _plan(FakeAdapter(browser=BROWSER))
    assert plan.requires_approval and "copilot" in plan.approval_reasons[0]
    assert {s.cls for s in plan.substitutions} == {"exact"}
    ops = [o.op for o in plan.operations]
    assert ops.count("track.create_midi") == 3 and "locator.create_batch" in ops
    assert all(o.fatal for o in plan.operations if o.op.startswith("track.create"))


def test_autopilot_needs_no_approval_only_when_nothing_changes_character():
    exact = _plan(FakeAdapter(browser=BROWSER), mode="autopilot")
    assert not exact.requires_approval
    thin = _plan(FakeAdapter(browser={"Drift": 1, "Drum Rack": 1, "Reverb": 2}), mode="autopilot")
    assert thin.requires_approval and "substitution" in thin.approval_reasons[0]
    assert not _plan(FakeAdapter(browser={"Drift": 1, "Drum Rack": 1, "Reverb": 2}),
                     mode="autopilot", allow=True).requires_approval


def test_native_floor_keeps_every_track_playable_and_is_listed():
    fake = FakeAdapter(browser={"Drift": 1, "Drum Rack": 1})
    plan = _plan(fake, mode="autopilot", allow=True)
    by_role = {s.role: s for s in plan.substitutions if s.resolved in ("Drift", "Drum Rack")}
    assert by_role["Drums"].resolved == "Drum Rack" and "no sound" in by_role["Drums"].note
    assert by_role["Bass"].resolved == "Drift" and by_role["Bass"].cls == "different"
    report = execute(plan, fake)
    assert report.status in ("completed", "completed_with_issues")
    created = fake.tracks[4:]
    assert all(t.devices and t.devices[0].type == 1 for t in created)   # an instrument on every track


def test_execute_verifies_by_read_back():
    fake = FakeAdapter(browser=BROWSER)
    report = execute(_plan(fake), fake)
    assert report.status == "completed_with_issues"           # unnamed locators on Live 11 are reported
    assert any("cannot name" in i for i in report.issues)
    assert report.verified_count >= 15 and not [r for r in report.results if r.mismatches]
    assert all(c.muted for t in fake.tracks[4:] for c in t.clips.values())
    assert [t.name for t in fake.tracks[4:]] == ["Drums", "Bass", "Skank"]


def test_forced_failure_rolls_back_to_the_exact_previous_state():
    fake = FakeAdapter(browser=BROWSER)
    fake.scenes[0] = ""      # default empty scenes
    before = _state(fake)
    plan = _plan(fake)
    fake.fail_ops["track.create_midi"] = 3           # third track fails after two were built
    report = execute(plan, fake)
    assert report.status == "rolled_back" and report.error and report.error.code == "daw.rejected"
    assert _state(fake) == before
    assert any("remove track 'Bass'" in r for r in report.rolled_back)


def test_recovery_never_deletes_a_track_it_cannot_identify():
    fake = FakeAdapter(browser=BROWSER)
    plan = _plan(fake)
    fake.fail_ops["track.create_midi"] = 3
    original = fake._apply

    def rename_mid_build(op, args):
        out = original(op, args)
        if op == "track.set_properties" and args.get("name") == "Bass":
            fake.tracks[int(args["track_index"])].name = "My Bass (renamed by producer)"
        return out
    fake._apply = rename_mid_build
    report = execute(plan, fake)
    assert report.status == "recovery_incomplete"
    assert "My Bass (renamed by producer)" in [t.name for t in fake.tracks]
    assert any("not deleted" in l for l in report.left_behind)


def test_a_bridge_that_lies_is_caught_by_verification():
    fake = FakeAdapter(browser=BROWSER)
    fake.misreport.add("clip.set_properties")       # reports success, changes nothing
    report = execute(_plan(fake), fake)
    assert any("muted: expected True" in i for i in report.issues)


def test_stale_plan_is_refused_when_the_set_changed():
    fake = FakeAdapter(browser=BROWSER)
    plan = _plan(fake)
    fake.tracks[0].name = "Producer renamed this"
    report = execute(plan, fake)
    assert report.status == "refused" and report.error.code == "session.changed"
    assert len(fake.tracks) == 4


def test_plan_store_enforces_approval_ttl_and_single_use():
    store = PlanStore()
    plan = _plan(FakeAdapter(browser=BROWSER))
    assert store.take("plan_nope").code == "approval.required"
    store.put(plan)
    assert store.take(plan.plan_id)[0].plan_id == plan.plan_id
    assert store.take(plan.plan_id).code == "approval.required"           # runs at most once
    old = plan.model_copy(update={"expires_at": utcnow() - timedelta(seconds=1)})
    store.put(old)
    assert store.take(old.plan_id).code == "approval.expired"


def test_journal_records_without_note_data(tmp_path):
    from aca.operations import journal
    fake = FakeAdapter(browser=BROWSER)
    plan = _plan(fake)
    execute(plan, fake)
    entries = journal.read(plan.plan_id)
    assert entries[0]["event"] == "start" and entries[-1]["event"] == "end"
    clip_ops = [e for e in entries if e.get("op") == "clip.create_with_notes"]
    assert clip_ops and all("notes" not in e["args"] and "note_count" in e["args"] for e in clip_ops)


# ── found in real Live 11.3.22 (1b verification) ──────────────────────────

def test_locators_past_the_arrangement_end_are_reported_and_the_rest_undone():
    fake = FakeAdapter(browser=BROWSER)
    fake.song_length = 100.0                       # short Arrangement, like a new set
    before = _state(fake)
    plan = _plan(fake)
    report = execute(plan, fake)
    assert any("not placed" in i and "end of the Arrangement" in i for i in report.issues)
    assert fake.locators and all(t <= 100.0 for t, _ in fake.locators)
    fake2 = FakeAdapter(browser=BROWSER)
    fake2.song_length = 100.0
    before = _state(fake2)
    plan = _plan(fake2)
    fake2.fail_ops["track.create_midi"] = 3
    assert execute(plan, fake2).status == "rolled_back"
    assert _state(fake2) == before                 # placed locators were removed too


def test_rollback_restores_the_previous_key():
    fake = FakeAdapter(browser=BROWSER)
    fake.root_note, fake.scale_name = 9, "Minor"   # A minor before
    plan = _plan(fake, genre="house")               # house plans F minor
    fake.fail_ops["track.create_midi"] = 2
    report = execute(plan, fake)
    assert report.status == "rolled_back"
    assert (fake.root_note, fake.scale_name) == (9, "Minor")
    assert not any("could not be restored" in i for i in report.issues)
