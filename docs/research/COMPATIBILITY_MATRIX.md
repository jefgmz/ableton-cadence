# Compatibility matrix

Research date: 2026-11-11. Legend:

- ✅ **V** — verified by us in Live (11.3.22 Suite, macOS)
- ✅ **D** — documented by an official source (LOM reference for Live 12.4.5, or the Extensions SDK
  1.0.0 type declarations), not run by us
- ✅ **C** — claimed by a third-party project, not verified
- ⚠️ — possible with caveats (see note)
- ❌ — not available through that method as far as the sources show
- ❓ — unknown; needs verification

Columns: **RS** = Python Remote Script (Live's control-surface API, the path this repo uses).
**SDK** = Ableton Extensions SDK 1.0.0 (beta). **M4L** = Max for Live LOM (JS / live.object).

## 1. Integration methods by Live version and edition

| Method | Live 11 (all editions) | Live 12 Intro/Lite/Standard | Live 12 Suite | Status |
|---|---|---|---|---|
| Remote Script (Python) | ✅ V (11.3.22, Python 3.7) | ✅ C (livebridge, ok2ju "Lite included") | ✅ C | Unofficial, undocumented API; installation officially supported |
| Extensions SDK | ❌ | ❌ (Suite only, D) | ⚠️ 12.4.5+ **beta** only (D) | Official, public beta since 2026-06-02 |
| Max for Live | Suite or M4L add-on | Suite / add-on | ✅ | Official (Cycling '74 LOM); runs as a device inside a track |
| OSC / WebSocket bridges | = Remote Script (they are Remote Scripts) | same | same | Third-party |

## 2. Operating systems

| OS | Live itself | Remote Script bridge | Extensions SDK | Classification |
|---|---|---|---|---|
| macOS, Apple silicon | ✅ | ✅ V (this Mac) | ✅ D (SDK dev on macOS) | **Supported** (verified) |
| macOS, Intel | ✅ (Live supports it) | ⚠️ same code, untested | ✅ D | Technically possible, unverified |
| Windows 10/11 x64 | ✅ | ⚠️ installer has Windows paths (upstream), untested by us; ✅ C (livebridge) | ✅ D | Technically possible, unverified |
| Windows on ARM | ❓ | ❓ | ❓ | Unverified |
| Linux | ❌ Live has no Linux build (Wine is community-only) | ❌ | ❌ | **Unsupported** |

Exact minimum OS versions: Ableton's system-requirements page returned 404 during research; to be
confirmed before publishing requirements.

## 3. Feature matrix

| Capability | RS (Live 11.3) | RS (Live 12) | SDK 1.0.0 (12.4.5+ Suite) | M4L | Notes |
|---|---|---|---|---|---|
| **Session inspection** (tracks, clips, devices, params) | ✅ V | ✅ D | ✅ D | ✅ D | |
| **Track creation** — MIDI / audio | ✅ V (at index) | ✅ D | ✅ D (appends; no index) | ✅ D | |
| Return tracks — create | ✅ V | ✅ D | ❌ (no call in types) | ✅ D | |
| Track/return/scene delete | ✅ D (`delete_track`, `delete_scene` V) | ✅ D | ✅ D | ✅ D | needed for rollback (D7) |
| **Track organization** — rename, mute/solo/arm | ✅ V | ✅ D | ✅ D | ✅ D | |
| Track color | ✅ V (`color_index`) | ✅ D | ❌ (no track color in types) | ✅ D | |
| Group tracks — create | ❌ | ❌ | ❌ | ❌ | read `group_track` / fold only |
| Routing (input/output) | ✅ D (untested) | ✅ D | ❌ | ✅ D | |
| Mixer — volume, pan, sends | ✅ V | ✅ D | ✅ D (as parameters) | ✅ D | |
| **MIDI clip creation** — Session | ✅ V | ✅ D | ✅ D | ✅ D | |
| MIDI clip creation — Arrangement | ❓ (`Track.create_midi_clip` documented for 12.4.5, version of introduction not stated) | ✅ D | ✅ D | ✅ D | until verified on 11: duplicate a session clip to arrangement (✅ D, upstream) |
| **MIDI note editing** | ✅ V (`set_notes`, legacy) | ✅ D (`add_new_notes`, `apply_note_modifications`, since 11.0) | ✅ D (get/set all notes) | ✅ D | prefer the extended API on both |
| **Audio clips** — Session from file | ❌ (`create_audio_clip` 12.0.5+) | ✅ C (upstream comment) | ✅ D | ✅ D | |
| Audio clips — Arrangement from file | ❓ | ✅ D (`Track.create_audio_clip`) | ✅ D (+ warp/loop settings) | ✅ D | |
| Warp mode/markers | ✅ D (read) | ✅ D | ✅ D (get/set mode, read markers) | ✅ D | |
| **Arrangement editing** — read clips | ✅ D (`arrangement_clips` since 11.0) | ✅ D | ✅ D | ✅ D | |
| Arrangement — delete / clear range | ✅ D (`delete_clip`) | ✅ D | ✅ D (`clearClipsInRange`) | ✅ D | |
| Locators — create | ⚠️ V (toggle at playhead, multi-tick) | ⚠️ D (same API) | ✅ D (`createCuePoint(time)`) | ⚠️ D | |
| Locators — name | ❌ V (read-only on 11.3.22) | ✅ D (LOM: get/set) — unverified | ✅ D | ✅ D | |
| **Scene management** — create/duplicate/delete/rename | ✅ V | ✅ D | ✅ D | ✅ D | |
| Scene tempo / color | ✅ V | ✅ D | ⚠️ D (tempo read-only, no color) | ✅ D | |
| Fire scenes / clips, transport | ✅ V | ✅ D | ❌ | ✅ D | |
| **Device insertion** — native by name | ⚠️ via browser only | ✅ D (`Track.insert_device`, 12.3+) | ✅ D (`insertDevice(name, index)`) | ✅ D (12.3+) | "native devices only" (LOM) |
| Device insertion — presets, kits, racks (.adg/.adv) | ✅ V (browser) | ✅ V-equivalent path (browser) | ❌ (no browser) | ❌ | key gap of SDK/M4L |
| Device insertion — third-party plugins | ✅ D (browser `plugins` root; untested) | ✅ D | ❓ (name-based insert; plugins not documented) | ❌ | plugin internals never accessible |
| Delete / duplicate / reorder devices | ✅ V delete; ✅ D `move_device` | ✅ D | ✅ D (delete, duplicate) | ✅ D | |
| Rack chains, drum pads | ✅ D (read; `insert_chain` 12.3+) | ✅ D | ✅ D (insert chain, receiving note) | ✅ D | |
| Macro mapping creation | ❌ | ❌ | ❌ | ❌ | load pre-mapped presets |
| **Device parameter access** | ✅ V (normalized values) | ✅ D | ✅ D (internal value, default, value items) | ✅ D | |
| **Automation** — clip envelopes | ⚠️ Python API `automation_envelope` (✅ C ableton-js `Envelope`), untested | ⚠️ same | ❌ (none in 1.0.0 types) | ⚠️ D (`clear_envelope` only documented) | Ableton's blog mentions "automation" for Extensions; the 1.0.0 types contain none |
| Automation — arrangement envelopes | ❓ | ❓ | ❌ | ❓ | research item |
| **Browser access** | ✅ V | ✅ V-equivalent | ❌ | ❌ | Python Remote Script API only |
| **Preset access** — native presets/kits | ✅ V | ✅ | ❌ | ❌ | |
| Preset access — plugin presets / libraries (e.g. Kontakt) | ❌ | ❌ | ❌ | ❌ | workaround: user-saved racks |
| **Project saving / export** | ❌ | ❌ | ❌ | ❌ | `Song.file_path` read only |
| Audio rendering / analysis | ❌ (meters only) | ❌ | ✅ D (`renderPreFxAudio` lane → file) | ❌ | only analysis path found |
| **Undo** | ⚠️ D (`Song.undo/redo`, global) | ⚠️ D | ⚠️ D (no undo call; `withinTransaction` groups changes into one undo step) | ⚠️ D | never use global undo for rollback (D7) |
| Recovery / rollback | ✅ by deleting what we created | ✅ | ✅ (+ one undo step per build) | ✅ | |
| Observers / change events | ✅ D (listeners, upstream uses them) | ✅ D | ❓ (not in 1.0.0 types) | ✅ D | |
| Song key / scale — read | ✅ V | ✅ D | ✅ D | ✅ D | |
| Song key / scale — write | ✅ V (11.3.22) | ✅ D | ❌ (read only in types) | ✅ D | |

## 4. Edition-dependent content (not API)

| Content | Intro / Lite | Standard | Suite | Consequence |
|---|---|---|---|---|
| Native instruments/effects | subset | larger subset | all | resolve per installation (library probe, D10) |
| Core library presets and kits | small | medium | full | genre guides must fall back to native devices |
| Max for Live | ❌ | add-on | ✅ | never required |
| Extensions | ❌ | ❌ | ✅ (12.4.5+) | SDK adapter is Suite-only |

The exact device list per edition was not verified in this research (open item, ROADMAP phase 1).
