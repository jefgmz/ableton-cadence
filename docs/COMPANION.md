# Companion app

A lightweight local app for three jobs: getting set up, configuring the assistant, and finding
templates and ideas. It does not replace Ableton Live and it is not a DAW. Everything musical
happens in Live and in the shared backend; the companion only shows it and asks for approval.

```bash
uv run cadence-companion            # opens http://127.0.0.1:8765/#token=… in your browser
uv run cadence-companion --window   # native window, if pywebview is installed
```

## Framework choice (D24)

| Option | Cross-platform | Maintenance | Integration with the Python backend | Size |
|---|---|---|---|---|
| **Local web UI served by Python (chosen)** | macOS, Windows, Linux; any modern browser, or a pywebview window | No extra toolchain: Starlette and uvicorn already come with the MCP SDK; plain HTML, CSS and JS modules with no build step | Imports the shared modules directly: the same types, the same Service, plans and approvals | ~100 KB of static files |
| Tauri | Good | Needs Rust, a JS build and per-OS signing | Backend runs as a sidecar process behind a second API | Small binary, large toolchain |
| Electron | Good | Node toolchain, frequent security updates | Sidecar process, like Tauri | 100+ MB |
| Qt (PySide6) | Good | One language, but a large dependency, and UI code in Python widgets | Direct | 150+ MB of wheels |

The chosen option keeps a single language and a single source of truth. The frontend contains no
musical logic: it calls the API and renders the results. The same `static/` folder could be
wrapped by Tauri later without changing it, if signed native installers become a requirement.

## Architecture

```
browser / pywebview ──HTTP (127.0.0.1, per-launch token)──► aca.companion.app (Starlette)
                                                             │
          shared backend: Service (plans, approval, execution, undo), templates, planner, styles,
          capabilities, profile, journal, Remote Script installer
```

- **Independent of MCP.** The companion never imports the MCP server, tools, prompts or resources,
  and an import-linter contract enforces this. It reuses `Service`, the same object the MCP tools
  use, so the approval rules and verification are identical.
- **Security.** The app binds to 127.0.0.1 only. Every `/api` call needs the per-launch token in
  the `X-ACA-Token` header and a local Host header, which blocks other websites and DNS rebinding.
  The token arrives in the URL fragment and is kept in this tab's `sessionStorage` only.
- **No blind overwrites.** Profile and settings writes carry the revision the screen loaded. If the
  file changed somewhere else, the write is refused (409) and the screen offers to load the newer
  version. Creating a file that already exists needs `overwrite`. Fields this version doesn't know
  are kept.
- **Approval.** Anything that changes Live returns a plan first. The companion shows what it will
  do, the sound substitutions and the manual steps, and runs it only when you press "Build in
  Live". Deleting or replacing content always asks again. Raising the mode ceiling to autopilot
  needs an explicit confirmation.

## Screens

| Screen | What's there |
|---|---|
| Transport strip | Connection LED, Live version, project, tempo, mode, and a Guided / Full control switch (V) |
| Home | Connection details or what to do when Live isn't reachable, capabilities by area, quick actions, recent operations from the journal, undo the last build |
| Create | Starting points (guided view), your idea in words, genre and subgenre, mood, tempo, level, output and seed (full control), the plan (key, chords, sections with energy), then "Build in Live" with a plan to approve |
| Templates | Search (/), category, level and genre filters, a list with a preview pane: structure, devices as resolved on your Live, missing dependencies, sections, manual steps, required capabilities, what is left out at your level. Build into the open set or an empty one; import, export, duplicate |
| My studio | Level, genres, workflows, instruments, audio interfaces, MIDI controllers, plugins (any brand or none), preferred sounds by role (full control) |
| Settings | Default mode and ceiling, confirmations (deleting always asks), connection host, port and timeout, theme, interface detail, optional AI provider (an environment variable name, never a key), storage paths, logging |
| Setup | The onboarding steps below |

**Levels.** The guided view shows explanations, starting points and simplified forms. Full control
shows every option, the plan's step list, assumptions and capabilities. Both views can do
everything; the guided one just shows less at once, and the switch is always in the strip.

**Keyboard.** 1–5 switch sections, V switches the view, / focuses search, arrow keys move
through the template list, Escape closes dialogs. There is a skip link and visible focus
everywhere.

**Responsive.** The section rail becomes a bottom bar under 640 px. Two-column layouts stack
under 900 px.

## Onboarding

1. **Operating system:** macOS and Windows are supported for Live. Other systems are reported
   honestly; templates and ideas still work there.
2. **Runtime:** Python version and packages, and uv if present.
3. **Ableton Live installation:** looked for in the usual folders and in Live's preference
   folders. "Not found" is not treated as "not installed".
4. **Integration methods:** the Remote Script (supported), Live 12.3 extensions (detected once
   connected) and the SDK adapter (planned).
5. **Remote Script installation:** a preview of each target with install, update (with backup)
   or no change. It writes only after you confirm.
6. **Connection:** a probe of Live, with the fix when it fails.
7. **Capabilities:** available operations, and those not yet verified on this Live version.
8. **Producer profile:** optional; links to My studio.
9. **Safe test:** always a read. Optionally a write test, after you confirm: it creates
   "ACA Connection Test", undoes it and checks the set is identical.

## Design system

`static/css/tokens.css` defines the "studio console" design system.

**Color.** Dark first, with a light theme for bright rooms:

| Role | Token and value |
|---|---|
| Background | `--desk` #1B1E24 |
| Panels | `--panel` #23272F |
| Dividers | `--line` #343A45 |
| Text | console-legend ivory #E7E4DD |
| Secondary text | `--muted` #9AA0AA |
| Accent | meter amber #F2B33D, only for the primary action, focus and the active state |
| Status LEDs | ok #5CC28A, error #E5615B |

**Type.** The system font with a fixed scale and tabular numerals, so tempo and counts don't jitter.

**Music references, kept small:**
- a transport strip with a large tempo readout;
- LED status lights;
- level-meter bars for capability coverage and section energy;
- channel-strip colors for track groups in previews.

**Contrast.** Tested in both themes: text ≥ 7:1, secondary text ≥ 4.5:1, text on the accent
≥ 4.5:1.

**Motion.** Only for state: a busy LED pulse and an indeterminate progress bar. Both turn off
under `prefers-reduced-motion`.

## Tests

`tests/test_companion.py` runs against the fake adapter. It covers:
- token and host checks;
- static assets;
- status online and offline;
- history grouping, including undo;
- idea plan and build, and readable errors;
- template list, search, preview, new-target refusal, import, export and duplicate;
- profile revision conflicts, unknown fields kept, the autopilot confirmation;
- settings validation, with no keys stored;
- every onboarding check;
- install only with confirmation and preview without writing;
- the safe test restoring the set;
- the unsupported-OS message;
- a broken settings file left untouched;
- internal errors returned as readable results;
- accessible markup and token contrast.

`tests/companion_js/logic.test.mjs` runs the frontend's pure logic (filters, level, formatting,
result messages, list parsing, onboarding progress, shortcuts) with `node --test`. The pytest
wrapper runs it when node is present.

## Limitations

- **Tested with the fake adapter.** The companion hasn't been tested against a real Live yet;
  that is the next step.
- **Undo is per process.** The companion can undo only builds it ran itself. The MCP server keeps
  its own undo for builds it runs.
- **Connection settings apply on restart.** The companion reads them at start; the MCP server
  reads `ACA_LIVE_HOST` and `ACA_LIVE_PORT`.
- **No native installer.** You run it with `uv run cadence-companion`. A Tauri wrapper around the same
  static files is the path if signed installers are needed.
- **Detection is best effort.** Audio devices and MIDI controllers are not detected; you list
  them in My studio. Live installations outside the usual folders are not found, but the
  connection check still works.
