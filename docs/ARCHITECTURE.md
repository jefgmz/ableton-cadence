# Architecture

> **Current state** of the code. The approved target design (D20) is in
> [`docs/architecture/`](architecture/SYSTEM_ARCHITECTURE.md).

## Layers

```
 Producer ──▶ MCP client + any model (understands the request, talks to the producer)
                │  MCP tools (stdio)
                ▼
 ┌──────────────────────────── MCP server (Python, this repo) ───────────────────────────┐
 │  Tool modules        tools_guide · tools_templates · tools_scenes · server.py (upstream) │
 │        │                                                                               │
 │  Creative layer      genres/guide.py   ── genre knowledge + choice resolution          │
 │  (pure, tested)      music/theory.py   ── notes, scales, roman numerals, voicing       │
 │                      music/patterns.py ── drums, bass, chords, leads → MIDI notes       │
 │        │                                                                               │
 │  Build engine        templates/engine.py: spec ─▶ plan (pure) ─▶ execute(send)          │
 │        │                                                                               │
 │  Live adapter        send(command, params) over TCP 127.0.0.1:9877, JSON               │
 └────────┼───────────────────────────────────────────────────────────────────────────────┘
          ▼
 ┌────────────── Remote Script (Python inside Ableton Live) ──────────────┐
 │  socket thread → _process_command → main-thread task (schedule_message) │
 │  upstream if/elif commands + EXTENDED_COMMANDS table                    │
 │  "deferred" handlers for multi-tick work (locators)                     │
 └────────────────────────────── Live Object Model ───────────────────────┘
```

**The client's model is the natural-language layer** (any MCP client, any model — D11). The server
does not parse prose and makes no model calls. It exposes intent-level tools (`plan_from_idea`,
`build_template`) whose parameters are musical decisions; the client maps "a relaxed reggae fusion
track at 92 BPM" onto them. Musical generation is deterministic, seeded code, so results are
reproducible and testable.

## Data flow of a build (idea or template)
1. `plan_from_idea(idea)` (aca.intent → aca.planner) or `preview_template(name, options)` (aca.templates.builder)
   produces a plan without touching Live.
2. The build tool turns it into a low-level build spec, and `engine.plan_build(spec, session_state)` computes
   ordered steps from the current set (tracks appended, scenes after the last used one, matching returns
   reused), so nothing existing is overwritten.
3. `aca.operations.plan_operations` resolves devices against Live's browser and returns a plan that waits for
   approval per mode; `execute_production_plan` runs it, verifies every step by read-back and undoes the whole
   plan if a critical step fails.

## Remote Script
- One file (`bridges/remote_script/AbletonCreativeAssistant/__init__.py`) because that is what Live loads; the package
  ships a byte-identical copy.
- Commands that change Live run on Live's main thread via `schedule_message`; reads mostly run on
  the socket thread (upstream behaviour).
- `EXTENDED_COMMANDS` maps a command to `(handler, mode, timeout)`; mode `True` = main thread,
  `"deferred"` = handler gets a `finish` callback and may span several ticks.
- Version handshake: `get_script_info` returns `script_version` and `capabilities`; the server
  checks `EXPECTED_REMOTE_SCRIPT_VERSION`.

## Data files
All shipped knowledge is JSON under `src/aca/data/`, validated on load (a bad file is reported, never fatal):
- `styles/*.json` — style families and subgenres (tempo, groove, roles and sounds, harmony, form, production).
- `patterns/*.json` — the MIDI pattern library (instrument- and key-independent, with variations and feel).
- `template_library/{genre,workflow}/*.json` — v2 templates for `build_template`.
- `devices/catalog.json` (native devices) and `devices/kits.json` (Drum Rack pad layouts read from Live).
- `coach/lessons.json`, `explanations.json`, `capabilities/*.json`.
- `<user data dir>/{styles,patterns,templates}/` — the producer's own files, same formats.

## Target integration architecture (D19)
Multiple adapters behind a `LiveAdapter` interface (typed operations + `capabilities()`): the Remote
Script adapter now, an Extensions SDK adapter for Live 12.4.5+ Suite later. See
`docs/research/UNIVERSAL_INTEGRATION_RESEARCH.md` §5.

## Known gaps (tracked in ROADMAP)
- Verified on Live 11.3.22 Suite, macOS only. Live 12, Windows and the Intro/Standard editions are expected to
  work and are not verified (D18).
- Generated material is rule-checked, not ear-reviewed: everything is `draft` until a listening review (D12).
- Live's API cannot create groups, reorder tracks, set routing, write Arrangement track automation or name
  locators on Live 11; Cadence says so and gives the manual step (`docs/LIVE_API_NOTES.md`).
- Drum clips are fitted to whatever kit loads, during the build (D30); the preview names the pads in advance
  only for kits recorded in `devices/kits.json`. Voices are matched by pad name, so a kit with unusual names may
  leave a voice out: the build reports it.
