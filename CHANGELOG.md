# Changelog

## 0.3.0 — a bass that leads, vallenato, a smaller default (Dec 2026)

- **The default tool profile is now standard (34 tools)**, as the install guides already recommended. Pass
  `--profile full` or set `ACA_TOOL_PROFILE=full` to keep all 50 tools.
- **Vallenato**, and hybrids of two styles of one family ("un loop híbrido entre cumbia y vallenato").
- **A bass that leads**: "bajo protagonista" / "leading bass" turns a root-marking bass into a melodic line, brings
  it up in the mix and leaves out a competing lead; "bajo profundo" / "deep bass" keeps it between D1 and A2.
- **How much percussion**: "más percusión" adds a percussion track (hand drums, shaker, tambourine) when the style
  has none; "poca percusión" leaves only the kit.
- **Adding to a set that already has music** keeps its tempo and key, and labels the new tracks and scene with the
  style ("Steppers · Bass") when the plain names are taken.
- Drum and percussion tracks reach for a kit with sounds before an empty Drum Rack.
- **Clearer tool descriptions**: the idea tools say which step each one is (interpret → plan → build), the coach
  tools say when to use which, and every parameter of those tools is described in its schema.

## 0.2.1 — fixes (Dec 2026)

- **Cumbia and bachata keep their bass drum**: their drum track asked first for the Percussion Core Kit, which has
  no kick pad, so the bombo was left out. They now ask for the 808 Core Kit, and a test checks that no style's drum
  track asks first for a kit without a kick. Found building a cumbia loop in Live 11.3.22.

## 0.2.0 — one-click install (Dec 2026)

- **One-click install for Claude Desktop**: every release attaches `cadence-<version>.mcpb`, an MCP Bundle that
  Claude Desktop installs with a double-click, providing Python and the dependencies itself. It is also listed in
  the official MCP Registry next to the PyPI package.
- **`install_remote_script`**: set up Live from the chat ("Set up Cadence in Live"). It shows where the Remote
  Script goes and installs it only when you confirm; useful when there is no terminal. 50 tools (essentials 19,
  standard 34).
- An icon for the bundle and the registry; GitHub Discussions and first issues for contributors.

## 0.1.0 — first public beta (Nov 2026)

Verified on Ableton Live 11.3.22 Suite, macOS, with Claude Desktop and Claude Code.

- **Install from PyPI**: `uvx --from ableton-cadence cadence`; listed in the official MCP Registry as
  `io.github.jefgmz/ableton-cadence`.
- **Names**: the package is `ableton-cadence` and the commands are `cadence`, `cadence-install` and
  `cadence-companion`. The earlier names (`ableton-creative-assistant`, `aca-install-remote-script`,
  `aca-companion`) still work. The Live control surface keeps its name, AbletonCreativeAssistant.

- **Ideas to sessions**: describe an idea in English or Spanish; Cadence plans style, tempo, key, harmony,
  form and parts, shows the plan, and builds it in Live after approval. 18 style families, 40 subgenres,
  hybrids and your own styles.
- **Musical performance layer**: voice-led chords (no clusters, rootless over a bass), one swing shared by
  every part, 4-bar phrases that close like a player would, parts that interlock instead of doubling.
- **Latin and Caribbean styles**: salsa/son (clave, tumbao, montuno), cumbia, bolero, bachata, ska,
  rocksteady, reggae fusion.
- **Templates**: 10 genre templates (including cumbia and salsa/son) and 8 workflow templates that adapt to
  your level and your devices; save presets, import and export your own.
- **Parts that fit your song**: `generate_part` reads your set's key and each scene's chords, writes one clip
  per scene in a single plan, never over an existing clip, and maps drum voices to your kit's real pads.
- **Coach and Project Doctor**: read-only, evidence-labelled feedback and lessons; it reads the set, it
  doesn't hear it, and says so.
- **Listen, vary, arrange**: audition, clip variations with undo, filter sweeps and fades as clip envelopes,
  scenes into the Arrangement with locators.
- **Drums on any kit**: after a kit loads, its pads are read and each drum voice moves to the pad named for it,
  inside the same verified plan (a one drop on the Selectah Kit plays its rim on the snare).
- **Safety**: local-only, token-authenticated bridge; every change previewed, approved, read back and
  undoable. Remote Script 1.14.
- Companion app (beta) and optional audio analysis package (`packages/aca-audio`).

Built on [ahujasid/ableton-mcp](https://github.com/ahujasid/ableton-mcp) (MIT).
