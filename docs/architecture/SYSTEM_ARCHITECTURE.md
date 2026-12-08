# System architecture

Status: **approved design record (Nov 2026, D20), now implemented.** Kept as the reasoning behind the
code; where it and the code differ, the code and [docs/ARCHITECTURE.md](../ARCHITECTURE.md) describe the
current state (later changes are recorded in [DECISIONS.md](../DECISIONS.md), D21 onwards).

Related: [DATA_CONTRACTS](DATA_CONTRACTS.md) · [DATA_FLOW](DATA_FLOW.md) ·
[ADAPTER_ARCHITECTURE](ADAPTER_ARCHITECTURE.md) · [CAPABILITY_MODEL](CAPABILITY_MODEL.md) ·
[OPERATION_MODEL](OPERATION_MODEL.md) · [SECURITY](SECURITY.md) · [ERROR_HANDLING](ERROR_HANDLING.md) ·
[ARCHITECTURE_DECISIONS](ARCHITECTURE_DECISIONS.md)

## 1. Shape of the system

```mermaid
flowchart TB
  client["MCP client + any model<br/>(Claude, Cursor, scripted client…)"]
  subgraph server["Assistant process (Python, local)"]
    mcp["MCP layer<br/>tools · resources · prompts · validation · permissions"]
    creative["Creative engine<br/>intent → production plan"]
    theory["Music theory engine<br/>scales · chords · voice leading · rhythm"]
    midi["MIDI engine<br/>patterns → notes · variation · humanize"]
    templates["Template engine<br/>genres · templates · patterns · validation"]
    registry["Device & plugin registry<br/>catalogue · discovery · resolution"]
    profile["User profile<br/>optional preferences"]
    ops["Operation engine<br/>plan · preview · approve · execute · verify · recover"]
    caps["Capability registry"]
    port(["DawAdapter port"])
  end
  subgraph live["Ableton Live"]
    rs["Remote Script adapter → Python Remote Script (MVP)"]
    sdk["Extensions SDK adapter → extension (post-MVP)"]
  end
  client <-- "stdio (JSON-RPC)" --> mcp
  mcp --> creative & ops & templates & registry & profile
  creative --> theory & midi & templates & registry & profile & caps
  midi --> theory
  ops --> caps & port
  registry --> port
  caps --> port
  port --> rs & sdk
```

Two rules hold the design together:

1. **Musical code never sees Live.** Creative, theory, MIDI and template code produce *musical*
   objects (a `ProductionPlan`); only the operation engine turns them into *DAW operations*, and only
   adapters know how Live does them.
2. **Nothing executes without a plan.** Every change to a set goes through the operation engine:
   plan → preview → approval (by mode) → execute → verify by read-back → recover on failure.

## 2. Layers and responsibilities

| Layer | Responsible for | Depends on | Must not |
|---|---|---|---|
| **MCP layer** | tools, resources, prompts; input validation against contracts; structured results; execution permissions (modes, `plan_id`, `confirm`) | creative, operation, template, registry, profile | contain musical logic or Live calls |
| **Creative engine** | turn a `CreativeIntent` into a `ProductionPlan`; choose approaches (genre, structure, roles, sounds); variations; adapt to the profile | theory, MIDI, templates, registry (read-only), profile, capabilities (read-only) | call adapters; call a model; parse free prose beyond a deterministic lexicon (see §4) |
| **Music theory engine** | pitch classes, scales, chords, roman numerals, voice leading, rhythm grids, meter, song-form arithmetic | nothing | depend on MIDI encoding or Live |
| **MIDI engine** | render patterns/styles to notes; variation, density, humanize, swing; musical checks (range, in-key, groove rules) | theory | know about clips, tracks or slots |
| **Template engine** | load/validate genre guides, templates, patterns, arrangement presets (data files + schemas); review status (D12) | theory (validation) | execute anything |
| **Device & plugin registry** | normalized device catalogue (native, by version/edition); discovery via adapter; user-declared plugins/racks; resolve `DeviceRequirement` → candidates with substitution class (D16) | capabilities, adapter (discovery only), profile | assume every plugin is discoverable |
| **User profile** | optional preferences: level, mode, genres, workflows, equipment, plugins, accessibility, execution limits | nothing | be required for any workflow |
| **Operation engine** | build `ExecutionPlan` from a `ProductionPlan` + `SessionContext`; validate against capabilities; preview; approval tokens; execute with tracking (journal); verify; recover | capabilities, adapter port | make musical decisions |
| **Capability registry** | merge static capability definitions with adapter probes; answer "can I do X here, how, with what limits?" | adapter port | guess from version numbers alone |
| **DAW integration layer** | adapters behind the `DawAdapter` port; connection, probes, session inspection, operation execution, actual results | Live | leak Live types upward |
| **Companion app** *(future)* | onboarding, configuration, template discovery, profiles, connection management | reads/writes the same config files and calls the same services | be required |

## 3. Process and deployment view

| Unit | Runtime | Ships as | Notes |
|---|---|---|---|
| Assistant (MCP server + engines) | CPython ≥ 3.10 (user machine) | Python package, run by the MCP client over stdio (`uvx` / `uv run`) | one process per client session; local-first |
| Remote Script | **Live's embedded Python (3.7 on Live 11.3, 3.11 on Live 12.1+)** | plain files copied to `<User Library>/Remote Scripts/` | no third-party deps; Python 3.7 syntax |
| Extensions SDK bridge *(post-MVP)* | Live's Extension Host (Node) | `.ablx` package | TypeScript (SDK requirement); never vendors the SDK |
| Companion app *(future)* | TBD | TBD | out of MVP |

## 4. AI provider abstraction

- **The MCP client's model does the language understanding.** It converts a request such as
  "a melodic house track with an atmospheric intro" into a structured `CreativeIntent` (the tool
  schemas describe every field). The assistant itself makes **no model calls** (D11).
- **Deterministic fallback**: a small lexicon parser (genre aliases, BPM/key regexes, mood and
  energy words) fills a `CreativeIntent` from plain text so the product works with simple or
  scripted clients and is testable without a model.
- **Optional reasoning port** (`ReasoningProvider`, post-MVP): an interface for features that truly
  need a model inside the server (e.g. naming, explanations in a companion app). Not implemented now.
  MCP *Sampling* is deprecated in spec 2026-07-28, so host-provided reasoning through MCP is not a
  foundation to build on; a configured provider would be an optional plugin.
- Theory, MIDI generation, validation, planning and execution are deterministic and seeded.

## 5. Repository organization

The brief proposes a TypeScript-style monorepo (`apps/`, `packages/*`). Adjusted to the research and
D14 (Python), the deployment units above, and the MVP size:

```
ableton-creative-assistant/
├── pyproject.toml                    # one Python distribution for the assistant (uv)
├── src/aca/                          # importable package "aca" (Ableton Creative Assistant)
│   ├── mcp/                          # MCP layer: tools/, resources/, prompts/, permissions.py, app.py
│   ├── creative/                     # creative engine: intent.py, planner.py, styles.py, variation.py
│   ├── theory/                       # music theory engine (pure)
│   ├── midi/                         # MIDI engine: render, variation, humanize, checks
│   ├── templates/                    # template engine: loader, schemas, validation, review status
│   ├── devices/                      # device & plugin registry: catalogue, resolution, discovery
│   ├── profile/                      # user profile: model, storage
│   ├── operations/                   # operation engine: planner, approvals, executor, verifier, journal
│   ├── capabilities/                 # capability registry + static definitions
│   ├── integrations/
│   │   ├── port.py                   # DawAdapter protocol + operation types
│   │   ├── fake/                     # in-memory adapter for tests and dry runs
│   │   └── ableton_remote_script/    # client for the Remote Script bridge
│   └── contracts/                    # pydantic models shared by layers (DATA_CONTRACTS.md)
├── bridges/
│   ├── remote_script/                # runs INSIDE Live (Python 3.7+, no deps) — today's AbletonMCP_Remote_Script
│   └── extensions_sdk/               # post-MVP, TypeScript, own package.json
├── src/aca/data/                      # shipped content, versioned with schemas (inside the package so it ships)
│   ├── genres/  templates/  patterns/  arrangements/  workflows/
│   └── devices/                      # native device catalogue per Live version/edition
├── tests/  unit/  contract/  integration/  live/  fixtures/
└── docs/  research/  architecture/  api/  guides/
```

Why not nine separate packages now:
- They would all ship together in one process; separate distributions add versioning and release
  overhead with no deployment benefit.
- **Boundaries are enforced anyway**: an import-contract check (`import-linter`, dev-only) fails CI when,
  for example, `aca.creative` imports `aca.integrations`, or `aca.theory` imports anything.
- Split a subpackage into its own distribution only when something else consumes it independently
  (e.g. the companion app, or publishing the theory engine).
- **Separate units where runtimes differ**: the Remote Script (Live's Python, no deps) and the SDK
  bridge (TypeScript) live under `bridges/`, each with its own tests and packaging.

Allowed dependencies (enforced):

```mermaid
flowchart LR
  mcp --> creative & operations & templates & devices & profile & capabilities
  creative --> theory & midi & templates & devices & profile & capabilities
  midi --> theory
  templates --> theory
  operations --> capabilities & integrations
  devices --> capabilities & integrations
  capabilities --> integrations
  creative & theory & midi & templates & devices & profile & operations & capabilities & integrations --> contracts
```

## 6. From the fork's code to this layout (done in phase 1a, except the engine split)

Incremental, behaviour-preserving moves (each its own commit, tests green):

| Today (*exists*) | Becomes |
|---|---|
| `MCP_Server/music/theory.py` | `aca/theory/` |
| `MCP_Server/music/patterns.py` | `aca/midi/` (patterns become data in `data/patterns/`) |
| `MCP_Server/genres/guide.py` + `library/` | `aca/creative/` (choice resolution) + `data/genres/` |
| `MCP_Server/templates/engine.py` | split: spec validation → `aca/templates/`; plan/execute → `aca/operations/` |
| `MCP_Server/tools_*.py`, `server.py` tools | `aca/mcp/tools/` |
| `server.py` socket client | `aca/integrations/ableton_remote_script/` |
| `AbletonMCP_Remote_Script/` | `bridges/remote_script/` |
| upstream telemetry/dataset | removed (D4) |

Renaming the Python package and Remote Script folder is a breaking change for installs; do it once,
with the installer migrating the old Remote Script folder.
