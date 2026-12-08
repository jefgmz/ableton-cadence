# Existing projects review

Research date: 2026-11-11. Metadata from the GitHub API; architecture, binding, auth and API usage
from **source code** (shallow clones, read only, nothing executed). "Claims" are the project's own
statements that we did not verify by running the project.

## Summary table

| Project | Stars | Last push | License | Lang | Bridge | Live versions (claimed) | Network exposure | Auth |
|---|---|---|---|---|---|---|---|---|
| [ahujasid/ableton-mcp](https://github.com/ahujasid/ableton-mcp) (our upstream) | 3,345 | 2026-09-22 | MIT | Python | Remote Script, raw JSON over TCP 9877 | 11+ (we verified 11.3.22) | 127.0.0.1 (since its recent fix; older forks bind 0.0.0.0) | none |
| [ulm0/ableton-live-mcp](https://github.com/ulm0/ableton-live-mcp) | 1 | 2026-11-09 | MIT | TypeScript | **Extensions SDK** extension, MCP over Streamable HTTP inside Live | 12.4.5+ Suite (beta) | 127.0.0.1:8722, Origin check | optional bearer |
| [David-J-Shibley/ableton-mcp](https://github.com/David-J-Shibley/ableton-mcp) | 0 | 2026-06-19 | MIT | Python | Remote Script (fork of ahujasid), TCP | 11+, some tools 12.3+ | **0.0.0.0 (all interfaces)** | none |
| [idx3d/ableton-mcp-extension](https://github.com/idx3d/ableton-mcp-extension) | 2 | 2026-08-17 | MIT | TypeScript | Extensions SDK, Streamable HTTP | 12.4.5b8 (claims self-test 20/20) | 127.0.0.1 | bearer token |
| [norrby/live-mcp](https://github.com/norrby/live-mcp) | 0 | 2026-11-01 | MIT | TypeScript | **Hybrid**: SDK extension + optional Python Remote Script ("LiveRemote") | 12.4.15+ Suite | 127.0.0.1:9871 (MCP), :9870 (bridge) | optional token |
| [leolabs/ableton-js](https://github.com/leolabs/ableton-js) | 536 | 2026-11-04 | MIT | TS client + Python Remote Script | Remote Script, socket protocol, v5.0.4 | 11+ | 127.0.0.1 (configurable) | **optional salted auth** |
| [ideoforms/AbletonOSC](https://github.com/ideoforms/AbletonOSC) | 848 | 2025-11-19 | MIT | Python | Remote Script, OSC/UDP 11000/11001 | 11+ | **0.0.0.0** | none |
| [uisato/ableton-mcp-extended](https://github.com/uisato/ableton-mcp-extended) | 282 | 2026-05-07 | MIT | Python | Remote Script (ahujasid fork) + UDP for real-time params | claims 11/12 | localhost | none |
| [valentijnh/livebridge-ableton-mcp](https://github.com/valentijnh/livebridge-ableton-mcp) | 13 | 2026-09-23 | MIT | Python | Remote Script, TCP 9880 | claims 12, all editions, macOS + Windows | 127.0.0.1 | **random token** |
| [Pantani/ableton-mind](https://github.com/Pantani/ableton-mind) | 12 | 2026-11-11 | MIT | TS server + Python Remote Script | NDJSON JSON-RPC over TCP 9876 | claims 12.4.1 (alpha) | 127.0.0.1 | not found |
| [xiaolaa2/ableton-copilot-mcp](https://github.com/xiaolaa2/ableton-copilot-mcp) | 94 | 2026-07-29 | MIT | TypeScript | uses ableton-js | 11+ (via ableton-js) | via ableton-js | via ableton-js |
| [nozomi-koborinai/ableton-osc-mcp](https://github.com/nozomi-koborinai/ableton-osc-mcp) | 16 | 2026-11-08 | MIT | Go | uses AbletonOSC | 11+ | via AbletonOSC | none |
| [buntec/live-mcp](https://github.com/buntec/live-mcp) | 0 | 2026-11-10 | MIT | Rust | not inspected | claims 12.4.16 | — | — |

Stars and dates are a snapshot (2026-11-11). Everything listed is MIT; none of the projects is
backed by Ableton.

## Patterns that emerge

1. **Remote Script + local socket** (ahujasid, ableton-js, AbletonOSC, livebridge, ableton-mind):
   the only approach that works on Live 11 and every Live 12 edition, and the only one with **browser
   access** (presets, kits, plugins). The API is undocumented by Ableton.
2. **Extensions SDK extension** (ulm0, idx3d, norrby): official, typed and better at structure
   (arrangement clips, named cue points, transactions, audio render), but Live 12.4.5+ **Suite** beta
   only, no browser, no transport. All three run a long-lived HTTP MCP server inside Live's
   Extension Host; Ableton presents extensions as context-menu, run-and-stop tools, so this usage
   is possible but not described by Ableton (see TECHNICAL_RISKS R3).
3. **Hybrid** (norrby): SDK first, Remote Script for what the SDK cannot reach (routing, transport,
   selection, undo, browser). This is the "multiple adapters" option, already shipping.
4. **Generic bridge + separate MCP server** (ableton-js → copilot-mcp, AbletonOSC → osc-mcp): the
   bridge exposes the Live API generically; the MCP server is a client. Cleanest separation; the
   bridge's maturity carries the project.

## Per-project notes

### ahujasid/ableton-mcp (upstream of this repo)
- **Architecture:** Python Remote Script (single file) opens TCP 9877; Python FastMCP server (stdio)
  connects to it. Commands are a long if/elif dispatcher; state-changing ones run on Live's main thread.
- **Operations:** ~40 tools upstream (session/track info, MIDI/audio tracks, clips, notes, browser,
  devices, parameters, arrangement duplication, locators) + dataset/telemetry tools.
- **Limitations found by us:** locators created at the wrong position (same-tick playhead), effect
  types misreported, browser search blind to Live's effect groups, no auth. (Fixed in our fork.)
- **Dependencies:** `mcp[cli]` 1.x, `supabase`. **Security:** loopback bind (recent), no auth;
  telemetry and opt-in dataset upload to the maintainer's Supabase (removed from our roadmap, D4).
- **Install:** `uvx ableton-mcp` + bundled installer for the Remote Script (macOS/Windows paths).
- **Reusability:** high; it is our base.

### ulm0/ableton-live-mcp
- **Architecture:** extension `activate()` starts an HTTP server (Node `http`) with the MCP SDK's
  `StreamableHTTPServerTransport`, stateless (new server per request). ~6,500-line `server.ts`.
- **Operations (from code and SDK types):** tracks, clips, notes, devices, parameters, mixer, scenes,
  warping, rendering; its own JSON "device presets" because the SDK has no browser.
- **Security:** loopback, DNS-rebinding Origin check, optional bearer token (digest stored).
- **Licensing concern:** the repository **vendors the Ableton SDK tarballs**
  (`vendor/ableton-extensions-sdk-1.0.0-beta.0.tgz`). The SDK license forbids distributing the SDK
  outside your application and treats beta material as confidential. We must not copy this practice.
- **Reusability:** design reference for the SDK adapter; low as code (single large file, young project).

### David-J-Shibley/ableton-mcp
- **Architecture:** fork of ahujasid with phase-numbered tool modules and Serum 2 parameter manifest;
  119 tools claimed.
- **Security:** binds **0.0.0.0** — any machine on the network can drive Live. Keeps upstream telemetry.
- **Useful:** `docs/FEATURE_GAP.md` records LOM limits (e.g. macro mappings read-only; `insert_device`
  12.3+). Low activity (two days of commits), no users. **Reusability:** reference only.

### idx3d/ableton-mcp-extension, norrby/live-mcp
- Both TypeScript extensions on the SDK with loopback HTTP; idx3d writes a bearer token to a 0600
  connection file, norrby supports an optional token that can be toggled at runtime. norrby documents its architecture well
  and adds the optional Python bridge for routing/transport/selection/undo/browser, and reads
  `.amxd` files to name Max for Live parameters. Very young (weeks), single maintainers.

### leolabs/ableton-js
- **The most mature bridge**: since 2019, v5.0.4 (2026-11), Live 11+. Python Remote Script exposes
  ~30 LOM namespaces (Song, Track, Clip, Device, Browser, **Envelope** — clip automation events,
  GroovePool, TuningSystem…); TypeScript client with typed objects and events/observers.
- **Security:** binds 127.0.0.1 by default; optional authentication (salted hash).
- **Reusability:** high as a bridge for a TypeScript server; for a Python server we would need to
  implement its wire protocol client ourselves (custom framing, not a published spec).

### ideoforms/AbletonOSC
- Mature (848 stars), Live 11+, OSC over UDP, broad LOM coverage, no browser module.
- **Security:** binds 0.0.0.0 by default (documented). UDP has no request/response reliability.
- **Reusability:** good for real-time control, weaker for reliable multi-step builds.

### valentijnh/livebridge-ableton-mcp
- Python Remote Script + Python MCP server; 127.0.0.1 with a random token in config — the same design
  we chose (D17). Claims all Live 12 editions and macOS + Windows. 168 tools claimed. Young.

### Pantani/ableton-mind
- TypeScript MCP server (Node 20+) + Python Remote Script speaking NDJSON JSON-RPC; "declarative music
  recipes" and a device knowledge base. Alpha. Shows the **TS server + Python bridge** split.

## What we take from this review
- Keep a Remote Script bridge: it is the universal path (versions, editions, browser).
- Adopt practices: loopback + token (livebridge, ableton-js), Origin checks if we ever expose HTTP
  (ulm0), a generic LOM access layer instead of one handler per feature (ableton-js, AbletonOSC).
- Treat the Extensions SDK as a second adapter for Live 12.4.5+ Suite, never as the only one.
- Do not vendor the Ableton SDK; do not bind 0.0.0.0.
