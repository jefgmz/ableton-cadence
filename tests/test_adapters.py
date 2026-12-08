"""DawAdapter implementations: RemoteScriptAdapter mapping and FakeAdapter behaviour."""

from aca.contracts.daw import Operation
from aca.integrations.ableton_remote_script.adapter import RemoteScriptAdapter, classify_error
from aca.integrations.fake import FakeAdapter


class RecordingSend:
    def __init__(self, replies=None, raise_on=None):
        self.calls = []
        self.replies = replies or {}
        self.raise_on = raise_on or {}

    def __call__(self, command, params):
        self.calls.append((command, params))
        if command in self.raise_on:
            raise Exception(self.raise_on[command])
        return self.replies.get(command, {})


def test_probe_reads_versions_and_capabilities():
    send = RecordingSend({"get_script_info": {"name": "AbletonCreativeAssistant", "script_version": "1.10.0",
                                              "live_version": "11.3.22", "python_version": "3.7.0",
                                              "platform": "darwin", "capabilities": ["create_scene", "lom_get"]}})
    adapter = RemoteScriptAdapter(send)
    probe = adapter.probe()
    assert probe.connected and probe.daw.version == "11.3.22" and probe.daw.target_key == "live-11.3.22/macos"
    assert "scene.create" in adapter.supported_operations()
    assert "track.delete" not in adapter.supported_operations()


def test_probe_reports_disconnection_instead_of_raising():
    adapter = RemoteScriptAdapter(RecordingSend(raise_on={"get_script_info": "Could not connect to Ableton"}))
    probe = adapter.probe()
    assert not probe.connected and "connect" in (probe.error or "")


def test_execute_maps_operations_and_created_refs():
    send = RecordingSend({"create_midi_track": {"index": 4, "name": "5-MIDI"},
                          "load_item_on_track": {"new_device_index": 0, "item_name": "Drift"}})
    adapter = RemoteScriptAdapter(send)
    r = adapter.execute(Operation(op_id="a", op="track.create_midi", args={"index": -1}))
    assert r.status == "succeeded" and r.created[0].kind == "track" and r.created[0].index == 4
    r = adapter.execute(Operation(op_id="b", op="device.load", args={"track_index": 4, "uri": "u"}))
    assert r.created[0].kind == "device" and r.created[0].index == 0 and r.created[0].track_index == 4
    assert [c for c, _ in send.calls] == ["create_midi_track", "load_item_on_track"]


def test_execute_turns_bridge_errors_into_structured_results():
    adapter = RemoteScriptAdapter(RecordingSend(raise_on={"create_scene": "Bridge token missing or wrong."}))
    r = adapter.execute(Operation(op_id="a", op="scene.create"))
    assert r.status == "failed" and r.error.code == "bridge.auth_failed"
    assert classify_error("Timeout waiting for Ableton response").changed_state == "unknown"
    assert classify_error("Track index out of range").code == "daw.rejected"


def test_fake_adapter_puts_instruments_first_and_numbers_locators_on_live_11():
    fake = FakeAdapter()
    fake.execute(Operation(op_id="1", op="device.load", args={"track_index": 0, "uri": "fake:Reverb"}))
    r = fake.execute(Operation(op_id="2", op="device.load", args={"track_index": 0, "uri": "fake:Drift"}))
    assert r.actual["new_device_index"] == 0 and [d.name for d in fake.tracks[0].devices] == ["Drift", "Reverb"]
    r = fake.execute(Operation(op_id="3", op="locator.create_batch", args={"locators": [{"name": "Intro", "time": 0}]}))
    assert r.actual["created"][0]["named"] is False
    assert FakeAdapter(live_version="12.4.5").execute(
        Operation(op_id="4", op="locator.create_batch", args={"locators": [{"name": "Intro", "time": 0}]})
    ).actual["created"][0]["named"] is True


def test_fake_adapter_failure_injection_and_safe_delete():
    fake = FakeAdapter()
    fake.fail_ops["scene.create"] = 2
    assert fake.execute(Operation(op_id="1", op="scene.create")).status == "succeeded"
    assert fake.execute(Operation(op_id="2", op="scene.create")).status == "failed"
    r = fake.execute(Operation(op_id="3", op="track.delete", args={"index": 0, "expected_name": "Drums"}))
    assert r.status == "failed" and len(fake.tracks) == 4


def test_optional_features_gate_operations():
    caps = ["fire_clip_slot", "set_clip_envelope", "clear_clip_envelope", "arrangement_place_clip",
            "arrangement_delete_clip", "api_probe", "lom_get"]
    send = RecordingSend({"get_script_info": {"name": "AbletonCreativeAssistant", "script_version": "1.12.0",
                                              "live_version": "11.3.22", "capabilities": caps},
                          "api_probe": {"features": {"clip_fire": True, "clip_envelopes": False, "envelope_insert_step": None,
                                                     "arrangement_duplicate": True, "arrangement_clips": True,
                                                     "arrangement_delete": None}}})
    ops = RemoteScriptAdapter(send).supported_operations()
    assert "clip.fire" in ops and "arrangement.place_clip" in ops and "arrangement.delete_clip" in ops   # None = unknown
    assert "envelope.set" not in ops and "envelope.clear" not in ops                                      # False = missing


def test_scripts_without_api_probe_keep_their_operations():
    send = RecordingSend({"get_script_info": {"name": "AbletonCreativeAssistant", "script_version": "1.11.0",
                                              "capabilities": ["create_scene", "lom_get"]}})
    ops = RemoteScriptAdapter(send).supported_operations()
    assert "scene.create" in ops and "envelope.set" not in ops
