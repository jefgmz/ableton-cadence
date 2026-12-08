# Cadence (Ableton Creative Assistant) — working notes for Claude

A music production assistant for Ableton Live, built on a fork of
[ahujasid/ableton-mcp](https://github.com/ahujasid/ableton-mcp) (MIT). The value is the
musical layer (styles, theory, voicing, feel, patterns, session building), not the number of tools.

The product brief is `docs/PRODUCT_BRIEF.md`; departures from it are recorded in `docs/DECISIONS.md`.

**At the start of every phase, read this file plus `docs/ROADMAP.md` (current phase and its
acceptance criteria), `docs/ARCHITECTURE.md`, `docs/DECISIONS.md` and `docs/LIVE_API_NOTES.md`.**
Integration research (methods, compatibility matrix, existing projects, risks): `docs/research/`.
Target architecture (approved, D20): `docs/architecture/` — start at SYSTEM_ARCHITECTURE.md.

## Product principles (short form)
1. Musical usefulness over tool count; complete workflows over loose low-level calls.
2. Never invent Live capabilities. If unsure, check `docs/LIVE_API_NOTES.md` or test in Live.
3. Never report success without reading Live back to confirm it.
4. Never overwrite or destroy the user's work: add after existing tracks/scenes, ask before deleting.
5. The producer stays in control: recommend, let them choose, show a dry run first.
6. Prefer editable MIDI and native Live devices; use the user's own presets/plugins when known.
   **Never substitute a sound silently** (D16): show requested → resolved before building, ask
   when the character changes, report what was actually loaded.
7. Ask only what changes the result. Explain when guidance is wanted.

### Five project rules (from the owner; see DECISIONS D9–D13)
8. **Real capabilities, not fictional compatibility.** OS, Live version and edition differ. Detect
   what is available and adapt; never claim support that has not been verified on that target.
9. **No dependency on specific plugins.** Every session must work with native Live devices that the
   user's edition has. Plugins and packs are optional upgrades, never requirements.
10. **No dependency on one AI model.** The server is a plain MCP server usable from any client and
    model. Musical generation is deterministic code (seeded); no model call per operation, and tool
    contracts never assume a particular assistant.
11. **Musical quality first.** Valid MIDI is not good MIDI. Patterns are curated and reviewed by
    ear; automated checks are necessary, never sufficient. Unreviewed material is marked as such.
12. **Design to grow, build the MVP.** Leave seams for future integrations, but only build what the
    current phase of the MVP needs, and make Ableton's main workflows excellent first.

## Layout
| Path | What it is |
|---|---|
| `bridges/remote_script/AbletonCreativeAssistant/__init__.py` | Runs **inside Live** (Live's Python: 3.7 on 11.3, 3.11 on 12.1+). TCP server on 127.0.0.1:9877, JSON commands. New commands go in `EXTENDED_COMMANDS` (handler, main-thread mode, timeout). |
| `src/aca/integrations/ableton_remote_script/bundled/remote_script_init.py` | Byte-identical copy shipped in the package. **Always sync** after editing the script (a test enforces it). |
| `src/aca/integrations/ableton_remote_script/` | Installer (with legacy-folder migration) and version handshake. |
| `src/aca/mcp/server.py` | MCP server; registers `aca/mcp/tools/*` and applies the tool profile (`catalog.py`). |
| `src/aca/mcp/tools/` | One module per tool group: `session.py`, `edit.py`, `creative.py` (generate_part, vary_clip), `compose.py` (ideas), `templates.py`, `perform.py`, `coach.py`, `analysis.py` (plans, status, undo). |
| `src/aca/theory/`, `src/aca/midi/` | Pure theory and pattern rendering (no Live); `midi/smf.py` writes/reads MIDI files. |
| `src/aca/{rhythm,styles,intent,compose,arrange,validation,planner}` | Creative Engine (see `docs/CREATIVE_ENGINE.md`): idea → intent → plan → build spec. Pure, strict-typed, seeded. |
| `src/aca/templates/engine.py` | Low-level build spec → steps (v1 sketches; v2 templates compile to it). |
| `src/aca/templates/{library,builder}.py`, `src/aca/contracts/templates.py` | Universal Template Builder (see `docs/TEMPLATE_BUILDER.md`): schema v2, storage, customize → preview → build steps, existing-work protection. |
| `src/aca/analysis/{context,music,doctor,audio}.py`, `src/aca/coach/` | Project Doctor and Music Coach (see `docs/MUSIC_COACH.md`): read-only context, evidence-labelled findings, lessons, audio-analysis port (no analyzer). |
| `src/aca/mcp/catalog.py`, `src/aca/mcp/tools/perform.py` | Tool groups, annotations and profiles (D25); audition, in-place variation, transition automation, scenes → Arrangement. |
| `packages/aca-audio/` | Optional audio analysis package (numpy): loudness (BS.1770) and spectrum, registered via the `aca.audio_analyzers` entry point. Tests need `--with numpy` (check.sh does it). |
| `src/aca/companion/` | Companion app (see `docs/COMPANION.md`): Starlette API over the shared backend + `static/` (HTML/CSS/JS, no build). Never imports the MCP transport. |
| `src/aca/patterns/`, `src/aca/devices/resolver.py` | MIDI pattern library (`data/patterns`) and device requirement resolver (`data/devices/catalog.json`). |
| `src/aca/data/` | Shipped content: `styles/*.json` (genre knowledge), `template_library/{genre,workflow}/*.json` (v2 templates), `patterns/*.json`, `coach/lessons.json`. Old v1 template specs and genre-guide build specs are test fixtures (`tests/fixtures/`). |
| `src/aca/paths.py` | Per-user directories and `ACA_*` settings (legacy names accepted). |
| `tests/` | Pytest. Fake Live objects for the Remote Script; no Ableton needed. |

## Commands
```bash
./scripts/check.sh                              # tests + pyright + layer rules (run before committing)
uv run --with pytest pytest -q                  # tests only (no Live needed)
cp bridges/remote_script/AbletonCreativeAssistant/__init__.py src/aca/integrations/ableton_remote_script/bundled/remote_script_init.py
uv run cadence-install                # copy the script into Live's User Library
```
After installing the script, **restart Live**: toggling Control Surface → None → AbletonCreativeAssistant
did not reload it on 11.3.22 (12 Nov 2026). Until then Live runs the old script; `cadence
--check` reports the running version. Live tests (`tests/live`, `ACA_LIVE_TESTS=1`) run only on a dedicated
test set whose first track is named "ACA Integration Test"; never on a producer's own set.

Claude Desktop runs the server from this checkout (`uv run --directory … cadence`);
server changes need a Claude Desktop restart. For quick checks against Live without restarting,
talk to the socket directly (a 20-line client: send `{"type", "params"}` JSON, read JSON back).

## Conventions
- Bump `SCRIPT_VERSION` and `EXPECTED_REMOTE_SCRIPT_VERSION` together when the command surface changes.
- **The Remote Script must stay Python 3.7-compatible** (Live 11.3 embeds 3.7; Live 12.1+ uses 3.11):
  no walrus operator, no `match`, no 3.8+ stdlib APIs.
- The development Mac runs **Live 11.3.22 Suite**; say "verified on 11.3.22", never "Live 12", unless
  a Live 12 run happened (D18).
- Remote Script handlers validate input and raise; the dispatcher turns errors into `{"status": "error"}`.
- Anything Live does asynchronously (playhead moves, cue toggles) needs a `"deferred"` handler that
  spreads work over ticks — see `_run_cue_jobs`.
- Musical logic stays pure and unit-tested; Live-facing code is tested against fakes that mimic
  behaviour verified in real Live (write the verified behaviour into `docs/LIVE_API_NOTES.md`).
- Device parameters: most are normalized 0..1; prefer `"NN%"` values in specs. Names are matched
  ignoring case and punctuation.
- Genre/guide content is English; Claude presents it in the user's language.
- Changing generation changes `tests/fixtures/midi/`: regenerate with `scripts/make_midi_fixtures.py`
  and listen to the diff before committing.
- Commit messages explain why; end with the Co-Authored-By line from the session instructions.
- Typing target is pyright strict (see ROADMAP phase 1); new code should already be fully annotated.

## Levels and modes (D15)
Experience level (beginner / intermediate / advanced) sets how much is explained. Execution mode
(guided / copilot / autopilot) sets when approval is needed. Destructive or high-impact operations
always need explicit confirmation, in every mode.
