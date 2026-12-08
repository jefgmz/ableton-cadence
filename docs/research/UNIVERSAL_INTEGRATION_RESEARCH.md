# Universal Ableton integration — research

Research date: 2026-11-11. Companion documents: [COMPATIBILITY_MATRIX.md](COMPATIBILITY_MATRIX.md),
[EXISTING_PROJECTS_REVIEW.md](EXISTING_PROJECTS_REVIEW.md), [TECHNICAL_RISKS.md](TECHNICAL_RISKS.md).
No implementation was done as part of this research.

## Executive summary

1. **There are three ways into Live**: the Python **Remote Script** (control-surface) API, **Max for
   Live**, and since 2026-06-02 the official **Extensions SDK** (public beta, TypeScript/Node, Live 12.4.5+
   **Suite only**). OSC/WebSocket bridges (AbletonOSC, ableton-js) are Remote Scripts underneath.
2. **Only the Remote Script reaches every user**: Live 11 and 12, every edition, macOS and Windows, and
   it is the only path with **browser access** (presets, drum kits, racks, plugins). Its API is
   undocumented and unsupported by Ableton.
3. **The Extensions SDK is the official future but not yet universal**: typed, with features the Remote
   Script lacks (arrangement clip creation, named cue points, transactions = one undo step, pre-FX
   audio render), but beta, Suite-only, no browser, no transport, a proprietary licence, and the
   long-running MCP servers people run inside it are a usage Ableton does not describe.
4. **Max for Live is not a good primary path**: Suite/add-on only, must live as a device inside a
   track of the user's set, and its LOM has no browser either.
5. **Recommendation: D — multiple adapters, with the Remote Script as the primary (and for the MVP the
   only) adapter.** We **extend our own bridge** (B, the fork of ahujasid/ableton-mcp) rather than
   adopt another, borrowing proven practices (token auth, generic LOM access) from ableton-js and
   livebridge. An Extensions SDK adapter is planned for Live 12.4.5+ Suite after the SDK leaves beta,
   selected per operation through capability detection. The MCP server stays independent of both.
6. **MCP**: the spec moved to a stateless revision (2026-07-28); SDKs are on new majors (TypeScript
   v2 packages 2.4.0, Python `mcp` 2.3.0); clients are migrating unevenly. We stay on stdio and plan a
   tested migration from Python SDK 1.29 to 2.x.
7. **Correction found during this research**: all our "verified" behaviour was observed on **Live
   11.3.22**, not Live 12 (the only Live on the development Mac). Docs were corrected (D18).

## 1. Integration methods

### 1.1 Remote Scripts (Control Surface API)
- **What**: Python packages in `<User Library>/Remote Scripts/` that Live loads as a control surface.
  They run in Live's embedded Python on Live's main thread and can open local sockets.
- **Official status**: installation is documented by Ableton ([help article](https://help.ableton.com/hc/en-us/articles/209072009));
  the API itself is **not documented**. Since Live 11 scripts must be Python 3. Community
  references: Cycling '74 LOM (shared object model), structure-void.com docs (built from bytecode
  and runtime introspection — do not copy code from decompiled sources).
- **Runtime**: Python 3.7 on Live 11.3.22 (verified from Live's compiled `cpython-37.pyc`); Python
  3.11 on Live 12.1+ (community reports, unverified).
- **Strengths**: all versions/editions, browser, transport, observers, full LOM incl. `Song.undo`.
- **Weaknesses**: undocumented; main-thread scheduling; some effects land a tick later; one file
  that Live loads; must be reloaded (restart Live or reselect the control surface) after changes.

### 1.2 Max for Live and the LOM
- **What**: Max devices (`live.path`, `live.object`, `live.observer`, JS `LiveAPI`) see the Live Object
  Model. Reference: [docs.cycling74.com/apiref/lom](https://docs.cycling74.com/apiref/lom/) (documents Live 12.4.5).
- **Strengths**: official documentation; the reference is the best public description of the LOM
  shared with Remote Scripts.
- **Weaknesses**: needs Suite or the Max for Live add-on; the device must be in the user's set (it
  becomes part of their project); no Browser class; heavier to install and update.

### 1.3 Extensions SDK (official, beta)
- **Sources**: [Ableton blog, 2026-06-02](https://www.ableton.com/en/blog/introducing-extensions-sdk/),
  [SDK landing page](https://ableton.github.io/extensions-sdk/); full docs are behind the beta program
  (Centercode). API surface read from the public type declarations of `@ableton-extensions/sdk@1.0.0-beta.0`
  (as vendored by ulm0/ableton-live-mcp; only `.d.ts` read, no compiled code inspected).
- **Requirements**: Live 12.4.5+ **Suite** beta; Node.js (Ableton recommends v24.16 LTS for development;
  the package declares `node >= 22.11`); macOS or Windows.
- **Model**: extensions run in Live's *Extension Host* (Node.js). Ableton describes context-menu actions
  (scopes: tracks, clips, clip slots, scenes, drum racks, Simpler, arrangement selections) with modal and
  progress dialogs. `activate()` runs at load; community MCP extensions start an HTTP server there.
- **API 1.0.0 highlights** (types): tempo get/set; tracks (create MIDI/audio, delete, duplicate, name,
  mute/solo/arm); arrangement and session MIDI/audio clip creation; notes get/set; clip name, color,
  loop, muted; warp mode; device insert by name, delete, duplicate; rack chains; drum chain notes;
  parameters (internal value, default, value items); mixer; scenes create/delete/duplicate/name;
  cue points create/delete/**name**; `withinTransaction` (one undo step); `renderPreFxAudio`;
  `importIntoProject`; storage/temp directories.
- **Missing in 1.0.0**: browser/presets, transport and launching, return-track creation, track color,
  routing, automation envelopes, song key/scale writes, observers.
- **Licence**: proprietary Ableton licence (see §6).

### 1.4 Other official methods
- **Ableton Link**: tempo/phase sync only; no set access. Not relevant for editing.
- **MIDI / MIDI Remote mapping**: control only; no structural editing.
- No other documented programmatic integration was found.

## 2. MCP findings

| Item | Finding | Source |
|---|---|---|
| Spec revision | **2026-07-28**: stateless (no `initialize`, no sessions), `server/discover`, `resultType`, MRTR for elicitation; Tasks moved to extension `io.modelcontextprotocol/tasks`; Roots, Sampling, Logging deprecated | [changelog](https://modelcontextprotocol.io/specification/2026-07-28/changelog) |
| TypeScript SDK | v2 split packages `@modelcontextprotocol/server` / `client` **2.4.0**, `node >= 20`; v1 `@modelcontextprotocol/sdk` 1.32.2 (`node >= 18`) maintained ≥ 6 months | npm registry; [repo](https://github.com/modelcontextprotocol/typescript-sdk) |
| Python SDK | `mcp` **2.3.0** (`requires_python >= 3.10` on PyPI; docs say 3.11+ — conflicting); `FastMCP` → `MCPServer`, `McpError` → `MCPError`, `get_context()` removed; 1.x gets critical/security fixes. **This repo uses 1.29.0** | PyPI; [migration guide](https://py.sdk.modelcontextprotocol.io/migration/) |
| Transports | stdio and Streamable HTTP (HTTP+SSE deprecated) | spec |
| Tools / resources / prompts | all available; `outputSchema` + `structuredContent` (any JSON value in 2026-07-28) | spec |
| Errors | JSON-RPC errors; tool errors via `isError`; in Python SDK 2.x raising `MCPError` yields a JSON-RPC error | spec, migration guide |
| Cancellation / long operations | request cancellation; progress notifications on the request's stream; durable task handles via the Tasks extension (`tasks/get`, `tasks/update`, `tasks/cancel`) | spec |
| Client compatibility | uneven: reports of Claude clients sending the 2025-11-25 header with 2026-07-28 bodies; Cursor support unclear. **Unverified** — test per client | [Anthropic post](https://claude.com/blog/bringing-mcp-2026-07-28-to-claude), community reports |

**Implications**: keep stdio for the MVP (every desktop client supports it, nothing listens on the
network); use structured output for build results (verification reports); progress notifications
for builds; the Tasks extension is not needed while builds stay under a minute. Migrate to Python SDK
2.x as its own step with a client matrix test (R5).

## 3. Cross-platform strategy

| | macOS | Windows | Linux |
|---|---|---|---|
| Classification | **Supported** (verified, Apple silicon) | **Technically possible, unverified** | **Unsupported** (no Live build) |
| MCP server | Python package run by the client (`uv run` / `uvx`, stdio) | same | — |
| Remote Script install | copy to `<User Library>/Remote Scripts/` (path from Live's `Library.cfg`, upstream installer) | same mechanism; installer has Windows paths, untested | — |
| Bridge transport | TCP 127.0.0.1 + token | same; check firewall prompts | — |
| Token storage | user config dir, mode 0600 (`~/Library/Application Support/…`) | `%APPDATA%\…`, user-only ACL | — |
| SDK adapter (future) | `.ablx` dropped into Settings → Extensions | same | — |

Platform specifics live in the installer and the adapter configuration only; the musical engine and
MCP tools contain no OS logic.

## 4. Build versus reuse

| Option | For | Against | Verdict |
|---|---|---|---|
| **A. Reuse an existing bridge unchanged** (ableton-js, AbletonOSC, livebridge) | maturity (ableton-js since 2019), less code | none offers our batch/musical commands; ableton-js's wire protocol has no published spec and its client is TypeScript; AbletonOSC binds 0.0.0.0, UDP, no browser | No |
| **B. Extend an existing bridge** (our fork of ahujasid) | already verified in Live, Python end-to-end (D14), musical batch commands, tests with fakes | inherits an undocumented single-file script; we own maintenance | **Yes — primary** |
| **C. Develop a new integration from scratch** | clean design | repeats solved plumbing; no capability gain over B | No |
| **D. Multiple adapters by environment** | lets Live 12.4.5+ Suite users get SDK-only features (arrangement clips, named cues, one-step undo, audio render) while everyone else keeps working | two code paths to test; SDK beta/licence risks | **Yes — as the architecture**, with the SDK adapter after the MVP |

**Decision: D as architecture, B as the implementation of the primary adapter.** Concretely: the
Remote Script adapter is the MVP; an Extensions SDK adapter is added later behind the same interface
and selected per operation by capability (e.g. arrangement clip creation or named locators via SDK
when present, otherwise via the Remote Script).

## 5. Recommended architecture

```
 MCP client (any model) ── stdio ──▶ MCP server (Python, model-agnostic, no DAW logic)
                                         │  tools / resources / prompts
                                         ▼
                                 Creative engine (pure Python: theory, patterns, guides, plans)
                                         │  typed operations + verification
                                         ▼
                                 LiveAdapter interface ── capabilities()
                                   │                         │
              Remote Script adapter (MVP)          Extensions SDK adapter (post-MVP, Live 12.4.5+ Suite)
              TCP 127.0.0.1 + token                 loopback HTTP + token, thin TypeScript bridge
                       │                                     │
              Python Remote Script in Live          Extension in Live's Extension Host
```

Rules:
- The **MCP server never talks to Live directly**; it calls the creative engine, which calls a
  `LiveAdapter`. This satisfies "the MCP server must be independent of the DAW bridge".
- `LiveAdapter` exposes **typed operations** (create track, write notes, insert device…) and
  `capabilities()` (version, edition hints, supported operations), not raw commands.
- Each adapter declares capabilities from **feature probes** at connect time; unsupported operations
  return a structured "not available on this setup" result.
- Verification (read-back) and rollback (delete what was created) live in the engine, so every
  adapter gets them.
- The SDK adapter is the only place TypeScript would appear, because the SDK requires it; the brief's
  TypeScript requirement is otherwise handled by D14.

## 6. Licensing analysis

| Component | Licence | Implication |
|---|---|---|
| ahujasid/ableton-mcp (our base) and all reviewed projects | MIT | free to fork/reuse with attribution |
| Ableton Extensions SDK 1.0.0 | proprietary Ableton licence | use to build our own app; **no redistribution of the SDK outside our application**; beta materials **confidential**; **no reverse engineering**; follow UI guidelines; licence revocable; German law |
| Remote Script API | no licence (undocumented internal API) | reading Ableton's own compiled scripts/decompilations is a grey area; use only public references and runtime behaviour |
| MCP SDKs | MIT (Python, TypeScript) | no constraint |
| Live content (presets, kits) | part of the user's Live licence | we reference by name; never redistribute |

## 7. Security analysis

- **Threat**: any local process (or LAN host, if bound to 0.0.0.0) can send commands that load files,
  delete content or drive the transport.
- **Today**: loopback bind (inherited fix), no auth. **Planned**: shared token (D17).
- **Observed elsewhere**: 0.0.0.0 binds (AbletonOSC, David-J-Shibley) — avoid; bearer tokens and
  Origin checks on HTTP extensions (ulm0, idx3d, norrby) — adopt if we expose HTTP.
- **Supply chain**: SDK extensions run arbitrary Node code inside Live's host (Ableton warns about this);
  our adapter must be small, auditable and dependency-light.
- **Data**: local-first; no telemetry (D4); no project content leaves the machine except what the user's
  MCP client sends to its model provider.

## 8. Unverified assumptions

- Remote Script behaviour on **Live 12** (all our runs were Live 11.3.22).
- Remote Scripts working on Live 12 Intro/Lite/Standard (claimed by livebridge and ok2ju).
- **Windows** installation and loopback sockets.
- `Track.create_midi_clip` (arrangement) on Live 11.
- `CuePoint.name` settable on Live 12 (LOM says get/set).
- Python 3.11 on Live 12.1+.
- Clip automation through the Python API (`automation_envelope`), as ableton-js does.
- Third-party plugin loading through the browser `plugins` root.
- Native device names in non-English Live UIs.
- Long-running servers inside the Extension Host remaining allowed (R3).
- MCP 2026-07-28 support in Claude Desktop, Claude Code and Cursor.
- Python SDK 2.x minimum Python version (PyPI ≥ 3.10 vs docs 3.11+).
- Exact OS minimums (Ableton's requirements page returned 404 during research).

## 9. Sources

Official: [Ableton — Introducing Extensions SDK](https://www.ableton.com/en/blog/introducing-extensions-sdk/) ·
[Extensions SDK landing](https://ableton.github.io/extensions-sdk/) ·
[Installing third-party remote scripts](https://help.ableton.com/hc/en-us/articles/209072009) ·
[LOM reference (Live 12.4.5)](https://docs.cycling74.com/apiref/lom/) ·
[LOM Track](https://docs.cycling74.com/apiref/lom/track/) · [Song](https://docs.cycling74.com/apiref/lom/song/) ·
[Clip](https://docs.cycling74.com/apiref/lom/clip/) · [CuePoint](https://docs.cycling74.com/apiref/lom/cuepoint/) ·
[MCP 2026-07-28 changelog](https://modelcontextprotocol.io/specification/2026-07-28/changelog) ·
[MCP TypeScript SDK](https://github.com/modelcontextprotocol/typescript-sdk) ·
[MCP Python SDK docs](https://py.sdk.modelcontextprotocol.io/) and [migration guide](https://py.sdk.modelcontextprotocol.io/migration/) ·
npm registry (`@modelcontextprotocol/*`) · PyPI (`mcp`).

Press coverage of the SDK (secondary): [Sound On Sound](https://www.soundonsound.com/news/ableton-announce-extensions-sdk),
[Attack Magazine](https://www.attackmagazine.com/news/ableton-extensions-sdk-turns-live-suite-into-an-experimental-development-platform/),
[The Fader](https://www.thefader.com/2026/06/02/ableton-extensions-sdk).

Community: [structure-void MIDI Remote Scripts docs (forum announcement)](https://forum.ableton.com/viewtopic.php?p=1837228) ·
[Anthropic — Bringing MCP 2026-07-28 to Claude](https://claude.com/blog/bringing-mcp-2026-07-28-to-claude) ·
projects listed in EXISTING_PROJECTS_REVIEW.md (source code inspected 2026-11-11).

Local evidence: `/Applications/Ableton Live 11 Suite.app` (11.3.22), Live log (`Started: Live 11.3.22`),
`AbletonMCP/__pycache__/__init__.cpython-37.pyc`.
