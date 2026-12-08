# Roadmap

One phase at a time. A phase is done when every acceptance criterion is met **and verified**
(tests, plus a run in real Live where the criterion involves Live). Update the status here.

**MVP = phases 1–4, Ableton only (D13).** Phases 5–9 come after the MVP ships.
Integration research and the chosen architecture: `docs/research/` (D19).

## Phase 0 — Foundation and guided start ✅ done (Nov 2026)
Built on the fork: scenes, mixer, returns, browser search, device loading by name, batch
parameters, locators (multi-tick), full-sketch templates, user templates, capture current set,
and the guided flow (`get_genre_guide` → `create_session`) for 7 genres.
- [x] 150 tests passing without Live.
- [x] Guided reggae and pop sessions created and read back in Live 11.3.22 Suite (first recorded as Live 12 by mistake, D18).
- [x] Living docs: CLAUDE.md, ARCHITECTURE, DECISIONS, LIVE_API_NOTES, this roadmap.

---

## MVP

### Phase 1 — Reliability foundation ⏭ in progress
Goal: every operation is typed, verified, reversible on failure, edition-safe, and checked on Live 11
and 12 — built as the approved architecture (`docs/architecture/`, D20). Three parts, in order.

#### 1a — Clean foundation ✅ done (Nov 2026, verified on Live 11.3.22)
1. Remove upstream telemetry and dataset recording, their tools and consent prompts (D4).
2. Move to the approved layout (A2, A15): Python package `aca` under `src/`, Remote Script under
   `bridges/remote_script/`, behaviour-preserving moves; installer migrates the old Remote Script
   folder; product package `cadence`.
3. Socket token (D17): installer generates it; the script rejects requests without it.
4. Tooling: pyright, import-linter contracts for the layer rules (SYSTEM_ARCHITECTURE §5), Remote
   Script checked against Python 3.7 grammar; `scripts/check.sh` runs every gate.
   Adjusted while implementing: strict mode covers the modules that stay (`theory`, `midi`,
   `creative`, `integrations`, `paths`); `mcp/` and `templates/engine.py` — the code 1b replaces with
   typed contracts and the operation engine — run in pyright's standard mode until then (strict there
   reported 322 "unknown type" errors on untyped JSON dicts that 1b removes).

Acceptance criteria
- [x] No telemetry/dataset code or network calls remain; tool count drops by six (66 → 60).
- [x] Package, script and user directories use the new names; an existing install migrates
      (owner's `AbletonMCP` folder moved to backups by the installer).
- [x] Commands without the token are rejected by the Remote Script (verified in Live: missing,
      empty and wrong tokens refused, no change to the set).
- [x] pyright (strict on stable modules, standard on code replaced in 1b) and import-linter pass;
      the 3.7 grammar check passes.
- [x] Guided session still builds in Live 11.3.22 after the move (lo-fi session via the MCP server,
      18 s, read back: scenes, devices, deactivated GUIDE clips, locator positions).

#### 1b — Operations you can trust ✅ done (Nov 2026, verified on Live 11.3.22)
1. Contracts (A1) for the DAW family; `DawAdapter` port (A3) with `RemoteScriptAdapter` and
   `FakeAdapter` (A11); typed operation catalogue (A4); generic allowlisted LOM layer (A10).
2. Capability registry (A5): static definitions, probes (incl. Live version via the handshake),
   verification log; `get_capabilities` tool.
3. Bring `mcp/` and the engine replacement under pyright strict (completes the 1a typing goal).
   Done for everything except `templates/engine.py`, which stays in standard mode (0 errors) because
   its dict-based template specs are replaced by typed template contracts in phase 2.
4. Operation engine: `ExecutionPlan` with `plan_id` approvals and `confirm` (A7, D15), read-back
   verification, compensating rollback with `delete_track` / `delete_return_track` (A8, D7), journal
   (30-day local retention).
5. Device registry (A13): native catalogue, browser discovery, declared devices; substitution classes
   in the dry run (D16); native floor (D10) — per-edition device list confirmed from official sources.

Acceptance criteria
- [x] `create_session` and `build_template` run through the operation engine and return a per-item
      verification report from read-back.
- [x] A forced failure mid-build leaves the set as it was before (verified in Live:
      `tests/live/rollback_check.py`, identical tracks, devices, clips, scenes, locators, tempo, key).
- [x] With every preset candidate unavailable (simulated), each genre still builds with a native
      instrument on every track; substitutions are listed with their class; `different` ones need approval.
- [x] A build without a valid `plan_id` (outside autopilot) and a destructive call without
      `confirm=true` are refused.
- [x] `get_capabilities` answers every item of brief §5 on Live 11.3, verified.

#### Integration layer task (Nov 2026) ✅ on Live 11.3.22 / macOS
Connection status and health, session overview (track kinds, groups, devices by origin, selection,
arrangement), validated explicit changes (`plan_changes`) with confirm for destructive operations,
duplicate track/clip, note replacement with expression, meter-correct bar lengths, install and
troubleshooting docs, generated feature matrix, and the live suite (`tests/live`, 10/10 on 11.3.22).
Not available through Live's API and reported as such: group creation, track reordering, set file name on
Live 11. Not verified anywhere yet: Live 12, Windows, Intro/Standard editions.

#### MCP server v1 task (Nov 2026) ✅ on Live 11.3.22 / macOS
49 tools, 8 resources, 9 prompts with one result shape; server-enforced modes from the producer profile's
ceiling; plan → approve (confirm for destructive) → verified execution → status → undo. Verified with the
official MCP Python client over stdio and the live suite (10/10). Python SDK kept per D14. Not yet observed
in Claude Desktop / Claude Code / Cursor / VS Code (client matrix stays in 1c).

#### Creative Engine task (Nov 2026) ✅ pure engine, tested; not yet built into Live
Intent interpreter, harmony grammar, rhythm engine, genre knowledge library (18 families, 35
subgenres, hybrids, user styles), MIDI generator, arrangement engine, validation engine, production
plan generator, SMF export with 17 byte-stable fixtures, and 6 MCP tools. See `docs/CREATIVE_ENGINE.md`.
Brings forward phase 2 item 2 (automated musical checks) and phase 3's production plan model; the
ear review (phase 2) and a Live run of `build_from_idea` are still open.

#### Universal Template Builder task (Nov 2026) ✅ verified in Live 11.3.22 (macOS)
Template schema v2, validated library (built-in, user, imported, community, presets; import, export,
duplicate, customize), device requirement resolver with a native catalog, MIDI pattern library (43
patterns with variations, 4/4, 3/4, 6/8), levels and complexity tiers, preview, new/add/partial builds
with existing-work protection, 8 genre + 8 workflow templates, 7 new MCP tools (62 total). See
`docs/TEMPLATE_BUILDER.md`. The four `tests/live` template tests now pass on the dedicated project (12 Nov 2026).
Live run (12 Nov 2026, Live 11.3.22, an empty set the owner approved because
the dedicated test project was not reachable): device preview against the browser, add + undo (techno),
partial Drums group + undo (beatmaking), new target on a blank set + undo (pop), refusal once work exists;
every operation read back (track creation now verified too), set identical at the end. The four
`tests/live` template tests still need a run on the dedicated project. Open: ear review of the patterns.

#### Music Coach and Project Doctor task (Nov 2026) ✅ tested with the fake adapter
Read-only project context, Project Doctor (organization, arrangement, musical, technical) with evidence,
nature and confidence per recommendation, 24 lessons across three levels, contextual guidance for 11 symptoms
that separates session facts from what needs audio, learning-through-creation tools (explain, improve groove,
progression and transition demos, exercises from the project) and the audio-analysis port with no analyzer.
9 MCP tools (71 total). See `docs/MUSIC_COACH.md`. Open: a live read of a real project; an audio analyzer.

#### Companion app task (Nov 2026) ✅ tested with the fake adapter; not yet run against Live or reviewed visually
Local web UI (D24): Home, Create, Templates, My studio, Settings and Setup (9-step onboarding with confirmed
install and a restoring write test), design system with contrast tests, keyboard navigation, responsive
layout, revision-checked profile and settings. See `docs/COMPANION.md`.

#### MCP polish task (Nov 2026) ✅ verified on Live 11.3.22 / macOS (live suite 19/19)
Tool groups, annotations and profiles (essentials 25 / standard 40 / full 76); audition and stop; in-place clip
variation with undo; transition automation as clip envelopes; scenes to Arrangement with locators; api_probe
gating; optional `aca-audio` package (BS.1770 loudness, spectrum) through an entry point; `--check`,
`--version`, `--profile`; clean-wheel install verified. Remote Script 1.12 installed; api_probe and the live
suite (templates included) pass on the dedicated project, which is left identical. Not yet run live: filter
sweep (Auto Filter "Frequency"), scene audition; Live 12 and Windows remain open.
Client: Claude Desktop (macOS) runs the server from this checkout with the standard profile (40 tools): it
initialized, listed tools and, from a Claude session, read the set, planned an idea, built the techno template
(29 operations verified), auditioned a clip, ran the Project Doctor and undid the build, leaving the set as it
was (12 Nov 2026). The same 40 tools also loaded in a Claude Code session of the desktop app, which ran the
same flow. Client scope (owner, 12 Nov 2026): Claude clients only (Claude Desktop, Claude Code); other MCP
clients are out of scope for now.

#### Release trim (Nov 2026) ✅ verified on Live 11.3.22 / macOS (live suite 19/19 with Remote Script 1.13.1)
76 → 49 tools (D26); genre guides and built-in v1 templates retired; Remote Script 3519 → 2208 lines; quieter
logs; GitHub Actions CI (macOS, Windows, Linux × Python 3.10 / 3.13): green (13 Nov 2026). Windows passes the offline suite; Live on Windows is still unverified.
The first live run found that the trim had deleted a class constant the browser URI lookup needs (no device
loaded); 1.13.1 restores it, a unit test now walks the real lookup, and the live template test always undoes.

#### 1c — Compatibility pass
1. MCP SDK migration from `mcp` 1.29 to 2.x (A12, R5) with a client matrix test (Claude Desktop,
   Claude Code, scripted client; other clients out of scope per the owner); stay on stdio.
2. Model-free scripted MCP client test (D11) in the integration suite; opt-in `pytest -m live`.
3. Live 12 verification pass (needs a Live 12 install — open, D18); Windows pass if a machine exists.

Acceptance criteria
- [ ] Client matrix passes on the chosen SDK version.
- [ ] Scripted client test and `pytest -m live` pass on Live 11.3 (and Live 12 when available).
- [ ] The Remote Script runs on Python 3.7 (Live 11) and 3.11 (Live 12.1+); differences documented.

#### Public beta 0.1 (Nov 2026) ✅ verified on Live 11.3.22 / macOS
Musical performance layer (voicing, shared feel, phrasing, ensemble, D27), Latin and Caribbean styles and the
cumbia and salsa/son templates (D28), drum voices on the kit's real pads with Remote Script 1.14 (D29), parts
fitted to the set's key, chords and scenes. Release hygiene: SECURITY, CONTRIBUTING, CHANGELOG, issue
templates, template import limited to small .json files, companion Host check without the test host,
dependency floors and lock with no known advisories (pip-audit, Nov 2026).

### Phase 2 — Musical quality baseline
Goal: built-in musical material is good, not just valid (D12).
1. Review metadata for every drum pattern, bass/chord/lead style and genre guide: status
   (`draft` / `reviewed` / `approved`), reviewer, date, notes. Unapproved material is labelled as such
   in tool output.
2. Automated musical checks as tests: register per role, note density, velocity variation, in-key
   notes, voice-leading jumps, groove placement (e.g. one drop never hits beat 1). Necessary, not sufficient.
3. **Audition workflow**: put candidate material into a scratch scene in Live (A/B variants side by
   side, deactivated originals untouched) so a producer can listen and rate it.
4. Listening sessions with the owner, genre by genre; fix or remove what does not pass. Curate
   variations (fills, density levels, humanize amounts) that a producer would actually use.
5. Record per-genre reference notes (tempo feel, typical arrangement, sound character) used to judge.

Acceptance criteria
- [ ] Every built-in pattern and style has a review status; none ships as `approved` without an ear review.
- [ ] Every style family reviewed by ear; each has at least its default choices `approved`.
- [ ] Automated musical checks run in CI and fail on a deliberately broken pattern.
- [ ] Audition works in Live 11 and 12 and never modifies existing clips.

### Phase 3 — Quick Start and Creative Engine end-to-end
Goal (brief §12): "I want to create a melodic house track with an atmospheric intro, a strong groove
and an emotional breakdown" — and the earlier "a relaxed reggae fusion track at 92 BPM" — each
produce a coherent musical plan, checked against available instruments, built as an editable,
verified project, with next steps.
- Creative Engine (module G): a **production plan** model = base genre + style modifiers (energy,
  mood, fusion influences such as jazz harmony or latin percussion) + **per-section intent**
  ("atmospheric", "strong groove", "emotional breakdown") mapped to concrete decisions: which
  tracks play, density, register, filter/reverb moves, chord changes. Unknown styles fall back to the
  closest genre and say so.
- Melodic house as a genre (or as house + "melodic" modifier, whichever the review shows is better).
- Three experience levels (beginner / intermediate / advanced) and three execution modes
  (guided / copilot / autopilot) per D15.
- Content levels (D5): `guide` (deactivated references), `starter` (one playable idea per role in the
  main sections), `sketch` (every section). Only `approved` material is used by default.
- The dry run is the musical plan the producer approves before anything is built.

Acceptance criteria
- [ ] Both success sentences yield plans whose tempo, key, groove, instrumentation and per-section
      intent follow the request; the plan names what it could not satisfy on this setup.
- [ ] Guided, copilot and autopilot behave as D15 describes (dry run / approval / authorized scope).
- [ ] Each content level builds and verifies in Live 11 and 12 with native devices only.
- [ ] The response explains the musical choices and next steps at the requested level.

### Phase 4 — Idea Generator
Drums, bass, chords, melodies and variations into a chosen clip slot, aware of the session's key and
progression, never overwriting: alternatives go to new slots. Variations of an existing clip
(density, rhythm, inversion, octave).
Acceptance: ideas land in the expected slots, in key, verified by read-back; nothing existing is
modified unless asked; generated material passes the phase 2 checks and uses reviewed styles.

---

## After the MVP

### Phase 5 — Extensions SDK adapter (Live 12.4.5+ Suite)
Only after the SDK leaves beta and the UI guidelines/licence are reviewed (research R2–R4). A thin
TypeScript bridge implementing `LiveAdapter` for what the SDK does better: arrangement clips, named
locators, one-undo-step builds (`withinTransaction`), pre-FX audio render for analysis. Never vendor
the SDK. Acceptance: the same workflows pass on both adapters; capability routing chooses per
operation; the Remote Script path still works without the extension.

### Phase 6 — Sound map, the producer's own instruments and hardware
Per-user sound map (role → preset) from a User Library scan, editable by the producer. Kontakt and
third-party plugins through saved Instrument Racks (plugin internals are not accessible — see
LIVE_API_NOTES). Always optional (D10). Acceptance: on the reference setup, sessions use mapped
sounds; elsewhere the native floor is used and reported. External hardware through Live's External
Instrument device where the producer's setup supports it.

### Phase 7 — Project Doctor
Read-only analysis from the snapshot: organization, gain staging from fader levels, device chains,
MIDI ranges/density, structure. Suggestions only; fixes are separate confirmed actions. No audio
analysis (not available through the API).

### Phase 8 — Music Coach
Explanations tied to the current session (the producer's actual tracks and chords), built from the
genre and theory knowledge in the code.

### Phase 9 — Workflow Assistant
Batch organization (rename, color, group, route) and arrangement operations once their API support
is verified on Live 11/12. Destructive operations require confirmation.

## Open research items
- Arrangement-view MIDI clip creation on Live 11 vs 12 (only session-to-arrangement duplication today).
- `Clip.add_new_notes` vs legacy `set_notes` on Live 11.
- Group track creation through the API (believed unavailable; verify).
- Native device availability per edition (Intro / Standard / Suite) for Live 11 and 12.
