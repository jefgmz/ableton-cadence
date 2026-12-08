# Live API notes (verified behaviour)

What the Live API actually does, as observed through this project's Remote Script. Every entry
says where it was verified. Add an entry whenever Live surprises us; do not design features on top
of behaviour that is neither listed here nor in the official LOM reference.

**Verified on: Live 11.3.22 Suite (build 2024-02-29), macOS, Apple silicon, embedded Python 3.7**
(`__pycache__/__init__.cpython-37.pyc`), November 2026.

> Correction (Nov 2026): earlier versions of this file said "Live 12". The tests ran on Live 11.3.22,
> the only Live installed on the development Mac. Live 12 behaviour below is marked as coming from
> the official LOM reference (docs.cycling74.com/apiref/lom, documents Live 12.4.5) and is
> **unverified** until run on Live 12.

## Bridge
- Token check (D17) verified on 11.3.22: requests with no, empty or wrong token are refused with
  `bridge.auth_failed` and change nothing; Live reads the token file next to the script at load.

## Python runtime
- Live 11.3.22 embeds **Python 3.7** (verified). Live 12.1+ embeds Python 3.11 (community reports,
  unverified). The Remote Script must stay valid Python 3.7 syntax.

## Transport and time
- **Setting `song.current_song_time` takes effect on the next tick**, not immediately. Any action
  that depends on the playhead (`set_or_delete_cue`) must wait at least one tick. (11.3.22, verified)
- While playing, the playhead keeps moving between ticks; position-dependent actions must stop
  playback first or they land in the wrong place. (11.3.22, verified)
- `stop_playing()` is asynchronous: `is_playing` still reads `True` right after the call. (11.3.22)

## Locators (cue points)
- The only creation path in the Python API is `song.set_or_delete_cue()`, which toggles a cue at the
  playhead.
- **`CuePoint.name` is read-only on Live 11.3.22** ("can't set attribute", verified). The LOM
  reference for Live 12.4.5 lists `name` as get/set/observe — likely settable on Live 12 (unverified).
  The Extensions SDK 1.0.0 has `createCuePoint(time)` and `cuePoint.setName`.
- **The playhead cannot be moved past the end of the Arrangement** ("Cannot set the Songtime behind
  the Songlength", verified on 11.3.22). A new set's Arrangement is short, so locators for later
  sections cannot be placed until the Arrangement has content there; they are reported, not faked.
- The upstream `create_locator` sets the time and toggles in the same tick, so it creates the cue at
  the *previous* playhead position. Use `create_locators` (multi-tick): verified on 11.3.22 placing 5
  cues at beats 0/16/80/144/208 in one call.

## Devices
- `browser.load_item()` on a track with effects puts an **instrument at the front** of the chain;
  effects go at the end. Find the new device by comparing chains. (11.3.22, verified)
- `Track.insert_device(name, index)` inserts native devices by name **since Live 12.3** (LOM); not
  available on Live 11.
- Most device parameters are **normalized 0..1** even when the UI shows ms or Hz (Reverb
  "Decay Time"); some are native ranges (Glue Compressor "Threshold" -40..0). (11.3.22, verified)
- Parameter names differ for the same idea: Reverb "Dry/Wet", Echo "Dry Wet". (11.3.22, verified)
- `Device.type`: 1 instrument, 2 audio effect, 4 MIDI effect. The upstream class-name heuristic
  reported every native effect as "unknown". (11.3.22, verified)
- Plugins can be loaded from the browser, but **their internal browsers are not accessible**
  (no LOM class for it): Kontakt can be loaded, a Kontakt library cannot be chosen. Workaround: the
  user saves an Instrument Rack with the plugin preloaded. (LOM; to verify with Kontakt)
- Macro mappings cannot be created through the API (LOM; reported by David-J-Shibley/ableton-mcp).

## Browser
- Live 11.3.22 groups audio effects ("Delay & Loop", "Dynamics"…) and nests presets under device
  items (Instruments/Drift/…). **Neither reports `is_folder`**, so a search must descend into
  anything with children that is not a plain preset file. (11.3.22, verified)
- Item names include the extension (`808 Core Kit.adg`, `Skanker Bass.adg`). (11.3.22, verified)
- Search cost on Live 11.3.22 Suite: ~900 nodes for audio effects, ~3,200 for
  sounds + instruments, under 1 s per query. (verified)
- The browser exists only in the Python Remote Script API: the Max for Live LOM has no Browser class,
  and the Extensions SDK 1.0.0 has no browser module.

## Song
- **`Song.file_path` reads empty on 11.3.22 even for a saved set** (verified: set saved at 09:30:43,
  read at 09:31 with the set open). The LOM documents it for 12.4.5. Do not rely on the set name on Live 11.
- `root_note` / `scale_name` are readable and writable through `lom_get` / `set_song_properties`
  on 11.3.22 (verified), so a build's key change can be undone.

## Session, scenes, clips
- Live's default set has 4 tracks (2 MIDI, 2 audio), returns "A-Reverb" (Reverb) and "B-Delay"
  (Delay), 8 empty scenes with empty names. Return names read back with the letter prefix. (11.3.22)
- Scene `tempo` / `tempo_enabled` and `color_index` work; a new scene's `color_index` reads `None`.
  (11.3.22, verified)
- **Live 11's extended note API works on 11.3.22**: `remove_notes_extended` + `add_new_notes` with
  `MidiNoteSpecification`; probability and velocity deviation are applied and read back (verified).
- `Song.duplicate_track` puts the copy right after the source; `Track.duplicate_clip_slot` copies a clip to
  the next slot (verified by the live suite).
- `Clip.muted` (deactivated clip) is settable and reads back `true` (verified through the guided
  session's GUIDE clips). `Clip.set_notes()` works (legacy; `add_new_notes`
  exists since Live 11.0 per LOM). (11.3.22, verified)
- `song.root_note` / `song.scale_name` exist and are settable on **Live 11.3.22** (verified: set to
  A / "Minor" and read back). Earlier notes wrongly called them Live 12 only.
- `ClipSlot.create_audio_clip` requires Live 12.0.5+ (upstream code comment; unverified).

## Remote Script 1.12 additions — verified on Live 11.3.22 / macOS (12 Nov 2026)
`api_probe` on 11.3.22 reports every feature below as present (clip_fire, scene_fire, stop_all_clips,
clip_envelopes, envelope_insert_step, envelope_value_at_time, arrangement_duplicate, arrangement_delete,
arrangement_clips). The live suite (19/19) exercised and read back: launching a clip and stopping
(`Scene.fire` was probed, not exercised), writing a volume envelope with `create_automation_envelope` +
`insert_step` and reading it with `value_at_time`, clearing it, `duplicate_clip_to_arrangement` and
`Track.delete_clip` (undo), and in-place note replacement with exact restore. Each feature stays gated by
`api_probe` at run time for other Live versions.
- `ClipSlot.fire()`, `Scene.fire()`, `Song.stop_all_clips()`, `Song.stop_playing()` — audition.
  Launch follows the set's launch quantization; `is_triggered` / `is_playing` are read back.
- `Clip.automation_envelope(param)`, `Clip.create_automation_envelope(param)`, `Clip.clear_envelope(param)`,
  `AutomationEnvelope.insert_step(time, duration, value)`, `value_at_time(time)` — Session clip envelopes.
  Present on 11.3.22 (verified). Ramps are written as steps. Arrangement *track* automation has no API.
- `Track.duplicate_clip_to_arrangement(clip, time)` and `Track.delete_clip(clip)` (used for undo): both
  present and working on 11.3.22 (verified). `Track.arrangement_clips` (documented
  "since Live 11.0") is read to refuse overlaps with existing material.
- Auto Filter's cutoff parameter is assumed to be named "Frequency" (case and punctuation ignored); the filter
  sweep itself has not been run in Live yet (the live test covers the volume fade).

## Remote Script 1.14: drum pads — verified on Live 11.3.22 / macOS (13 Nov 2026)
- `RackDevice.drum_pads` lists 128 pads; a pad holds a sound when `pad.chains` is not empty; `pad.note` and
  `pad.name` read fine. `get_drum_pads` returns only loaded pads.
- `DrumChain.out_note` is the note sent *into* the chain's instrument (60 for every Core kit pad), not the pad's
  note: never use it to find a voice.
- Live's kits are not General MIDI. Core kits have 16 pads from C1 (36). Percussion Core Kit: 36 Conga Low,
  37 Clave, 38 Conga High, 39 Cowbell, 40 Conga Mute, 41 Egg Shaker, 42 Cabasa ... 51 Chimes (no kick).
  808 Core Kit: 36 Bass Drum, 37 Rim Shot, 38 Snare Drum ... 48 Maracas, 50 Cow Bell, 51 Claves. Selectah Kit
  (8 Dec 2026): 36 Kick, 37 Perc, 38 Snare, 40 Snare Jazz, 42 Hihat Closed Clean, 46 Hihat Open Chopped ... no
  rim. Layouts read from Live are kept in `src/aca/data/devices/kits.json`; voices are mapped by pad name
  (`aca.devices.drum_map`).
- Every build that loads a kit fits its drum clips inside the same plan (`drums.fit_pads`): pads read from Live
  after loading, notes moved, clips read back. Verified on 11.3.22 with the Selectah Kit (never read before):
  27/27 steps verified, every note on a real pad, the one drop's beat 3 on Kick + Snare.
- Return tracks read back with their letter: a return created as "Room" is named "C-Room". Verification accepts
  the prefix.
- `notes.replace` and `device.delete` have no read-back expectation in the engine: after running them, read the
  clips and devices back yourself (done for the cumbia fix: every clip's pitches and note count checked).

## Not available through any API we know
- Saving or exporting the set (no save function in the LOM; SDK 1.0.0 has none either).
- Reading audio content in the Python API (only real-time `output_meter_level`). The Extensions SDK
  1.0.0 can render a pre-FX lane to a file (`renderPreFxAudio`) — the only audio-analysis path found.
- Plugin-internal browsing; creating group tracks.
