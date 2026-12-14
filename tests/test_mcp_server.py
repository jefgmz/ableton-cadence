"""The MCP server surface: discovery, result shape, validation, modes, errors, confirm, status, undo."""

import asyncio
import json

import pytest

import aca.mcp.server as server
from aca.contracts.daw import ProbeResult
from aca.integrations.fake import FakeAdapter
from aca.mcp.service import SERVICE

EXPECTED_TOOLS = {
    "get_session_status", "get_session_context", "get_track_details", "get_selected_clip", "install_remote_script",
    "create_track", "rename_track", "delete_track", "duplicate_track", "create_midi_clip", "add_midi_notes",
    "modify_midi_notes", "duplicate_clip", "vary_clip",
    "set_song", "create_song_structure", "add_arrangement_marker", "arrange_scenes",
    "audition", "stop_audition", "add_transition_automation",
    "get_available_devices", "get_device_parameters", "insert_device", "set_device_parameter",
    "generate_part", "list_styles", "get_style", "interpret_idea", "plan_from_idea", "build_from_idea", "export_idea_midi",
    "list_templates", "get_template_details", "preview_template", "build_template", "save_template", "import_template",
    "export_template",
    "diagnose_project", "ask_coach", "get_lesson", "explain_pattern", "explain_progression", "teach_transition",
    "create_exercise", "analyze_audio",
    "execute_production_plan", "get_operation_status", "undo_last_operation",
}
RESULT_KEYS = {"success", "state", "operation_id", "message", "data", "warnings", "errors", "verification"}
BROWSER = {"Selectah Kit.adg": 1, "Skanker Bass.adg": 1, "Reggae Chords Guitar.adv": 1, "Drift": 1,
           "Glue Compressor": 2, "EQ Eight": 2, "Compressor": 2, "Auto Filter": 2, "Reverb": 2, "Echo": 2}


@pytest.fixture
def fake(monkeypatch, tmp_path):
    monkeypatch.setenv("ACA_DATA_DIR", str(tmp_path))
    adapter = FakeAdapter(browser=BROWSER)
    monkeypatch.setattr(SERVICE, "adapter_factory", lambda: adapter)
    SERVICE.last = None
    return adapter


@pytest.fixture
def autopilot(tmp_path):
    (tmp_path / "profile.json").write_text(json.dumps({"mode": "autopilot", "max_mode": "autopilot"}))


def tool(tool_name, **kwargs):
    return server.mcp._tool_manager._tools[tool_name].fn(**kwargs)


# ── discovery ────────────────────────────────────────────────────────────

def test_tool_discovery_matches_the_spec_and_omits_impossible_tools():
    tools = asyncio.run(server.mcp.list_tools())
    names = {t.name for t in tools}
    assert names == EXPECTED_TOOLS
    assert "create_track_group" not in names and "move_track" not in names   # Live's API cannot do these
    assert all((t.description or "").strip() for t in tools)
    assert all(t.inputSchema.get("type") == "object" for t in tools)


def test_resource_and_prompt_discovery():
    uris = {str(r.uri) for r in asyncio.run(server.mcp.list_resources())}
    assert uris == {"ableton://session/current", "ableton://session/tracks", "ableton://session/capabilities",
                    "producer://profile", "producer://available-devices", "library://templates",
                    "library://styles", "library://patterns", "server://tools"}
    prompts = {p.name for p in asyncio.run(server.mcp.list_prompts())}
    assert prompts == {"start_new_song", "create_production_template", "generate_drum_groove", "create_bassline",
                       "generate_chord_progression", "develop_arrangement", "analyze_project", "improve_track",
                       "learn_live_feature"}


def test_resources_and_prompts_render(fake):
    styles = json.loads(asyncio.run(server.mcp.read_resource("library://styles"))[0].content)
    assert {g["id"] for g in styles} >= {"reggae", "pop"}
    patterns = json.loads(asyncio.run(server.mcp.read_resource("library://patterns"))[0].content)
    assert len(patterns["patterns"]) >= 40
    session = json.loads(asyncio.run(server.mcp.read_resource("ableton://session/current"))[0].content)
    assert session["connected"] and session["tracks"]
    prof = json.loads(asyncio.run(server.mcp.read_resource("producer://profile"))[0].content)
    assert prof["effective_mode"] == "copilot"
    prompt = asyncio.run(server.mcp.get_prompt("start_new_song", {"genre": "reggae"}))
    assert "reggae" in prompt.messages[0].content.text


# ── result shape ─────────────────────────────────────────────────────────

@pytest.mark.parametrize("name,kwargs", [
    ("get_session_status", {}), ("get_session_context", {"capability_details": True}), ("get_track_details", {"track_index": 0}),
    ("list_styles", {}), ("generate_part", {"pattern": "drums/one_drop"}), ("get_lesson", {"topic": "scenes"}),
    ("create_track", {"kind": "midi", "name": "Keys"}), ("create_track", {"kind": "video"}),
    ("get_operation_status", {"operation_id": "plan_nope"}),
])
def test_every_tool_returns_the_same_structured_shape(fake, name, kwargs):
    out = tool(name, **kwargs)  # noqa
    assert set(out) == RESULT_KEYS and isinstance(out["warnings"], list) and isinstance(out["errors"], list)


def test_structured_content_through_the_protocol(fake):
    content, structured = asyncio.run(server.mcp.call_tool("get_session_context", {}))
    assert structured["success"] is True and structured["data"]["session"]["tracks"]


# ── validation and unsupported ───────────────────────────────────────────

@pytest.mark.parametrize("name,kwargs,code", [
    ("create_track", {"kind": "video"}, "input.invalid"),
    ("set_song", {"numerator": 7, "denominator": 3}, "input.invalid"),
    ("set_song", {"numerator": 7}, "input.invalid"),
    ("modify_midi_notes", {"track_index": 0, "clip_index": 0, "delete": True}, "input.invalid"),
    ("generate_part", {"pattern": "chords/sustained", "progression": "I XIV"}, "input.invalid"),
    ("generate_part", {"role": "kazoo"}, "input.invalid"),
    ("add_arrangement_marker", {"name": "x"}, "input.invalid"),
])
def test_invalid_input_is_rejected_and_changes_nothing(fake, name, kwargs, code):
    out = tool(name, **kwargs)
    assert out["success"] is False and out["errors"][0]["code"] == code
    assert fake.calls == []


def test_unsupported_operation_is_reported_not_simulated(fake):
    out = SERVICE.change([{"op": "device.insert_native", "args": {"track_index": 0, "name": "Reverb"}}], None)
    assert out["success"] is False and out["errors"][0]["code"] == "capability.unavailable"
    assert "12.3" in out["message"] and fake.calls == []


def test_disconnected_live_is_reported_by_reads_and_writes(monkeypatch, tmp_path):
    monkeypatch.setenv("ACA_DATA_DIR", str(tmp_path))

    class Down(FakeAdapter):
        def probe(self):
            return ProbeResult(adapter="ableton_remote_script", connected=False, error="Could not connect to Ableton")
    monkeypatch.setattr(SERVICE, "adapter_factory", lambda: Down())
    for out in (tool("get_session_status"), tool("get_track_details", track_index=0), tool("create_track", kind="midi")):
        assert out["success"] is False and out["errors"][0]["code"] == "bridge.unreachable"
    assert tool("list_styles")["success"] and tool("generate_part", role="bass")["success"]   # offline tools still work


# ── modes, approval, confirm, status ─────────────────────────────────────

def test_copilot_plans_first_and_success_is_false_until_executed(fake):
    out = tool("create_track", kind="midi", name="Keys")
    assert out["success"] is False and out["state"] == "awaiting_approval" and out["operation_id"]
    assert len(fake.tracks) == 4
    status = tool("get_operation_status", operation_id=out["operation_id"])
    assert status["state"] == "awaiting_approval"
    done = tool("execute_production_plan", operation_id=out["operation_id"])
    assert done["success"] and done["state"] == "completed" and done["verification"]["status"] == "verified"
    assert fake.tracks[-1].name == "Keys"
    assert tool("get_operation_status", operation_id=out["operation_id"])["state"] == "completed"
    again = tool("execute_production_plan", operation_id=out["operation_id"])
    assert again["success"] is False and again["errors"][0]["code"] == "operation.already_ran"


def test_the_client_cannot_raise_itself_to_autopilot(fake):
    out = tool("create_track", kind="midi", mode="autopilot")
    assert out["state"] == "awaiting_approval" and any("above this producer's allowed maximum" in w
                                                       for w in out["warnings"])


def test_profile_ceiling_allows_autopilot_in_one_call(fake, autopilot):
    out = tool("create_track", kind="midi", name="Keys")
    assert out["success"] and out["state"] == "completed" and len(fake.tracks) == 5
    assert tool("rename_track", track_index=4, name="Piano", mode="guided")["state"] == "awaiting_approval"


def test_destructive_actions_stop_even_in_autopilot_and_need_confirm(fake, autopilot):
    out = tool("delete_track", track_index=3, expected_name="4-Audio")
    assert out["state"] == "awaiting_approval" and out["data"]["requires_confirm"]
    refused = tool("execute_production_plan", operation_id=out["operation_id"])
    assert refused["errors"][0]["code"] == "confirm.required" and len(fake.tracks) == 4
    done = tool("execute_production_plan", operation_id=out["operation_id"], confirm=True)
    assert done["success"] and len(fake.tracks) == 3


def test_failed_operation_reports_rollback_not_success(fake, autopilot):
    fake.fail_ops["track.set_properties"] = 1
    out = tool("create_track", kind="midi", name="Keys")
    assert out["success"] is False and out["state"] == "rolled_back" and len(fake.tracks) == 4
    assert out["errors"][0]["message"].startswith("injected failure")


# ── MIDI tools and undo ──────────────────────────────────────────────────

def _clip(fake):
    tool("create_midi_clip", track_index=0, clip_index=0, length_beats=4, notes=[
        {"pitch": 60, "start_time": 0, "duration": 1, "velocity": 100},
        {"pitch": 64, "start_time": 1, "duration": 1, "velocity": 90}])


def test_modify_and_undo_restores_previous_notes(fake, autopilot):
    _clip(fake)
    out = tool("modify_midi_notes", track_index=0, clip_index=0, transpose=2)
    assert out["success"], out
    assert [n["pitch"] for n in fake.clip_notes(0, 0)] == [62, 66]
    preview = tool("undo_last_operation")
    assert preview["state"] == "awaiting_approval"
    undone = tool("undo_last_operation", confirm=True)
    assert undone["success"] and [n["pitch"] for n in fake.clip_notes(0, 0)] == [60, 64]


def test_add_and_delete_notes(fake, autopilot):
    _clip(fake)
    assert tool("add_midi_notes", track_index=0, clip_index=0,
                notes=[{"pitch": 67, "start_time": 2, "duration": 1}])["success"]
    assert len(fake.clip_notes(0, 0)) == 3
    assert tool("modify_midi_notes", track_index=0, clip_index=0, delete=True, filter={"pitch_min": 64})["success"]
    assert [n["pitch"] for n in fake.clip_notes(0, 0)] == [60]


def test_undo_refuses_when_the_set_changed(fake, autopilot):
    tool("create_track", kind="midi", name="Keys")
    fake.tracks[0].name = "Producer edit"
    out = tool("undo_last_operation", confirm=True)
    assert out["success"] is False and out["errors"][0]["code"] == "session.changed"


# ── creative and workflow ────────────────────────────────────────────────

def test_generation_returns_midi_without_touching_live_unless_asked(fake):
    out = tool("generate_part", pattern="bass/one_drop", progression="i iv", key="A", scale="minor")
    assert out["success"] and out["data"]["notes"] and fake.calls == []
    listing = tool("generate_part", role="drums", tag="reggae")
    assert {p["id"] for p in listing["data"]["patterns"]} >= {"drums/one_drop", "drums/steppers"}
    planned = tool("generate_part", pattern="drums/one_drop", write_to={"track_index": 0, "clip_index": 1})
    assert planned["state"] == "awaiting_approval" and fake.calls == []
    assert any("draft" in w for w in planned["warnings"])


def test_song_settings_and_track_details(fake, autopilot):
    assert tool("set_song", tempo=98, numerator=6, denominator=8, key="A", scale="minor")["success"]
    assert fake.tempo == 98 and fake.root_note == 9 and fake.scale_name == "Minor"
    details = tool("get_track_details", track_index=0, include_parameters=True)
    assert details["success"] and "devices" in details["data"]
    assert tool("get_track_details")["data"]["name"] == fake.tracks[0].name              # the selected track


def test_diagnose_gives_next_steps_and_lessons_explain_live_concepts(fake):
    out = tool("diagnose_project")
    assert out["success"] and out["data"]["next_steps"] and fake.calls == []
    concept = tool("get_lesson", topic="sidechain")
    assert concept["success"]
    assert tool("get_lesson", topic="no such thing at all")["errors"][0]["alternatives"]


# ── creative engine tools ────────────────────────────────────────────────

def test_interpret_and_plan_tools_do_not_touch_live(fake):
    before = list(fake.session().track_names)
    r = tool("interpret_idea", idea="dark melodic house in F# minor, no drums")
    assert r["success"] and r["data"]["intent"]["subgenre"] == "melodic_house"
    plan = tool("plan_from_idea", idea="roots reggae song", seed=3)
    assert plan["success"] and plan["data"]["style"] == "reggae"
    assert plan["data"]["validation"]["review_status"] == "draft"
    assert list(fake.session().track_names) == before
    bad = tool("plan_from_idea", idea="pop", overrides={"tempo_bpm": "fast"})
    assert not bad["success"]


def test_styles_tools(fake, tmp_path):
    (tmp_path / "styles").mkdir()
    (tmp_path / "styles" / "mine.json").write_text(json.dumps({"id": "mine", "name": "Mine", "base": "house"}))
    listed = tool("list_styles")["data"]["families"]
    assert listed["mine"]["user_defined"] and "deep_house" in listed["house"]["subgenres"]
    hybrid = tool("get_style", style="afro house", blend_with="jazz", blend_weight=0.5)
    assert hybrid["data"]["hybrid_of"] == ["afro_house", "jazz"]
    assert not tool("get_style", style="polka-core")["success"]


def test_build_from_idea_previews_then_executes(fake):
    preview = tool("build_from_idea", idea="deep house loop in A minor", seed=2)
    assert preview["state"] == "awaiting_approval", preview
    assert preview["data"]["plan"]["style"] == "house/deep_house"
    done = tool("execute_production_plan", operation_id=preview["operation_id"])
    assert done["success"], done


def test_export_idea_midi_writes_a_file(fake, tmp_path):
    out = tool("export_idea_midi", idea="lofi hip hop beat", seed=1)
    path = out["data"]["path"]
    assert path.startswith(str(tmp_path)) and open(path, "rb").read(4) == b"MThd"


# ── universal template builder ───────────────────────────────────────────

def test_template_tools_list_details_and_preview(fake):
    rows = tool("list_templates", category="workflow")["data"]["templates"]
    assert {"songwriting", "beatmaking", "recording"} <= {r["id"] for r in rows}
    details = tool("get_template_details", name="house")
    assert details["data"]["template"]["format"] == "aca.template" and "options" in details["data"]
    pv = tool("preview_template", name="house", options={"level": "beginner"})
    assert pv["success"] and pv["data"]["device_check"] == "live"
    assert "Nothing has changed" in pv["message"] and pv["data"]["text"]
    bad = tool("preview_template", name="house", options={"level": "wizard"})
    assert not bad["success"]


def test_build_template_previews_then_executes(fake):
    pending = tool("build_template", name="techno", options={"level": "beginner"}, target="add")
    assert pending["state"] == "awaiting_approval", pending
    assert pending["data"]["template_preview"]["manual_steps"]
    done = tool("execute_production_plan", operation_id=pending["operation_id"])
    assert done["success"], done
    assert "Kick" in [t.name for t in fake.tracks]
    assert fake.tracks[0].name == "1-MIDI"


def test_build_template_new_target_refuses_a_used_set(fake):
    fake.tracks[0].name = "My Song"
    out = tool("build_template", name="pop", target="new")
    assert not out["success"] and out["errors"][0]["code"] == "dependency.missing"


def test_template_storage_tools(fake, tmp_path):
    assert tool("save_template", name="My Pop", base="pop")["success"]                      # duplicate
    exported = tool("export_template", name="my_pop")
    path = exported["data"]["path"]
    assert path.startswith(str(tmp_path))
    assert not tool("export_template", name="my_pop")["success"]            # no silent overwrite
    imported = tool("import_template", source=path, rename="Pop Copy")
    assert imported["success"] and imported["data"]["id"] == "pop_copy"
    slow = tool("save_template", name="Pop Slow", base="pop_copy", changes={"tempo": {"bpm": 100}})
    assert slow["success"] and slow["data"]["derived_from"].startswith("pop_copy@")
    saved = tool("save_template", name="Pop Drums", base="pop", preset_options={"only_groups": ["Drums"]})
    assert saved["success"]
    pv = tool("preview_template", name="", preset="Pop Drums")
    assert pv["success"] and pv["data"]["track_count"] == 1
    assert not tool("save_template", name="Nothing")["success"]
    assert not tool("save_template", name="pop", base="house")["success"]                  # built-ins are protected


def test_generate_part_lists_by_meter_and_renders(fake):
    rows = tool("generate_part", role="drums", meter="3/4")["data"]["patterns"]
    assert [r["id"] for r in rows] == ["drums/waltz"]
    out = tool("generate_part", pattern="bass/one_drop", key="A", scale="minor", progression="i iv", bars=2)
    assert out["success"] and out["data"]["length_beats"] == 8.0 and out["data"]["notes"]
    assert not tool("generate_part", pattern="drums/nope")["success"]


def test_generate_part_into_a_new_track(fake, autopilot):
    fake.browser["808 Core Kit.adg"] = 1
    out = tool("generate_part", pattern="drums/four_on_floor", bars=2, write_to={"new_track": "House Drums"})
    assert out["success"], out
    assert fake.tracks[-1].name == "House Drums" and fake.tracks[-1].clips[0].note_list


# ── music coach and project doctor ───────────────────────────────────────

def _coach_set(fake):
    from aca import patterns as pl
    from aca.integrations.fake import FakeClip, FakeDevice
    lib = pl.library()
    for i, (name, pid) in enumerate((("Drums", "drums/pop_backbeat"), ("Bass", "bass/root_eighths"))):
        notes = pl.render(lib.get(pid), "A", 4, pl.context("A", "minor", "i VI III VII"))
        fake.tracks[i].name = name
        fake.tracks[i].devices.append(FakeDevice("Drift", 1))
        fake.tracks[i].clips[0] = FakeClip(name=name, length=16.0, notes=len(notes), note_list=notes)


def test_doctor_and_coach_tools_are_read_only(fake):
    _coach_set(fake)
    before = ([t.name for t in fake.tracks], {i: dict(t.clips) for i, t in enumerate(fake.tracks)})
    report = tool("diagnose_project")
    assert report["success"] and report["data"]["read_only"] is True and "Read-only" in report["message"]
    assert report["data"]["recommendations"] and report["data"]["not_checked"]
    assert not tool("diagnose_project", areas=["vibes"])["success"]
    answer = tool("ask_coach", question="my bass sounds muddy", level="intermediate")
    assert answer["success"] and answer["data"]["needs_audio"]
    assert tool("get_lesson")["data"]["lessons"]
    assert tool("get_lesson", topic="groove_development", level="beginner")["data"]["note"]
    assert tool("explain_pattern", track_index=0, clip_index=0)["success"]
    assert tool("explain_pattern", pattern="drums/one_drop")["success"]
    assert tool("vary_clip", track_index=0, clip_index=0, kind="groove_ghost_notes")["success"]      # preview only
    assert tool("explain_progression", track_index=1, clip_index=0)["success"] is False   # a bass line has no chords
    assert tool("explain_progression", progression="I V vi IV", key="C")["success"]
    assert tool("teach_transition", kind="breakdown")["success"]
    assert tool("create_exercise", focus="drums")["success"]
    assert fake.calls == [] and before == ([t.name for t in fake.tracks], {i: dict(t.clips) for i, t in enumerate(fake.tracks)})


def test_coach_tool_errors(fake):
    _coach_set(fake)
    assert tool("ask_coach", question="x", level="guru")["errors"][0]["code"] == "input.invalid"
    assert tool("explain_pattern", track_index=9, clip_index=0)["errors"][0]["code"] == "input.invalid"
    assert tool("explain_pattern", track_index=0, clip_index=5)["errors"][0]["code"] == "input.invalid"
    from aca.integrations.fake import FakeClip
    fake.tracks[2].clips[0] = FakeClip(name="vox", length=8.0, notes=0)
    audio_clip = tool("explain_pattern", track_index=2, clip_index=0)
    assert audio_clip["errors"][0]["code"] == "analysis.unsupported"
    assert tool("get_lesson", topic="underwater basket weaving")["errors"][0]["code"] == "topic.unknown"


def test_analyze_audio_never_pretends(fake):
    for kind in ("spectral", "loudness", "phase", "masking", "transients", "mix"):
        out = tool("analyze_audio", kind=kind)
        assert not out["success"] and out["errors"][0]["code"] == "analysis.unavailable"
        assert out["errors"][0]["alternatives"]


def test_learning_examples_are_created_only_after_approval(fake):
    _coach_set(fake)
    original = list(fake.tracks[0].clips[0].note_list)
    pending = tool("vary_clip", track_index=0, clip_index=0, kind="groove_accents", target="new_slot")
    assert pending["state"] == "awaiting_approval" and pending["data"]["variation"]["changes"]
    assert fake.calls == []                                                    # nothing happens before approval
    done = tool("execute_production_plan", operation_id=pending["operation_id"])
    assert done["success"], done
    assert fake.tracks[0].clips[1].note_list and "groove_accents" in fake.tracks[0].clips[1].name
    assert fake.tracks[0].clips[0].note_list == original                        # the original is untouched
    lesson = tool("explain_progression", progression="i VI III VII", key="A", scale="minor", create_in_live=True)
    assert lesson["state"] == "awaiting_approval"
    assert tool("execute_production_plan", operation_id=lesson["operation_id"])["success"]
    assert len(fake.tracks[-1].clips) == 2


# ── tool profiles and annotations ────────────────────────────────────────

def test_every_tool_is_grouped_and_annotated():
    from aca.mcp import catalog
    tools = server.mcp._tool_manager._tools
    grouped = [t for _, _, ts in catalog.GROUPS for t in ts]
    assert set(grouped) == set(tools) and len(grouped) == len(set(grouped))
    for name, t in tools.items():
        a = t.annotations
        assert a is not None and a.title and a.openWorldHint is False
        assert not (a.readOnlyHint and a.destructiveHint), name
    assert tools["delete_track"].annotations.destructiveHint and tools["get_session_context"].annotations.readOnlyHint
    assert not tools["build_template"].annotations.readOnlyHint


def test_profiles_keep_a_way_to_approve_and_undo(monkeypatch):
    from mcp.server.fastmcp import FastMCP
    from aca.mcp import catalog
    assert len(catalog.ESSENTIALS) <= 25 and len(catalog.STANDARD) <= 40
    for name, keep in catalog.PROFILES.items():
        if keep:
            assert {"execute_production_plan", "undo_last_operation", "get_operation_status"} <= set(keep), name
            assert set(keep) <= set(server.mcp._tool_manager._tools)
    copy = FastMCP("t")
    copy._tool_manager._tools = dict(server.mcp._tool_manager._tools)
    applied = catalog.apply(copy, "essentials")
    assert applied["tools"] == len(catalog.ESSENTIALS) and "delete_track" in applied["removed"]
    monkeypatch.setenv("ACA_TOOL_PROFILE", "standard")
    assert catalog.selected_profile() == "standard"
    monkeypatch.setenv("ACA_TOOL_PROFILE", "nonsense")
    assert catalog.selected_profile() == "standard"


def test_profile_from_producer_profile(fake, tmp_path, monkeypatch):
    from aca.mcp import catalog
    monkeypatch.delenv("ACA_TOOL_PROFILE", raising=False)
    (tmp_path / "profile.json").write_text(json.dumps({"tool_profile": "essentials"}))
    assert catalog.selected_profile() == "essentials"


def test_tools_resource_lists_groups():
    out = json.loads(server.server_tools())
    assert out["profiles"]["essentials"] == len(__import__("aca.mcp.catalog", fromlist=["x"]).ESSENTIALS) and any(g["id"] == "playback" for g in out["groups"])


# ── audition, in-place variation, automation, arrangement ────────────────

def _clip_set(fake):
    from aca.integrations.fake import FakeClip, FakeDevice
    from aca import patterns as pl
    drums = pl.render(pl.library().get("drums/pop_backbeat"), "A", 2, pl.context())
    bass = pl.render(pl.library().get("bass/root_eighths"), "A", 1, pl.context("A", "minor", "i"))
    fake.tracks[0].name, fake.tracks[1].name = "Drums", "Bass"
    fake.tracks[0].devices.append(FakeDevice("Drift", 1))
    fake.tracks[0].clips[0] = FakeClip("Beat", 8.0, len(drums), note_list=drums)
    fake.tracks[1].clips[0] = FakeClip("Bass A", 4.0, len(bass), note_list=bass)
    fake.tracks[0].clips[1] = FakeClip("Beat B", 8.0, len(drums), note_list=drums)
    fake.scenes[0], fake.scenes[1] = "Verse", "Chorus"


def test_audition_only_changes_playback(fake):
    _clip_set(fake)
    before = [(t.name, dict(t.clips)) for t in fake.tracks]
    out = tool("audition", track_index=0, clip_index=0)
    assert out["success"] and out["data"]["verified"] is True and "Nothing in the set changed" in out["message"]
    assert tool("audition", scene_index=1)["success"] and fake.playing["scene"] == 1
    assert tool("stop_audition")["success"] and fake.playing["clips"] == []
    assert not tool("audition")["success"]
    assert before == [(t.name, dict(t.clips)) for t in fake.tracks]


def test_audition_reports_a_missing_api(fake):
    _clip_set(fake)
    fake.features["clip_fire"] = False
    out = tool("audition", track_index=0, clip_index=0)
    assert out["errors"][0]["code"] == "capability.unavailable" and out["errors"][0]["alternatives"]


def test_vary_in_place_waits_for_approval_and_undo_restores(fake):
    _clip_set(fake)
    original = [dict(n) for n in fake.tracks[0].clips[0].note_list]
    pending = tool("vary_clip", track_index=0, clip_index=0, kind="groove_ghost_notes", amount=1.0, target="in_place")
    assert pending["state"] == "awaiting_approval", pending
    assert fake.tracks[0].clips[0].note_list == original                # nothing yet
    assert tool("execute_production_plan", operation_id=pending["operation_id"])["success"]
    assert len(fake.tracks[0].clips[0].note_list) > len(original)
    assert tool("undo_last_operation", confirm=True)["success"]
    assert fake.tracks[0].clips[0].note_list == original
    assert not tool("vary_clip", track_index=0, clip_index=0, kind="explode")["success"]
    assert not tool("vary_clip", track_index=0, clip_index=0, target="somewhere")["success"]
    assert tool("vary_clip", track_index=1, clip_index=0, kind="octave_up", target="in_place")["state"] == "awaiting_approval"


def test_filter_sweep_adds_auto_filter_and_undo_removes_the_envelope(fake, autopilot):
    _clip_set(fake)
    fake.browser["Auto Filter"] = 2
    out = tool("add_transition_automation", kind="filter_sweep_up", track_index=0, clip_index=0, start_beat=4.0)
    assert out["success"], out
    assert [d.name for d in fake.tracks[0].devices] == ["Drift", "Auto Filter"]
    envs = fake.tracks[0].clips[0].envelopes
    assert len(envs) == 1 and "'device_index', 1" in next(iter(envs))           # bound to the loaded filter
    assert out["verification"]["unverified_operations"] == 0
    tool("undo_last_operation", confirm=True)
    assert fake.tracks[0].clips[0].envelopes == {} and [d.name for d in fake.tracks[0].devices] == ["Drift"]


def test_fade_refuses_to_overwrite_existing_automation(fake, autopilot):
    _clip_set(fake)
    assert tool("add_transition_automation", kind="fade_out", track_index=1, clip_index=0)["success"]
    again = tool("add_transition_automation", kind="fade_in", track_index=1, clip_index=0)
    assert not again["success"] and len(fake.tracks[1].clips[0].envelopes) == 1
    assert not tool("add_transition_automation", kind="fade_in", track_index=1, clip_index=0, start_beat=9)["success"]


def test_arrange_scenes_fills_sections_adds_locators_and_undoes(fake, autopilot):
    _clip_set(fake)
    fake.song_length = 0.0
    out = tool("arrange_scenes")
    assert out["success"], out
    secs = out["data"]["arrangement"]["sections"]
    assert [(s["name"], s["start_bar"], s["bars"]) for s in secs] == [("Verse", 1, 2), ("Chorus", 3, 2)]
    assert [(c["start"], c["name"]) for c in fake.tracks[1].arrangement] == [(0.0, "Bass A"), (4.0, "Bass A")]  # repeated
    assert [c["start"] for c in fake.tracks[0].arrangement] == [0.0, 8.0]
    assert len(fake.locators) == 2
    tool("undo_last_operation", confirm=True)
    assert fake.tracks[0].arrangement == [] and fake.tracks[1].arrangement == [] and fake.locators == []


def test_arrange_scenes_never_overlaps_existing_material(fake, autopilot):
    _clip_set(fake)
    fake.tracks[0].arrangement.append({"start": 0.0, "end": 12.0, "name": "My take"})
    out = tool("arrange_scenes", scenes=[1], add_locators=False)
    assert out["success"] and fake.tracks[0].arrangement[0]["name"] == "My take"
    assert fake.tracks[0].arrangement[1]["start"] == 12.0                      # right after the existing take
    bad = tool("arrange_scenes", scenes=[1], start_bar=1)
    assert not bad["success"] and "existing" in bad["message"]
    assert not tool("arrange_scenes", scenes=[7])["success"]
