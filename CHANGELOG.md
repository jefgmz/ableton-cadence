# Changelog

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
