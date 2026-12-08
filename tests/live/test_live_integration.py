"""Integration tests against a REAL Ableton Live session.

Safety: they only run when
  1. ACA_LIVE_TESTS=1 is set, and
  2. the open set is the dedicated test project: saved as "ACA Integration Test.als" where Live reports
     the file name (Live 12), or — because Live 11.3 does not expose the set's file path — containing a
     track the producer named exactly "ACA Integration Test". The tests never create that marker.
Every test leaves the set as it found it; the last test checks the set is identical
to the start. Run (Live open, AbletonCreativeAssistant selected as Control Surface):

    ACA_LIVE_TESTS=1 uv run --with pytest pytest tests/live -v

Results are per environment: a pass on Live 11.3/macOS says nothing about Live 12 or Windows.
"""

from __future__ import annotations

import json
import os

import pytest

pytestmark = pytest.mark.skipif(os.environ.get("ACA_LIVE_TESTS") != "1",
                                reason="live tests need ACA_LIVE_TESTS=1 and the dedicated test project")

TEST_SET = "ACA Integration Test.als"
MARKER_TRACK = "ACA Integration Test"


def tool(tool_name):
    import aca.mcp.server as server
    return server.mcp._tool_manager._tools[tool_name].fn


def call(tool_name, **kwargs):
    return tool(tool_name)(**kwargs)


def conn():
    from aca.integrations.ableton_remote_script.connection import get_ableton_connection
    return get_ableton_connection()


def structure():
    s = conn().send_command("get_session_snapshot", {"include_notes": True, "include_params": False})
    key = conn().send_command("lom_get", {"queries": [{"path": [], "props": ["root_note", "scale_name"]}]})
    return {"tempo": s["session"]["tempo"], "key": key["results"][0]["values"],
            "sig": (s["session"]["signature_numerator"], s["session"]["signature_denominator"]),
            "tracks": [(t["name"], [d["name"] for d in t["devices"]],
                        [(sl["index"], sl["clip"]["note_count"] if sl["clip"] else None)
                         for sl in t["clip_slots"] if sl["has_clip"]]) for t in s["tracks"]],
            "returns": [r["name"] for r in s["return_tracks"]],
            "scenes": [x["name"] for x in s["scenes"]],
            "cues": [c["time"] for c in s["cue_points"]]}


def changes(operations, confirm=False):
    """Plan and run explicit changes in autopilot (allowed by the test profile); destructive ones need confirm."""
    from aca.mcp.service import SERVICE
    first = SERVICE.change(operations, "autopilot")
    if first["state"] == "awaiting_approval":
        return call("execute_production_plan", operation_id=first["operation_id"], confirm=confirm)
    return first


@pytest.fixture(scope="module", autouse=True)
def dedicated_project(tmp_path_factory):
    from aca.integrations.ableton_remote_script.token import read_bridge_token
    token = read_bridge_token()
    data_dir = tmp_path_factory.mktemp("aca-data")
    (data_dir / "profile.json").write_text(json.dumps({"mode": "autopilot", "max_mode": "autopilot"}))
    os.environ["ACA_BRIDGE_TOKEN"] = token or ""
    os.environ["ACA_DATA_DIR"] = str(data_dir)
    overview = call("get_session_context")["data"]["session"]
    named = overview.get("set_name") == TEST_SET
    marked = any(t.get("name") == MARKER_TRACK for t in overview.get("tracks", []))
    if not (named or marked):
        pytest.exit("Refusing to run: this is not the dedicated test project (set name %r, no track named %r). "
                    "Open an empty set saved as %r and name one of its tracks %r."
                    % (overview.get("set_name"), MARKER_TRACK, TEST_SET, MARKER_TRACK), returncode=2)
    start = structure()
    yield start
    assert structure() == start, "the test project was not left as it was found"


# ── connection and capabilities ──────────────────────────────────────────

def test_connection_and_versions():
    status = call("get_session_status")
    assert status["success"], status
    d = status["data"]
    assert d["connected"] and d["bridge_up_to_date"] and d["token_configured"]
    assert d["live_version"] and d["live_platform"]


def test_capability_reporting_matches_this_live():
    caps = call("get_session_context", capability_details=True)["data"]["capabilities"]
    entries = caps["entries"]
    assert entries["clip.create_with_notes"]["available"]
    native = entries["device.insert_native"]
    major_minor = tuple(int(x) for x in caps["daw"]["version"].split(".")[:2])
    assert native["available"] == (major_minor >= (12, 3))
    assert entries["group.create"]["available"] is False and entries["group.create"]["reason"]


def test_reconnection_after_dropped_socket():
    import aca.integrations.ableton_remote_script.connection as connection
    conn().disconnect()
    assert connection._ableton_connection is None or connection._ableton_connection.sock is None
    assert call("get_session_status")["data"]["connected"]


# ── inspection ───────────────────────────────────────────────────────────

def test_session_overview_shape():
    o = call("get_session_context")["data"]["session"]
    assert o["tempo"] > 0 and len(o["time_signature"]) == 2
    assert all(t["kind"] in ("midi", "audio", "group") for t in o["tracks"])
    assert "selection" in o and "cue_points" in o


# ── tracks, clips, notes ─────────────────────────────────────────────────

def test_track_create_rename_duplicate_delete():
    n = len(structure()["tracks"])
    report = changes([{"op": "track.create_midi", "args": {}},
                      {"op": "track.set_properties", "args": {"track_index": n, "name": "ACA Test Track"}}])
    assert report["state"] == "completed" and report["verification"]["verified_operations"] >= 1, report
    assert structure()["tracks"][n][0] == "ACA Test Track"
    dup = changes([{"op": "track.duplicate", "args": {"index": n, "expected_name": "ACA Test Track"}}])
    assert dup["state"] == "completed", dup
    names = [t[0] for t in structure()["tracks"]]
    assert names[n + 1].startswith("ACA Test Track")
    cleanup = changes([{"op": "track.delete", "args": {"index": n + 1, "expected_name": names[n + 1]}},
                       {"op": "track.delete", "args": {"index": n, "expected_name": "ACA Test Track"}}], confirm=True)
    assert cleanup["state"] == "completed", cleanup


def test_midi_clip_notes_insert_and_replace():
    n = len(structure()["tracks"])
    notes = [{"pitch": 60, "start_time": 0.0, "duration": 1.0, "velocity": 100},
             {"pitch": 64, "start_time": 1.0, "duration": 0.5, "velocity": 90, "mute": True}]
    report = changes([{"op": "track.create_midi", "args": {}},
                      {"op": "track.set_properties", "args": {"track_index": n, "name": "ACA Notes"}},
                      {"op": "clip.create_with_notes", "args": {"track_index": n, "clip_index": 0, "length": 4.0,
                                                                "notes": notes}}])
    assert report["state"] == "completed", report
    read = conn().send_command("get_clip_notes", {"track_index": n, "clip_index": 0})
    assert [(x["pitch"], x["start_time"], x["duration"], x["mute"]) for x in read["notes"]] == \
        [(60, 0.0, 1.0, False), (64, 1.0, 0.5, True)]
    replaced = changes([{"op": "notes.replace", "args": {"track_index": n, "clip_index": 0, "notes": [
        {"pitch": 67, "start_time": 2.0, "duration": 0.25, "velocity": 80, "probability": 0.5}]}}], confirm=True)
    assert replaced["state"] == "completed", replaced
    read = conn().send_command("get_clip_notes", {"track_index": n, "clip_index": 0})
    assert [(x["pitch"], x["start_time"]) for x in read["notes"]] == [(67, 2.0)]
    dup = changes([{"op": "clip.duplicate", "args": {"track_index": n, "clip_index": 0}}])
    assert dup["state"] == "completed", dup
    assert changes([{"op": "track.delete", "args": {"index": n, "expected_name": "ACA Notes"}}],
                   confirm=True)["state"] == "completed"


# ── devices ──────────────────────────────────────────────────────────────

def test_device_load_parameters_and_delete():
    n = len(structure()["tracks"])
    report = changes([{"op": "track.create_midi", "args": {}},
                      {"op": "track.set_properties", "args": {"track_index": n, "name": "ACA Devices"}},
                      {"op": "device.load", "args": {"track_index": n, "name": "Drift", "category": "instruments"}},
                      {"op": "device.load", "args": {"track_index": n, "name": "Reverb", "category": "audio_effects"}}])
    assert report["state"] == "completed", report
    devices = [d["name"] for d in conn().send_command("get_track_devices", {"track_index": n})["devices"]]
    assert devices[0] == "Drift" and "Reverb" in devices
    params = changes([{"op": "device.set_parameters",
                       "args": {"track_index": n, "device_index": 1, "values": {"Dry/Wet": "25%"}}}])
    assert params["state"] == "completed", params
    assert changes([{"op": "device.delete", "args": {"track_index": n, "device_index": 1}},
                    {"op": "track.delete", "args": {"index": n, "expected_name": "ACA Devices"}}],
                   confirm=True)["state"] == "completed"


# ── arrangement ──────────────────────────────────────────────────────────

def test_locators_inside_and_beyond_the_arrangement():
    length = call("get_session_context")["data"]["session"]["song_length"]
    inside, beyond = 8.0, float(length) + 64.0
    report = changes([{"op": "locator.create_batch", "args": {"locators": [{"name": "ACA A", "time": inside},
                                                                            {"name": "ACA Far", "time": beyond}]}}])
    assert any("end of the Arrangement" in i for i in report["warnings"]), report
    assert inside in structure()["cues"] and beyond not in structure()["cues"]
    assert changes([{"op": "locator.delete_batch", "args": {"times": [inside]}}], confirm=True)["state"] == "completed"


# ── failure handling ─────────────────────────────────────────────────────

def test_invalid_and_unsafe_requests_change_nothing():
    before = structure()
    from aca.mcp.service import SERVICE
    rejected = SERVICE.change([{"op": "track.delete", "args": {"index": 0}}], "autopilot")
    assert rejected["state"] == "rejected" and not rejected["success"]
    wrong = changes([{"op": "track.delete", "args": {"index": 0, "expected_name": "No Such Track"}}], confirm=True)
    assert wrong["state"] in ("rolled_back", "recovery_incomplete") and not wrong["success"]
    assert structure() == before


def test_forced_failure_rolls_back_a_session_build():
    from aca.contracts.daw import ErrorInfo, OperationResult
    import json
    from pathlib import Path
    from aca.devices import DeviceRegistry
    from aca.mcp.service import _default_adapter
    from aca.operations import execute, plan_operations
    from aca.templates import engine
    real = _default_adapter()

    class FailOnSecondTrack:
        name = real.name

        def __init__(self):
            self.n = 0

        def __getattr__(self, attr):
            return getattr(real, attr)

        def execute(self, op):
            if op.op == "track.create_midi":
                self.n += 1
                if self.n == 2:
                    return OperationResult(op_id=op.op_id, op=op.op, status="failed",
                                           error=ErrorInfo(code="daw.rejected", category="daw", message="forced"))
            return real.execute(op)

    before = structure()
    session = real.session()
    state = {"track_count": len(session.track_names), "return_count": len(session.return_names),
             "return_names": session.return_names,
             "scenes": [{"name": x.name, "has_clips": x.has_clips} for x in session.scenes]}
    spec = json.loads((Path(__file__).resolve().parents[1] / "fixtures" / "build_specs" / "lofi.json").read_text())
    steps = engine.plan_build(spec, state)["steps"]
    plan = plan_operations("live rollback", steps, session, DeviceRegistry(lambda q, c: real.browse(q, c)), real.name)
    report = execute(plan, FailOnSecondTrack())
    assert report.status == "rolled_back", report.left_behind
    assert structure() == before


# ── universal template builder ───────────────────────────────────────────

def _run_template(**kwargs):
    pending = call("build_template", mode="autopilot", **kwargs)
    if pending["state"] == "awaiting_approval":
        return pending, call("execute_production_plan", operation_id=pending["operation_id"])
    return pending, pending


def test_template_preview_resolves_devices_against_this_live():
    pv = call("preview_template", name="house", options={"level": "intermediate"})
    assert pv["success"], pv
    d = pv["data"]
    assert d["device_check"] == "live"
    assert all(r["status"] != "unconfirmed" for r in d["devices"]), d["devices"]
    assert d["missing_dependencies"]["blocking"] == []


def test_template_new_target_refuses_the_test_project():
    before = structure()
    out = call("build_template", name="pop", target="new")
    assert not out["success"] and out["errors"][0]["code"] == "dependency.missing", out
    assert structure() == before


def test_template_add_builds_verifies_and_undoes():
    before = structure()
    pending, done = _run_template(name="techno", options={"level": "beginner"}, target="add")
    built = done["state"] in ("completed", "completed_with_issues")
    try:
        assert built, done
        assert done["verification"]["unverified_operations"] == 0, done
        after = structure()
        assert after["tempo"] == before["tempo"] and after["key"] == before["key"]       # add keeps song settings
        assert after["tracks"][: len(before["tracks"])] == before["tracks"]              # existing work untouched
        new = after["tracks"][len(before["tracks"]):]
        assert [t[0] for t in new] == ["Kick", "Hats & Perc", "Rumble", "Motif"]
        assert all(t[1] for t in new), new                                               # every track got a device
        assert all(t[2] and all(n for _, n in t[2]) for t in new), new                   # clips with notes
        assert pending["data"]["template_preview"]["manual_steps"]
    finally:
        if built:                                                       # never leave the build in the test project
            undo = call("undo_last_operation", confirm=True)
            assert undo["success"], undo
    assert structure() == before


def test_template_partial_group_build_and_undo():
    before = structure()
    _, done = _run_template(name="beatmaking", options={"only_groups": ["Drums"], "level": "beginner"}, target="add")
    assert done["state"] in ("completed", "completed_with_issues"), done
    new = structure()["tracks"][len(before["tracks"]):]
    assert [t[0] for t in new] == ["Kick", "Snare", "Hats"]
    kick = conn().send_command("get_clip_notes", {"track_index": len(before["tracks"]), "clip_index": next(
        i for i, _ in new[0][2])})
    assert {n["pitch"] for n in kick["notes"]} == {36}
    assert call("undo_last_operation", confirm=True)["success"]
    assert structure() == before


# ── 1.12: api_probe, audition, in-place variation, automation, Arrangement ─

def _scratch_clip():
    """A named MIDI track with one 4-bar clip, created for the test (removed by the caller)."""
    n = len(structure()["tracks"])
    notes = [{"pitch": 36 + (i % 2) * 2, "start_time": i * 0.5, "duration": 0.25, "velocity": 100} for i in range(32)]
    r = changes([{"op": "track.create_midi", "args": {}},
                 {"op": "track.set_properties", "args": {"track_index": n, "name": "ACA 1.12"}},
                 {"op": "clip.create_with_notes", "args": {"track_index": n, "clip_index": 0, "length": 16.0,
                                                           "notes": notes, "name": "ACA clip"}}])
    assert r["state"] == "completed", r
    return n


def _drop(n):
    assert changes([{"op": "track.delete", "args": {"index": n, "expected_name": "ACA 1.12"}}], confirm=True)["state"] == "completed"


def test_api_probe_reports_this_live():
    f = conn().send_command("api_probe", {})["features"]
    print("api_probe:", f)                                     # recorded for LIVE_API_NOTES
    assert f["clip_fire"] and f["stop_all_clips"] and f["arrangement_clips"]


def test_audition_launches_and_stops_without_changing_the_set():
    n = _scratch_clip()
    before = structure()
    out = call("audition", track_index=n, clip_index=0)
    assert out["success"], out
    assert call("stop_audition")["success"]
    assert structure() == before
    _drop(n)


def test_vary_in_place_and_undo_on_live():
    n = _scratch_clip()
    original = conn().send_command("get_clip_notes", {"track_index": n, "clip_index": 0})["notes"]
    pending = call("vary_clip", track_index=n, clip_index=0, kind="groove_accents", target="in_place", mode="autopilot")
    if pending["state"] == "awaiting_approval":
        pending = call("execute_production_plan", operation_id=pending["operation_id"])
    assert pending["success"], pending
    assert call("undo_last_operation", confirm=True)["success"]
    after = conn().send_command("get_clip_notes", {"track_index": n, "clip_index": 0})["notes"]
    assert [(x["pitch"], x["start_time"], x["velocity"]) for x in after] == [(x["pitch"], x["start_time"], x["velocity"]) for x in original]
    _drop(n)


def test_fade_automation_and_undo_on_live():
    f = conn().send_command("api_probe", {})["features"]
    if not f.get("clip_envelopes"):
        pytest.skip("this Live does not expose clip envelopes: %s" % f)
    n = _scratch_clip()
    out = call("add_transition_automation", kind="fade_out", track_index=n, clip_index=0, mode="autopilot")
    if out["state"] == "awaiting_approval":
        out = call("execute_production_plan", operation_id=out["operation_id"])
    assert out["success"] and out["verification"]["unverified_operations"] == 0, out
    target = {"kind": "mixer", "param": "volume"}
    read = conn().send_command("get_clip_envelope", {"track_index": n, "clip_index": 0, "target": target, "times": [0.0, 15.0]})
    assert read["exists"] and read["values"][0] > read["values"][1]
    assert call("undo_last_operation", confirm=True)["success"]
    assert not conn().send_command("get_clip_envelope", {"track_index": n, "clip_index": 0, "target": target, "times": []})["exists"]
    _drop(n)


def test_arrange_scenes_and_undo_on_live():
    n = _scratch_clip()
    before = structure()
    out = call("arrange_scenes", scenes=[0], add_locators=False, mode="autopilot")
    if out["state"] == "awaiting_approval":
        out = call("execute_production_plan", operation_id=out["operation_id"])
    assert out["success"], out
    clips = conn().send_command("get_arrangement_clips", {"track_index": n})
    assert clips
    undo = call("undo_last_operation", confirm=True)
    assert undo["success"], undo                                # needs Track.delete_clip on this Live
    assert structure() == before
    _drop(n)
