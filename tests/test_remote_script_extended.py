"""Extended Remote Script commands (scenes, mixer, browser search, batch
params) against a fake Live object model. No Ableton required."""

import pytest

from test_remote_script_bridge import BUNDLED_SCRIPT, REPO_SCRIPT, _load_script_module

TOKEN = "test-token-0123456789"


class Param:
    def __init__(self, name, value=0.0, lo=0.0, hi=1.0):
        self.name, self.value, self.min, self.max = name, value, lo, hi


class Mixer:
    def __init__(self, sends=0):
        self.volume = Param("Volume", 0.85)
        self.panning = Param("Pan", 0.0, -1.0, 1.0)
        self.sends = [Param("Send %d" % i) for i in range(sends)]


class Device:
    def __init__(self, name, params, live_type=2):
        self.type = live_type
        self.name = name
        self.class_name = name
        self.class_display_name = name
        self.can_have_drum_pads = False
        self.can_have_chains = False
        self.parameters = [Param("Device On", 1.0)] + params


class Clip:
    def __init__(self, length):
        self.length, self.name, self.notes = length, "", ()
        self.looping, self.loop_start, self.loop_end, self.launch_mode = True, 0.0, length, 0

    def set_notes(self, notes):
        self.notes = notes


class Slot:
    def __init__(self):
        self.clip = None

    @property
    def has_clip(self):
        return self.clip is not None

    def create_clip(self, length):
        self.clip = Clip(length)

    def delete_clip(self):
        self.clip = None


class Track:
    def __init__(self, name, scenes, sends=0):
        self.name, self.mute, self.solo, self.arm, self.can_be_armed = name, False, False, False, True
        self.clip_slots = [Slot() for _ in range(scenes)]
        self.devices = []
        self.mixer_device = Mixer(sends)

    def delete_device(self, index):
        self.devices.pop(index)
        self.color_index = 0


class Scene:
    def __init__(self, name=""):
        self.name, self.tempo, self.tempo_enabled, self.color_index, self.fired = name, 120.0, False, 0, False
        self.is_triggered = False

    def fire(self):
        self.fired = True


class View:
    selected_track = None
    selected_scene = None
    highlighted_clip_slot = None
    detail_clip = None


class Song:
    def __init__(self, tracks=2, scenes=3):
        self.scenes = [Scene() for _ in range(scenes)]
        self.tracks = [Track("T%d" % i, scenes) for i in range(tracks)]
        self.return_tracks = []
        self.master_track = Track("Master", 0)
        self.tempo, self.signature_numerator, self.signature_denominator = 120.0, 4, 4
        self.root_note, self.scale_name = 0, "Major"
        self.view = View()
        self.stopped = False

    def create_scene(self, index):
        scene = Scene()
        if index == -1:
            self.scenes.append(scene)
            index = len(self.scenes) - 1
        else:
            self.scenes.insert(index, scene)
        for t in self.tracks:
            t.clip_slots.insert(index, Slot())

    def delete_scene(self, index):
        self.scenes.pop(index)
        for t in self.tracks:
            t.clip_slots.pop(index)

    def duplicate_scene(self, index):
        self.create_scene(index + 1)
        self.scenes[index + 1].name = self.scenes[index].name

    def stop_all_clips(self):
        self.stopped = True

    def create_return_track(self):
        self.return_tracks.append(Track("Return", 0))
        for t in self.tracks:
            t.mixer_device.sends.append(Param("Send"))


class Item:
    def __init__(self, name, children=(), loadable=True, folder=None, device=None):
        self.name, self.children = name, list(children)
        self.is_loadable = loadable and not children if device is None else loadable
        self.is_folder = bool(children) if folder is None else folder
        self.is_device = self.is_loadable if device is None else device
        self.uri = "uri:" + name


class Browser:
    def __init__(self):
        self.instruments = Item("Instruments", [Item("Drift"), Item("Drift Pad Presets", [Item("Drift Warm Pad.adv")])])
        self.drums = Item("Drums", [Item("Kits", [Item("Kit-Core 808.adg"), Item("808 Core Kit.adg")])])
        # Live 12: effect groups and device items with presets are not "folders".
        self.audio_effects = Item("Audio Effects", [
            Item("Reverb & Resonance", [Item("Reverb"), Item("Hybrid Reverb")], folder=False, loadable=False, device=False),
            Item("Delay & Loop", [Item("Echo", [Item("Dub Echo.adv", device=False)], folder=False, device=True)],
                 folder=False, loadable=False, device=False),
        ])
        self.loaded = []

    def load_item(self, item):
        self.loaded.append(item)


@pytest.fixture
def live():
    module = _load_script_module()
    surface = module.AbletonCreativeAssistant.__new__(module.AbletonCreativeAssistant)
    surface._bridge_token = TOKEN
    surface._song = Song()
    browser = Browser()
    surface.application = lambda: type("App", (), {"browser": browser})()
    surface.schedule_message = lambda delay, fn: fn()
    surface.log_message = lambda *a, **k: None
    surface._find_browser_item_by_uri = lambda root, uri: next(
        (i for i in _walk(browser) if i.uri == uri), None)
    surface.browser = browser
    surface.module = module
    return surface


def _walk(browser):
    stack = [browser.instruments, browser.drums, browser.audio_effects]
    while stack:
        item = stack.pop()
        yield item
        stack.extend(item.children)


def run(surface, command, **params):
    response = surface._process_command({"token": TOKEN, "type": command, "params": params})
    assert response["status"] == "success", response
    return response["result"]


def test_bundled_script_matches_repo_script():
    assert REPO_SCRIPT.read_bytes() == BUNDLED_SCRIPT.read_bytes()


def test_capabilities_and_version_advertise_extended_commands(live):
    info = run(live, "get_script_info")
    for cmd in ("create_scene", "fire_scene", "search_browser", "set_device_parameters"):
        assert cmd in info["capabilities"]
    from aca.integrations.ableton_remote_script.install import EXPECTED_REMOTE_SCRIPT_VERSION
    assert info["script_version"] == EXPECTED_REMOTE_SCRIPT_VERSION


def test_scene_lifecycle(live):
    song = live._song
    live._song.tracks[0].clip_slots[1].create_clip(4)
    scenes = run(live, "get_scenes")["scenes"]
    assert [s["has_clips"] for s in scenes] == [False, True, False]

    created = run(live, "create_scene", index=-1, name="Chorus", tempo=128)
    assert created["index"] == 3 and created["name"] == "Chorus" and created["tempo"] == 128
    assert song.scenes[3].tempo_enabled

    run(live, "set_scene_properties", index=3, tempo=None, color_index=12)
    assert not song.scenes[3].tempo_enabled and song.scenes[3].color_index == 12

    run(live, "fire_scene", index=3)
    assert song.scenes[3].fired
    run(live, "stop_audition", stop_transport=False)
    assert song.stopped

    assert run(live, "delete_scene", index=0)["scene_count"] == 3


def test_scene_errors_are_reported(live):
    response = live._process_command({"token": TOKEN, "type": "fire_scene", "params": {"index": 99}})
    assert response["status"] == "error" and "out of range" in response["message"]
    live._song.scenes = live._song.scenes[:1]
    response = live._process_command({"token": TOKEN, "type": "delete_scene", "params": {"index": 0}})
    assert response["status"] == "error"


def test_create_clip_with_notes_grows_scenes_and_replaces_on_request(live):
    notes = [{"pitch": 36, "start_time": 0, "duration": 0.25, "velocity": 100.4}]
    out = run(live, "create_clip_with_notes", track_index=1, clip_index=5, length=8, notes=notes, name="Verse Drums")
    assert out == {"clip_index": 5, "length": 8.0, "note_count": 1}
    assert len(live._song.scenes) == 6
    clip = live._song.tracks[1].clip_slots[5].clip
    assert clip.name == "Verse Drums" and clip.notes == ((36, 0.0, 0.25, 100, False),)

    response = live._process_command({"token": TOKEN, "type": "create_clip_with_notes", "params": {"track_index": 1, "clip_index": 5}})
    assert response["status"] == "error"
    run(live, "create_clip_with_notes", track_index=1, clip_index=5, length=4, replace=True)
    assert live._song.tracks[1].clip_slots[5].clip.length == 4


def test_track_properties_mixer_and_returns(live):
    ret = run(live, "create_return_track", name="Reverb")
    assert ret == {"index": 0, "name": "Reverb"}
    out = run(live, "set_track_properties", track_index=0, name="Drums", volume=2.0, panning=-0.5,
              sends={"0": 0.3}, mute=True)
    track = live._song.tracks[0]
    assert track.name == "Drums" and track.mute
    assert out["volume"] == 1.0 and out["panning"] == -0.5 and out["sends"] == [0.3]
    run(live, "set_track_properties", track_kind="return", track_index=0, volume=0.6)
    assert live._song.return_tracks[0].mixer_device.volume.value == 0.6
    run(live, "set_track_properties", track_kind="master", volume=0.8)
    assert live._song.master_track.mixer_device.volume.value == 0.8


def test_search_browser_ranks_exact_first_and_ignores_extensions(live):
    found = run(live, "search_browser", query="808 core kit")["matches"]
    assert found[0]["name"] == "808 Core Kit.adg" and found[0]["score"] == 3
    drift = run(live, "search_browser", query="Drift", categories=["instruments"])["matches"]
    assert [m["name"] for m in drift] == ["Drift", "Drift Warm Pad.adv"]
    assert run(live, "search_browser", query="Theremin")["matches"] == []


def test_load_item_on_return_and_set_parameters_by_name(live):
    run(live, "create_return_track", name="Verb")
    track = live._song.return_tracks[0]
    original_load = live.browser.load_item

    def load_item(item):
        original_load(item)
        track.devices.append(Device("Reverb", [Param("Dry/Wet", 0.5), Param("Decay Time", 1000, 200, 60000)]))
    live.browser.load_item = load_item

    loaded = run(live, "load_item_on_track", track_kind="return", track_index=0, uri="uri:Reverb")
    assert loaded["devices_before"] == 0 and loaded["devices"] == ["Reverb"]
    assert live._song.view.selected_track is track

    out = run(live, "set_device_parameters", track_kind="return", track_index=0, device_index=0,
              values={"dry/wet": "100%", "Decay Time": 99999, "Nope": 1})
    params = {p.name: p.value for p in track.devices[0].parameters}
    assert params["Dry/Wet"] == 1.0 and params["Decay Time"] == 60000
    assert out["missing"] == ["Nope"] and "Decay Time" in out["available"]


def test_song_properties(live):
    out = run(live, "set_song_properties", tempo=76, signature_numerator=6, signature_denominator=8,
              root_note=9, scale_name="Minor")
    assert out["tempo"] == 76 and out["signature_numerator"] == 6
    assert live._song.root_note == 9 and live._song.scale_name == "Minor"


def test_search_descends_into_live12_groups_and_device_presets(live):
    assert run(live, "search_browser", query="Reverb")["matches"][0]["path"] == "audio_effects/Reverb & Resonance/Reverb"
    names = [m["name"] for m in run(live, "search_browser", query="echo")["matches"]]
    assert names == ["Echo", "Dub Echo.adv"]


def test_load_reports_instrument_inserted_at_front(live):
    track = live._song.tracks[0]
    track.devices = [Device("EQ Eight", []), Device("Compressor", [])]
    original_load = live.browser.load_item

    def load_item(item):
        original_load(item)
        track.devices.insert(0, Device("Skanker Bass", [Param("Env Amount")], live_type=1))
    live.browser.load_item = load_item
    loaded = run(live, "load_item_on_track", track_index=0, uri="uri:Drift")
    assert loaded["devices_before"] == 2 and loaded["new_device_index"] == 0


def test_parameter_names_match_ignoring_punctuation(live):
    track = live._song.tracks[0]
    track.devices = [Device("Echo", [Param("Dry Wet", 0.5), Param("Feedback", 0.2)])]
    out = run(live, "set_device_parameters", track_index=0, device_index=0, values={"Dry/Wet": "100%", "feed-back": 0.6})
    assert out["missing"] == []
    assert {p.name: p.value for p in track.devices[0].parameters}["Dry Wet"] == 1.0


def test_delete_device_and_device_types(live):
    track = live._song.tracks[0]
    track.devices = [Device("Drift", [], live_type=1), Device("Echo", [])]
    types = [d["type"] for d in run(live, "get_track_devices", track_index=0)["devices"]]
    assert types == ["instrument", "audio_effect"]
    assert run(live, "delete_device", track_index=0, device_index=1)["devices"] == ["Drift"]


# ── locators: Live moves the playhead one tick after it is set ────────────

class Cue:
    """Live's CuePoint: name is read-only from the API."""
    _count = 0

    def __init__(self, time, name=None):
        Cue._count += 1
        self.time, self._name = time, name or str(Cue._count)

    @property
    def name(self):
        return self._name


class LaggySong(Song):
    """current_song_time writes apply on the next tick, like Live."""

    def __init__(self, playing=False):
        Song.__init__(self)
        self.cue_points = []
        self._playhead, self._pending = 37.5, None
        self.is_playing = playing
        self.song_length = 10000.0

    @property
    def current_song_time(self):
        return self._playhead

    @current_song_time.setter
    def current_song_time(self, value):
        self._pending = float(value)

    def stop_playing(self):
        self.is_playing = False

    def tick(self):
        if self._pending is not None:
            self._playhead, self._pending = self._pending, None
        if self.is_playing:
            self._playhead += 0.5

    def set_or_delete_cue(self):
        for c in self.cue_points:
            if abs(c.time - self._playhead) < 1e-3:
                self.cue_points.remove(c)
                return
        self.cue_points.append(Cue(self._playhead))


@pytest.fixture
def laggy(live):
    live._song = LaggySong()
    pending = []
    live.schedule_message = lambda delay, fn: pending.append(fn)

    def run_deferred(command, **params):
        result = {}
        live._run_extended_command  # ensure attribute exists
        import threading
        out = {}

        def worker():
            out["r"] = live._process_command({"token": TOKEN, "type": command, "params": params})
        t = threading.Thread(target=worker)
        t.start()
        for _ in range(500):
            if not t.is_alive():
                break
            while pending:
                live._song.tick()
                pending.pop(0)()
            t.join(0.002)
        t.join(1)
        return out["r"]
    live.run_deferred = run_deferred
    return live


def test_single_tick_locator_lands_on_the_old_playhead(laggy):
    """The upstream create_locator bug, reproduced: the cue ends up at 37.5."""
    song = laggy._song
    song.current_song_time = 16.0
    song.set_or_delete_cue()
    assert [c.time for c in song.cue_points] == [37.5]


def test_create_locators_waits_for_the_playhead_and_restores_it(laggy):
    r = laggy.run_deferred("create_locators", locators=[{"name": "Intro", "time": 0}, {"name": "Verse", "time": 16}])
    assert r["status"] == "success", r
    created = r["result"]["created"]
    assert [(c["time"], c["wanted_name"], c["named"]) for c in created] == [(0.0, "Intro", False), (16.0, "Verse", False)]
    assert sorted(c.time for c in laggy._song.cue_points) == [0.0, 16.0]
    laggy._song.tick()  # the restore, like every move, lands on the next tick
    assert laggy._song.current_song_time == 37.5


def test_existing_locator_is_renamed_not_toggled_off(laggy):
    laggy._song.cue_points.append(Cue(16.0, "Chorus"))
    r = laggy.run_deferred("create_locators", locators=[{"name": "Chorus", "time": 16}])
    assert [(c.time, c.name) for c in laggy._song.cue_points] == [(16.0, "Chorus")]
    assert r["result"]["created"][0]["named"] is True


def test_locators_stop_playback_first(laggy):
    laggy._song.is_playing = True
    r = laggy.run_deferred("create_locators", locators=[{"name": "Drop", "time": 64}])
    assert r["result"]["stopped_playback"] is True
    assert [c.time for c in laggy._song.cue_points] == [64.0]


def test_delete_locators_by_name_time_and_all(laggy):
    song = laggy._song
    for t, n in ((0.0, "Intro"), (16.0, "Verse"), (48.0, "Chorus")):
        song.cue_points.append(Cue(t, n))
    r = laggy.run_deferred("delete_locators", names=["Verse"], times=[48])
    assert r["result"]["deleted"] == [{"time": 16.0}, {"time": 48.0}]
    assert [c.name for c in song.cue_points] == ["Intro"]
    laggy.run_deferred("delete_locators", all=True)
    assert song.cue_points == []


# ── bridge token (D17) ────────────────────────────────────────────────────

@pytest.mark.parametrize("token", [None, "", "wrong-token", 12345])
def test_commands_without_the_right_token_are_refused(live, token):
    command = {"type": "create_scene", "params": {"index": -1}}
    if token is not None:
        command["token"] = token
    scenes_before = len(live._song.scenes)
    response = live._process_command(command)
    assert response["status"] == "error" and response["code"] == "bridge.auth_failed"
    assert len(live._song.scenes) == scenes_before


def test_script_without_token_file_refuses_everything(live):
    live._bridge_token = None
    response = live._process_command({"token": "", "type": "get_script_info", "params": {}})
    assert response["code"] == "bridge.auth_failed"


def test_script_reads_token_file_next_to_itself(tmp_path, monkeypatch):
    module = _load_script_module()
    (tmp_path / "bridge_token").write_text("abc123\n")
    monkeypatch.setattr(module, "__file__", str(tmp_path / "__init__.py"))
    assert module._read_bridge_token() == "abc123"


# ── rollback deletes and read-only LOM layer (1b) ─────────────────────────

def _with_deletes(song):
    def delete_track(index):
        song.tracks.pop(index)
    def delete_return_track(index):
        song.return_tracks.pop(index)
    song.delete_track = delete_track
    song.delete_return_track = delete_return_track
    return song


def test_delete_track_only_deletes_the_expected_track(live):
    _with_deletes(live._song)
    live._song.tracks[1].name = "Bass"
    response = live._process_command({"token": TOKEN, "type": "delete_track",
                                      "params": {"index": 1, "expected_name": "Drums"}})
    assert response["status"] == "error" and "not deleted" in response["message"]
    assert len(live._song.tracks) == 2
    assert run(live, "delete_track", index=1, expected_name="Bass")["track_count"] == 1


def test_delete_return_track_checks_name(live):
    _with_deletes(live._song)
    run(live, "create_return_track", name="Reverb")
    response = live._process_command({"token": TOKEN, "type": "delete_return_track",
                                      "params": {"index": 0, "expected_name": "Delay"}})
    assert response["status"] == "error"
    assert run(live, "delete_return_track", index=0, expected_name="Reverb")["return_count"] == 0


def test_lom_get_reads_allowlisted_paths_and_counts(live):
    track = live._song.tracks[0]
    track.name = "Keys"
    track.devices = [Device("Drift", [Param("Volume", 0.7)], live_type=1)]
    track.clip_slots[0].create_clip(8)
    track.clip_slots[0].clip.muted = True
    out = run(live, "lom_get", queries=[
        {"path": ["tracks", 0], "props": ["name"], "counts": ["devices", "clip_slots"]},
        {"path": ["tracks", 0, "devices", 0], "props": ["name", "type"]},
        {"path": ["tracks", 0, "clip_slots", 0, "clip"], "props": ["length", "muted"]},
        {"path": ["tracks", 0, "devices", 0, "parameters", 1], "props": ["name", "value"]},
    ])["results"]
    assert out[0]["values"] == {"name": "Keys", "count:devices": 1, "count:clip_slots": 3}
    assert out[1]["values"] == {"name": "Drift", "type": 1}
    assert out[2]["values"] == {"length": 8, "muted": True}
    assert out[3]["values"] == {"name": "Volume", "value": 0.7}


@pytest.mark.parametrize("query,error", [
    ({"path": ["tracks", 0], "props": ["delete_device"]}, "not allowed"),
    ({"path": ["tracks", 0, "view"], "props": ["name"]}, "not allowed"),
    ({"path": ["tracks", 9], "props": ["name"]}, "out of range"),
    ({"path": ["tracks"], "props": ["name"]}, "Missing index"),
])
def test_lom_get_rejects_anything_off_the_allowlist(live, query, error):
    [result] = run(live, "lom_get", queries=[query])["results"]
    assert result["ok"] is False and error in result["error"]


def test_script_info_reports_live_and_python_versions(live):
    class App:
        def get_major_version(self): return 11
        def get_minor_version(self): return 3
        def get_bugfix_version(self): return 22
    live.application = lambda: App()
    info = run(live, "get_script_info")
    assert info["live_version"] == "11.3.22" and info["python_version"].count(".") == 2


def test_locators_beyond_song_length_are_skipped_not_fatal(laggy):
    laggy._song.song_length = 100.0
    r = laggy.run_deferred("create_locators", locators=[{"name": "A", "time": 0}, {"name": "Far", "time": 400},
                                                         {"name": "B", "time": 64}])
    assert r["status"] == "success"
    assert [c["time"] for c in r["result"]["created"]] == [0.0, 64.0]
    assert r["result"]["errors"][0]["time"] == 400.0 and "end of the Arrangement" in r["result"]["errors"][0]["error"]


# ── integration layer (1.11) ──────────────────────────────────────────────

def test_overview_reports_kinds_groups_devices_selection_and_set_name(live):
    song = live._song
    song.file_path = "/Users/someone/Music/Projects/My Song.als"
    song.signature_numerator, song.signature_denominator = 6, 8
    group, inner = song.tracks
    group.is_foldable, group.name = True, "Drums Group"
    inner.is_grouped, inner.group_track, inner.name = True, group, "Kick"
    inner.has_midi_input = True
    inner.devices = [Device("Drift", [], live_type=1)]
    plugin = Device("Serum", [], live_type=1)
    plugin.class_name = "PluginDevice"
    inner.devices.append(plugin)
    inner.clip_slots[1].create_clip(4)
    song.view.selected_track = inner
    song.view.selected_scene = song.scenes[1]
    song.view.highlighted_clip_slot = inner.clip_slots[1]
    song.view.detail_clip = inner.clip_slots[1].clip
    song.cue_points = []
    out = run(live, "get_overview")
    assert out["set_name"] == "My Song.als" and "Users" not in str(out)   # file name only
    assert out["time_signature"] == [6, 8]
    kick = out["tracks"][1]
    assert out["tracks"][0]["kind"] == "group" and kick["is_grouped"] and kick["group"] == "Drums Group"
    assert [d["origin"] for d in kick["devices"]] == ["native", "plugin"]
    assert out["selection"]["track"] == {"kind": "track", "index": 1, "name": "Kick"}
    assert out["selection"]["clip_slot"]["slot_index"] == 1 and out["selection"]["scene"] == 1


def test_duplicate_track_checks_the_expected_name(live):
    song = live._song
    def duplicate_track(i):
        song.tracks.insert(i + 1, Track(song.tracks[i].name + " copy", 3))
    song.duplicate_track = duplicate_track
    response = live._process_command({"token": TOKEN, "type": "duplicate_track",
                                      "params": {"index": 0, "expected_name": "Other"}})
    assert response["status"] == "error"
    out = run(live, "duplicate_track", index=0, expected_name="T0")
    assert out == {"index": 1, "name": "T0 copy", "source_index": 0}


def test_replace_notes_uses_legacy_api_without_live_module_and_reports_ignored_expression(live):
    track = live._song.tracks[0]
    track.clip_slots[0].create_clip(4)
    clip = track.clip_slots[0].clip
    clip.is_midi_clip = True
    clip.notes = ((60, 0.0, 1.0, 100, False),)
    clip.remove_notes = lambda *a: setattr(clip, "notes", ())
    out = run(live, "replace_clip_notes", track_index=0, clip_index=0,
              notes=[{"pitch": 62, "start_time": 1, "duration": 0.5, "velocity": 90.4, "probability": 0.5}])
    assert out["api"] == "legacy" and out["expression_ignored"] and not out["expression_applied"]
    assert clip.notes == ((62, 1.0, 0.5, 90, False),)


def test_native_insert_is_unavailable_before_live_12_3(live):
    response = live._process_command({"token": TOKEN, "type": "insert_native_device",
                                      "params": {"track_index": 0, "name": "Reverb"}})
    assert response["status"] == "error" and "12.3" in response["message"]


# ── 1.12: api_probe, audition, clip envelopes, Arrangement placement ─────

class Envelope:
    def __init__(self):
        self.steps = []

    def insert_step(self, time, duration, value):
        self.steps.append((time, duration, value))

    def value_at_time(self, time):
        before = [s for s in self.steps if s[0] <= time + 1e-9]
        return before[-1][2] if before else 0.0


class EnvClip(Clip):
    def __init__(self, length, name="c"):
        Clip.__init__(self, length)
        self.name = name
        self.envs = {}
        self.is_playing = False
        self.is_triggered = False

    def automation_envelope(self, param):
        return self.envs.get(id(param))

    def create_automation_envelope(self, param):
        self.envs[id(param)] = Envelope()
        return self.envs[id(param)]

    def clear_envelope(self, param):
        self.envs.pop(id(param), None)


class ArrClip:
    def __init__(self, name, start, length):
        self.name, self.start_time, self.end_time = name, start, start + length


def _arr_track(track):
    track.arrangement_clips = []

    def duplicate_clip_to_arrangement(clip, time):
        track.arrangement_clips.append(ArrClip(clip.name, time, clip.length))
        track.arrangement_clips.sort(key=lambda c: c.start_time)

    def delete_clip(clip):
        track.arrangement_clips.remove(clip)
    track.duplicate_clip_to_arrangement = duplicate_clip_to_arrangement
    track.delete_clip = delete_clip


@pytest.fixture
def live112(live):
    song = live._song
    t = song.tracks[0]
    _arr_track(t)
    t.devices.append(Device("Auto Filter", [Param("Frequency", 0.5)]))
    t.clip_slots[0].clip = EnvClip(8.0, "Beat")
    t.clip_slots[0].fire = lambda: setattr(t.clip_slots[0].clip, "is_triggered", True)
    song.stop_playing = lambda: setattr(song, "transport_stopped", True)
    return live


def test_api_probe_reports_features_without_the_live_module(live112):
    f = run(live112, "api_probe")["features"]
    assert f["clip_envelopes"] is True and f["arrangement_duplicate"] is True and f["arrangement_delete"] is True
    assert f["stop_all_clips"] is True and f["clip_fire"] is True


def test_api_probe_on_a_live_without_these_apis(live):
    f = run(live, "api_probe")["features"]                     # plain fakes: no envelopes, no arrangement methods
    assert f["clip_envelopes"] is False or f["clip_envelopes"] is None
    assert f["arrangement_duplicate"] is False


def test_fire_and_stop(live112):
    out = run(live112, "fire_clip_slot", track_index=0, clip_index=0)
    assert out["fired"] and out["is_triggered"]
    assert run(live112, "stop_audition")["stopped"] and live112._song.stopped and live112._song.transport_stopped


def test_set_clip_envelope_ramps_and_protects_existing(live112):
    target = {"kind": "device", "device_index": 0, "parameter": "frequency"}
    out = run(live112, "set_clip_envelope", track_index=0, clip_index=0, target=target, points=[[0, "0%"], [4, "100%"]],
              resolution=1.0)
    assert out["steps"] == 5 and out["replaced"] is False
    env = list(live112._song.tracks[0].clip_slots[0].clip.envs.values())[0]
    assert [round(s[2], 2) for s in env.steps] == [0.0, 0.25, 0.5, 0.75, 1.0]
    again = live112._process_command({"token": TOKEN, "type": "set_clip_envelope", "params": dict(
        track_index=0, clip_index=0, target=target, points=[[0, 0.2], [2, 0.4]])})
    assert again["status"] == "error" and "already has automation" in again["message"]
    assert run(live112, "set_clip_envelope", track_index=0, clip_index=0, target=target, points=[[0, 0.2], [2, 0.4]],
               replace=True)["replaced"] is True
    read = run(live112, "get_clip_envelope", track_index=0, clip_index=0, target=target, times=[0, 1])
    assert read["exists"] and read["values"][0] == pytest.approx(0.2)
    assert run(live112, "clear_clip_envelope", track_index=0, clip_index=0, target=target)["cleared"] is True


def test_envelope_targets_and_bounds(live112):
    vol = {"kind": "mixer", "param": "volume"}
    assert run(live112, "set_clip_envelope", track_index=0, clip_index=0, target=vol, points=[[0, 0.0], [8, 0.85]])["steps"] > 2
    outside = live112._process_command({"token": TOKEN, "type": "set_clip_envelope", "params": dict(
        track_index=0, clip_index=0, target={"kind": "mixer", "param": "panning"}, points=[[0, 0], [99, 1]])})
    assert outside["status"] == "error" and "inside the clip" in outside["message"]
    plain = live112._process_command({"token": TOKEN, "type": "set_clip_envelope", "params": dict(
        track_index=1, clip_index=0, target=vol, points=[[0, 0], [1, 1]])})
    assert plain["status"] == "error"                          # no clip there


def test_arrangement_place_refuses_overlap_and_delete_checks_name(live112):
    out = run(live112, "arrangement_place_clip", track_index=0, clip_index=0, time=16.0)
    assert out["start_time"] == 16.0 and out["end_time"] == 24.0 and out["index"] == 0
    overlap = live112._process_command({"token": TOKEN, "type": "arrangement_place_clip",
                                        "params": dict(track_index=0, clip_index=0, time=20.0)})
    assert overlap["status"] == "error" and "nothing was placed" in overlap["message"]
    wrong = live112._process_command({"token": TOKEN, "type": "arrangement_delete_clip",
                                      "params": dict(track_index=0, start_time=16.0, expected_name="Other")})
    assert wrong["status"] == "error"
    assert run(live112, "arrangement_delete_clip", track_index=0, start_time=16.0, expected_name="Beat")["deleted"]
    assert live112._song.tracks[0].arrangement_clips == []


def test_lom_get_reads_arrangement_clips(live112):
    run(live112, "arrangement_place_clip", track_index=0, clip_index=0, time=0.0)
    res = run(live112, "lom_get", queries=[{"path": ["tracks", 0, "arrangement_clips", 0], "props": ["start_time", "end_time"]},
                                           {"path": ["tracks", 0], "counts": ["arrangement_clips"]}])["results"]
    assert res[0]["values"] == {"start_time": 0.0, "end_time": 8.0} and res[1]["values"]["count:arrangement_clips"] == 1


def test_uri_lookup_walks_the_real_browser(live):
    """The real URI walk (not the fixture's shortcut): it found nothing on 1.13.0 after a trim lost a constant."""
    module = live.module
    surface = module.AbletonCreativeAssistant.__new__(module.AbletonCreativeAssistant)
    surface.log_message = lambda *a, **k: None
    browser = live.browser
    browser.sounds = Item("Sounds")
    browser.midi_effects = Item("MIDI Effects")
    item = surface._find_browser_item_by_uri(browser, "uri:Drift")
    assert item is not None and item.name == "Drift"
    nested = surface._find_browser_item_by_uri(browser, "uri:Dub Echo.adv")
    assert nested is not None and nested.name == "Dub Echo.adv"
    assert surface._find_browser_item_by_uri(browser, "uri:Nothing") is None


class Pad:
    def __init__(self, note, name, loaded=True):
        self.note, self.name = note, name
        self.chains = [object()] if loaded else []


def test_get_drum_pads_lists_loaded_pads_of_the_first_drum_rack(live):
    track = live._song.tracks[0]
    rack = Device("Percussion Core Kit", [], live_type=1)
    rack.can_have_drum_pads = True
    rack.drum_pads = [Pad(36, "Conga Low"), Pad(37, "Clave"), Pad(38, "", loaded=False)]
    track.devices = [Device("EQ Eight", []), rack]
    out = run(live, "get_drum_pads", track_index=0)
    assert out["device_index"] == 1 and out["device_name"] == "Percussion Core Kit"
    assert out["pads"] == [{"note": 36, "name": "Conga Low"}, {"note": 37, "name": "Clave"}]
    track.devices = [Device("EQ Eight", [])]
    assert run(live, "get_drum_pads", track_index=0)["pads"] == []
