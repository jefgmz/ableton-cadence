"""Universal template builder: schema, device resolution, levels and options, preview, execution,
partial builds, existing-project protection, storage and cross-version compatibility."""

import json
from pathlib import Path

import pytest

from aca.contracts.templates import DeviceSpec, TemplateDoc, TemplateOptions
from aca.devices.resolver import Environment, native_alternatives, resolve
from aca.integrations.fake import FakeAdapter
from aca.operations import execute, plan_operations
from aca.devices import DeviceRegistry
from aca.templates import builder
from aca.templates import library as tl

EMPTY = {"track_count": 0, "return_count": 0, "return_names": [], "track_names": [], "scenes": []}
GENRES = {"cumbia", "salsa", "electronic_production", "house", "techno", "hiphop_rnb", "pop", "rock", "reggae_fusion", "ambient_cinematic"}
WORKFLOWS = {"songwriting", "vocal_production", "beatmaking", "live_performance", "sound_design", "mixing_preparation",
             "recording", "remix_production"}


@pytest.fixture
def lib(tmp_path):
    return tl.TemplateLibrary(user_dir=tmp_path / "templates")


def _doc(**changes):
    base = {"format": "aca.template", "schema_version": 2, "id": "t", "name": "T", "description": "d", "category": "genre",
            "tempo": {"bpm": 120}, "key": {"root": "C", "scale": "major"}, "progression": ["I", "IV"],
            "groups": [{"name": "Drums"}], "returns": [{"name": "Reverb", "effects": [{"kind": "audio_effect", "function": "reverb"}]}],
            "tracks": [{"name": "Beat", "role": "drums", "group": "Drums",
                        "instrument": {"kind": "drum_kit", "function": "drum_kit"},
                        "clip": {"pattern": "drums/pop_backbeat"}, "mixer": {"sends": {"Reverb": 0.2}}},
                       {"name": "Bass", "role": "bass", "instrument": {"kind": "instrument", "function": "synth_bass"},
                        "clip": {"pattern": "bass/root_eighths"}, "tier": "standard"}],
            "sections": [{"name": "A", "bars": 4}, {"name": "B", "bars": 4, "tier": "advanced"}]}
    base.update(changes)
    return base


# ── schema ───────────────────────────────────────────────────────────────

def test_initial_library_has_the_genre_and_workflow_templates(lib):
    assert lib.errors == []
    ids = {e.doc.id: e.doc for e in lib.entries.values() if e.source == "builtin" and "v1" not in e.doc.tags}
    assert GENRES <= set(ids) and WORKFLOWS <= set(ids)
    for i in GENRES:
        assert ids[i].category == "genre"
    for i in WORKFLOWS:
        assert ids[i].category == "workflow"
    for d in ids.values():                 # every element the brief lists is present
        assert d.name and d.description and d.tempo and d.time_signature and d.tracks and d.sections
        assert d.production_notes and d.dependencies.min_live_version
        assert all(t.role for t in d.tracks)


def test_v1_files_in_the_user_folder_still_load(lib, tmp_path):
    import shutil
    src = Path(__file__).resolve().parent / "fixtures" / "templates_v1" / "reggae_one_drop.json"
    lib.user_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy(src, lib.user_dir / "old.json")
    fresh = tl.TemplateLibrary(user_dir=lib.user_dir)
    assert fresh.get("reggae_one_drop").tags == ["v1"] and fresh.entry("reggae_one_drop").source == "user"
    assert any(t.clips for t in fresh.get("reggae_one_drop").tracks)


@pytest.mark.parametrize("change, expected", [
    ({"tracks": [{"name": "X", "role": "drums", "group": "Nope"}]}, "unknown group"),
    ({"tracks": [{"name": "X", "role": "drums", "mixer": {"sends": {"Space": 0.1}}}]}, "unknown return"),
    ({"tracks": [{"name": "X", "role": "drums", "clip": {"pattern": "drums/does_not_exist"}}]}, "unknown pattern"),
    ({"tracks": [{"name": "X", "role": "bass", "clip": {"pattern": "drums/one_drop"}}]}, "cannot play"),
    ({"time_signature": [3, 4]}, "not written for 3/4"),
    ({"tracks": [{"name": "X", "role": "drums", "clip": {"pattern": "drums/one_drop", "variation": "Z"}}]}, "no variation"),
    ({"tracks": [{"name": "X", "role": "vocal", "type": "audio", "clip": {"pattern": "melody/hook"}}]}, "audio"),
    ({"tracks": [{"name": "X", "role": "keys"}, {"name": "X", "role": "keys"}]}, "duplicate track"),
    ({"tempo": {"bpm": 200, "range": [60, 100]}}, "outside the range"),
    ({"tempo": {}}, "bpm or range"),
    ({"progression": ["I", "Q"]}, "numeral"),
    ({"sections": [{"name": "A", "bars": 4, "tracks": ["Ghost"]}]}, "unknown track"),
    ({"schema_version": 9}, "newer"),
    ({"extra_field": 1}, "Extra inputs"),
])
def test_invalid_templates_are_rejected_with_a_reason(change, expected):
    with pytest.raises(tl.LibraryError) as e:
        tl.parse(_doc(**change))
    assert expected in str(e.value)


# ── device resolution ────────────────────────────────────────────────────

def _inv(names):
    names = {n.lower() for n in names}
    return lambda name, kind: name.lower() in names


def test_resolver_offline_never_claims_a_device_is_installed():
    spec = DeviceSpec(kind="instrument", function="pad", preferred=["Some Third-Party Synth"])
    r = resolve(spec, "Pad", "pad", Environment())
    assert r.status == "unconfirmed" and "cannot be confirmed" in r.explanation
    assert "Wavetable" in r.candidates and r.candidates[0] == "Some Third-Party Synth"


def test_resolver_classes_exact_equivalent_different_missing():
    spec = DeviceSpec(kind="instrument", function="pad", preferred=["Pad A", "Pad B"], character=["wide", "evolving"])
    assert resolve(spec, "Pad", "pad", Environment(inventory=_inv(["Pad A"]))).status == "exact"
    eq = resolve(spec, "Pad", "pad", Environment(inventory=_inv(["Pad B"])))
    assert eq.status == "equivalent" and not eq.needs_review
    diff = resolve(spec, "Pad", "pad", Environment(inventory=_inv(["Drift"])))
    assert diff.status == "different" and diff.chosen == "Drift" and diff.needs_review
    assert diff.differences and "Pad A" in diff.explanation                      # explained, never silent
    gone = resolve(spec, "Pad", "pad", Environment(inventory=_inv([])))
    assert gone.status == "missing" and gone.chosen is None and gone.needs_review


def test_resolver_puts_the_producers_choice_first():
    spec = DeviceSpec(kind="instrument", function="synth_bass", preferred=["Template Bass"])
    env = Environment(inventory=_inv(["My Bass", "Template Bass"]), user_choices={"bass": ["My Bass"]})
    r = resolve(spec, "Bass", "bass", env)
    assert r.status == "user_choice" and r.chosen == "My Bass" and "Template Bass" in r.alternatives


def test_resolver_checks_capabilities_and_live_version():
    spec = DeviceSpec(kind="instrument", function="pad")
    r = resolve(spec, "Pad", "pad", Environment(capabilities={"track.create_midi"}, inventory=_inv(["Drift"])))
    assert r.status == "missing" and "cannot load devices" in r.explanation
    old = [d["name"] for d in native_alternatives(spec, "11.0")]
    new = [d["name"] for d in native_alternatives(spec, "12.1")]
    assert "Drift" not in old and "Meld" not in old            # Drift is 11.3+, Meld 12+
    assert "Drift" in new and "Meld" in new


def test_optional_missing_devices_do_not_need_review():
    spec = DeviceSpec(kind="audio_effect", function="vocoder", preferred=["X"], optional=True)
    assert not resolve(spec, "Vox", "vocal", Environment(inventory=_inv([]))).needs_review


# ── levels, complexity and options ───────────────────────────────────────

def test_levels_scale_tracks_processing_arrangement_and_variations(lib):
    doc = lib.get("electronic_production")
    beg = builder.customize(doc, TemplateOptions(level="beginner"))
    mid = builder.customize(doc, TemplateOptions(level="intermediate"))
    adv = builder.customize(doc, TemplateOptions(level="advanced"))
    assert len(beg.tracks) < len(mid.tracks) < len(adv.tracks)
    assert sum(map(len, beg.effects.values())) < sum(map(len, adv.effects.values()))
    assert len(beg.returns) < len(adv.returns)
    assert len(beg.scenes) < len(mid.scenes) < len(adv.scenes)
    assert beg.variations == 1 and beg.midi == "basic" and adv.variations == 3
    assert beg.notes and any(":" in n for n in beg.notes)        # explanatory notes for beginners
    assert adv.routes and not beg.routes                          # sidechain only at advanced


def test_complexity_and_customization_options(lib):
    doc = lib.get("pop")
    c = builder.customize(doc, TemplateOptions(level="advanced", processing="none", midi="none", groups=False))
    assert not c.returns and not any(c.effects.values()) and builder.render_clips(c) == []
    assert not any("group" in m for m in builder.manual_steps(c))
    small = builder.customize(doc, TemplateOptions(level="advanced", max_tracks=3))
    assert [t.name for t in small.tracks] == ["Drums", "Bass", "Piano"]
    assert any("limit" in x for x in small.left_out)
    custom = builder.customize(doc, TemplateOptions(
        remove_tracks=["Melody Guide"], tempo=100, key={"root": "D", "scale": "major"},
        add_tracks=[{"name": "Shaker", "role": "percussion", "clip": {"pattern": "percussion/shaker_16ths"}}],
        instrumentation={"Bass": ["My Favourite Bass"]}))
    assert "Melody Guide" not in [t.name for t in custom.tracks] and "Shaker" in [t.name for t in custom.tracks]
    assert custom.tempo == 100 and custom.key == ("D", "major")
    bass = next(r for r in builder.resolve_devices(custom, Environment()) if r.owner == "Bass")
    assert bass.candidates[0] == "My Favourite Bass"
    for bad in (TemplateOptions(remove_tracks=["Nope"]), TemplateOptions(only_groups=["Nope"]),
                TemplateOptions(only_sections=["Nope"]), TemplateOptions(progression=["I", "Zz"])):
        with pytest.raises(builder.BuildError):
            builder.customize(doc, bad)


def test_partial_builds_by_group_track_and_section(lib):
    doc = lib.get("pop")
    drums = builder.customize(doc, TemplateOptions(only_groups=["Drums"]))
    assert [t.name for t in drums.tracks] == ["Drums"] and drums.partial
    one = builder.customize(doc, TemplateOptions(only_tracks=["Synth Pad"], level="beginner"))
    assert [t.name for t in one.tracks] == ["Synth Pad"]             # explicit tracks override tiers
    chorus = builder.customize(doc, TemplateOptions(only_sections=["Chorus"]))
    assert {s.section.name for s in chorus.scenes} == {"Chorus"}


# ── preview ──────────────────────────────────────────────────────────────

def test_preview_shows_everything_before_execution(lib):
    c = builder.customize(lib.get("reggae_fusion"), TemplateOptions(level="intermediate"))
    p = builder.preview(c, Environment(), EMPTY, "new")
    d = p.data
    for key in ("structure", "track_count", "project", "devices", "missing_dependencies", "midi", "sections",
                "manual_steps", "returns", "required_capabilities"):
        assert key in d
    assert d["project"]["tempo"] == 82 and d["project"]["key"]["root"] == "A"
    assert [b["group"] for b in d["structure"]][:2] == ["Riddim", "Music"]
    assert d["midi"] and all(m["notes"] > 0 for m in d["midi"])
    assert any("group" in m and "Cmd+G" in m for m in d["manual_steps"])
    assert d["device_check"].startswith("offline")
    assert "Riddim" in builder.describe(p)


def test_preview_reports_missing_dependencies(lib):
    doc = TemplateDoc.model_validate(dict(lib.get("house").model_dump(), dependencies={"min_live_version": "12.0"}))
    c = builder.customize(doc)
    p = builder.preview(c, Environment(live_version="11.3.22", capabilities={"session.read"}, inventory=_inv([])))
    assert any("Live 12.0" in b for b in p.blocking)
    assert any("clip.create_with_notes" in b for b in p.blocking)
    assert p.data["missing_dependencies"]["devices"]


def test_routing_and_arming_become_explicit_manual_steps(lib):
    c = builder.customize(lib.get("recording"), TemplateOptions(level="advanced"))
    steps = builder.manual_steps(c)
    assert any("Ext. In 1" in s and "routing is not available" in s for s in steps)
    assert any(s.startswith("arm 'Vocal Mic'") and "feedback" in s for s in steps)


# ── execution and protection ─────────────────────────────────────────────

def _run(adapter, steps):
    plan = plan_operations("t", steps, adapter.session(), DeviceRegistry(lambda q, c: adapter.browse(q, c)), adapter.name,
                           mode="autopilot", allow_substitutions=True)
    return plan, execute(plan, adapter)


def _state(adapter):
    s = adapter.session()
    return {"track_count": len(s.track_names), "return_count": len(s.return_names), "return_names": list(s.return_names),
            "track_names": list(s.track_names), "tempo": s.tempo,
            "scenes": [{"name": x.name, "has_clips": x.has_clips} for x in s.scenes]}


def test_new_project_build_executes_and_verifies():
    fake = FakeAdapter()
    lib_ = tl.TemplateLibrary()
    c = builder.customize(lib_.get("house"), TemplateOptions(level="beginner"))
    steps = builder.build_steps(c, Environment(), _state(fake), "new")
    plan, report = _run(fake, steps)
    assert report.status == "completed", report
    assert report.unverified_count == 0                        # every operation is read back, tracks included
    assert fake.tempo == 124
    names = [t.name for t in fake.tracks]
    assert names[:4] == ["1-MIDI", "2-MIDI", "3-Audio", "4-Audio"]               # defaults left in place
    assert names[4:] == ["Drums", "Bass", "Chords"]
    drums = fake.tracks[4]
    assert drums.clips and all(c.length > 0 for c in drums.clips.values())
    assert not any(o.impact == "destructive" for o in plan.operations)


def test_add_to_existing_project_never_touches_existing_work(lib):
    fake = FakeAdapter()
    fake.tracks[0].name = "My Vocal"
    from aca.integrations.fake import FakeClip
    fake.tracks[0].clips[0] = FakeClip(name="take 1", length=8.0, notes=0)
    fake.scenes[0] = "Verse"
    fake.tempo = 98.0
    before_clip = fake.tracks[0].clips[0]
    c = builder.customize(lib.get("techno"))
    steps = builder.build_steps(c, Environment(), _state(fake), "add")
    assert builder.check_protection(steps, _state(fake), 1) == []
    plan, report = _run(fake, steps)
    assert report.status == "completed", report
    assert fake.tempo == 98.0                                   # song settings untouched in add mode
    assert fake.tracks[0].name == "My Vocal" and fake.tracks[0].clips[0] is before_clip
    assert fake.scenes[0] == "Verse"
    created = [o for o in plan.operations if o.op == "clip.create_with_notes"]
    assert created and all(o.args["clip_index"] >= 1 and o.args["track_index"] >= 4 for o in created)
    assert all(o.args.get("replace") is False for o in created)


def test_new_target_refuses_a_set_with_work_in_it(lib):
    state = dict(EMPTY, track_names=["Lead Vox"], track_count=1)
    c = builder.customize(lib.get("pop"))
    with pytest.raises(builder.BuildError, match="already has work"):
        builder.build_steps(c, Environment(), state, "new")
    assert builder.preview(c, Environment(), state, "new").blocking


def test_protection_check_flags_unsafe_steps():
    state = {"track_count": 2, "scenes": []}
    bad = [{"op": "command", "command": "create_clip_with_notes", "params": {"track_index": 0, "clip_index": 0}, "label": "x"},
           {"op": "command", "command": "set_track_properties", "params": {"track_index": 1, "name": "y"}, "label": "y"},
           {"op": "command", "command": "delete_track", "params": {}, "label": "z"},
           {"op": "scene", "params": {"index": 0}, "label": "s"}]
    assert len(builder.check_protection(bad, state, first_scene=2)) == 4


def test_partial_group_build_executes_only_that_group(lib):
    fake = FakeAdapter()
    c = builder.customize(lib.get("beatmaking"), TemplateOptions(only_groups=["Drums"], level="intermediate"))
    _, report = _run(fake, builder.build_steps(c, Environment(), _state(fake), "add"))
    assert report.status == "completed"
    assert [t.name for t in fake.tracks[4:]] == ["Kick", "Snare", "Hats", "Percussion"]
    kick_pitches = {n["pitch"] for clip in fake.tracks[4].clips.values() for n in clip.note_list}
    assert kick_pitches == {36}                                                   # split kit


def test_every_template_compiles_at_every_level(lib):
    for e in lib.entries.values():
        for level in e.doc.levels:
            c = builder.customize(e.doc, TemplateOptions(level=level))
            steps = builder.build_steps(c, Environment(), EMPTY, "new")
            assert steps and builder.check_protection(steps, EMPTY, 0) == []


def test_midi_clips_match_section_lengths_and_meter(lib):
    c = builder.customize(lib.get("pop"), TemplateOptions(level="advanced"))
    bars = {s.name: s.section.bars for s in c.scenes}
    for rc in builder.render_clips(c):
        assert rc.length == bars[rc.scene] * 4
        assert all(n["start_time"] < rc.length for n in rc.notes)
    guides = [rc for rc in builder.render_clips(c) if rc.clip.guide]
    assert guides
    steps = builder.build_steps(c, Environment(), EMPTY, "new")
    assert any("deactivate guide clip" in s.get("label", "") for s in steps)


# ── storage ──────────────────────────────────────────────────────────────

def test_save_duplicate_customize_delete(lib):
    dup = lib.duplicate("house", "My House")
    assert dup.id == "my_house" and dup.derived_from == "house@1.0.0"
    assert tl.TemplateLibrary(user_dir=lib.user_dir).entry("my_house").source == "user"
    custom = lib.customize("my_house", {"tempo": {"bpm": 126}, "tracks": {"Pad": None, "Bass": {"tier": "advanced"}}},
                           "My House 2")
    assert custom.version == "1.1.0" and "Pad" not in [t.name for t in custom.tracks]
    with pytest.raises(tl.LibraryError):
        lib.duplicate("house", "My House")                    # exists, no overwrite
    with pytest.raises(tl.LibraryError):
        lib.save(lib.get("house"))                            # built-ins are protected
    with pytest.raises(tl.LibraryError):
        lib.delete("house")
    lib.delete("my_house")
    assert "my_house" not in tl.TemplateLibrary(user_dir=lib.user_dir).entries


def test_export_import_round_trip(lib, tmp_path):
    data = tl.export(lib.get("songwriting"))
    assert data["format"] == "aca.template" and data["schema_version"] == 2
    path = tmp_path / "shared.json"
    path.write_text(json.dumps(data))
    imported = lib.import_template(path, rename="Shared Song")
    assert imported.id == "shared_song" and imported.tracks == lib.get("songwriting").tracks
    again = lib.import_template(json.dumps(data), rename="From Text")
    assert again.id == "from_text"
    with pytest.raises(tl.LibraryError):
        lib.import_template(json.dumps(dict(data, tracks=[{"name": "X", "role": "drums", "clip": {"pattern": "drums/zzz"}}])),
                            rename="Bad")


def test_community_templates_load_but_cannot_shadow(lib):
    community = lib.user_dir / "community"
    community.mkdir(parents=True)
    (community / "theirs.json").write_text(json.dumps(_doc(id="theirs", name="Theirs")))
    (community / "fake_house.json").write_text(json.dumps(_doc(id="house", name="Fake House")))
    fresh = tl.TemplateLibrary(user_dir=lib.user_dir)
    assert fresh.entry("theirs").source == "community"
    assert fresh.get("house").name == "House" and any("already taken" in e for e in fresh.errors)


def test_presets_are_saved_and_merged(lib):
    preset = tl.Preset(name="Quick Drums", template="beatmaking", options=TemplateOptions(only_groups=["Drums"], level="advanced"))
    lib.save_preset(preset)
    loaded = lib.preset("quick drums")
    merged = tl.merge_options(loaded.options, {"level": "beginner"})
    assert merged.only_groups == ["Drums"] and merged.level == "beginner"


def test_bad_user_files_are_reported_not_fatal(lib):
    lib.user_dir.mkdir(parents=True)
    (lib.user_dir / "broken.json").write_text("{not json")
    (lib.user_dir / "invalid.json").write_text(json.dumps(_doc(id="invalid", tracks=[])))
    fresh = tl.TemplateLibrary(user_dir=lib.user_dir)
    assert len(fresh.errors) == 2 and "house" in fresh.entries


def test_native_default_is_not_flagged_as_a_substitution():
    spec = DeviceSpec(kind="instrument", function="synth_bass")
    r = resolve(spec, "Bass", "bass", Environment(inventory=_inv(["Drift"])))
    assert r.status == "equivalent" and not r.needs_review and "not a specific device" in r.explanation


def test_preview_reports_reused_returns(lib):
    c = builder.customize(lib.get("techno"), TemplateOptions(level="beginner"))
    state = dict(EMPTY, return_names=["A-Reverb", "B-Delay"], return_count=2)
    rows = [r for r in builder.preview(c, Environment(), state).data["devices"] if r["owner"] in ("Reverb", "Delay")]
    assert rows and all(r["status"] == "reused" for r in rows)
    assert {r["chosen"] for r in rows} == {"A-Reverb", "B-Delay"}


def test_single_track_group_step_reads_naturally(lib):
    c = builder.customize(lib.get("techno"), TemplateOptions(level="beginner"))
    steps = builder.manual_steps(c)
    assert any("track 3 (Rumble)" in s and "select it" in s for s in steps)


def test_import_reads_only_small_json_template_files(tmp_path):
    from aca.templates.library import MAX_IMPORT_BYTES, LibraryError, TemplateLibrary
    lib = TemplateLibrary(user_dir=tmp_path / "user")
    secret = tmp_path / "config"
    secret.write_text("password=hunter2")
    with pytest.raises(LibraryError, match="not a .json"):
        lib.import_template(secret)
    big = tmp_path / "big.json"
    big.write_bytes(b" " * (MAX_IMPORT_BYTES + 1))
    with pytest.raises(LibraryError, match="larger"):
        lib.import_template(big)
