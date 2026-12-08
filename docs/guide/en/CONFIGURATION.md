# Configuring Cadence

Cadence works without any configuration. Everything on this page is optional: use it to choose how much
Claude may do without asking, which sounds to prefer, how many tools to offer, and where files live.

*Versión en español: [../es/CONFIGURACION.md](../es/CONFIGURACION.md)*

## Where Cadence keeps its files

| OS | Data folder |
|---|---|
| macOS | `~/Library/Application Support/AbletonCreativeAssistant` |
| Windows | `%APPDATA%\AbletonCreativeAssistant` |
| Linux | `~/.local/share/AbletonCreativeAssistant` |

`cadence --check` prints the folder in use. Inside it:

| Path | What it is |
|---|---|
| `profile.json` | Your producer profile (below) |
| `templates/` | Templates you saved or imported, and template presets |
| `styles/`, `patterns/` | Your own styles and MIDI patterns (same formats as the built-in ones) |
| `exports/` | MIDI files and templates you exported |
| `journal/` | The local log of what each plan did (kept 30 days; used for status and undo) |
| `bridge_token` | The secret shared with the Remote Script (owner-only permissions) |

The folder name is the project's earlier technical name; it is kept so existing installs keep their data.

## Producer profile (`profile.json`)

Create the file in the data folder (or fill in **My Studio** in the companion app). Every field is optional:

```json
{
  "level": "intermediate",
  "mode": "copilot",
  "max_mode": "copilot",
  "tool_profile": "standard",
  "favourite_genres": ["reggae", "latin"],
  "sound_map": {
    "bass": ["Upright Bass", "Skanker Bass"],
    "Organ": ["Organ Soft"],
    "drum_kit": ["Selectah Kit"]
  },
  "plugins": ["Serum"],
  "language": "es"
}
```

| Field | Values | What it changes |
|---|---|---|
| `level` | `beginner`, `intermediate`, `advanced` | How much is explained, and how complete templates are |
| `mode` | `guided`, `copilot`, `autopilot` | When Claude asks before changing your set (default `copilot`: show the plan, then ask) |
| `max_mode` | same | The ceiling the server enforces. **`autopilot` is only possible if you set it here** |
| `allow_substitutions_in_autopilot` | `true` / `false` | In autopilot, whether a plan may load a different-sounding device without asking (default `false`) |
| `tool_profile` | `essentials`, `standard`, `full` | How many tools Claude sees (below) |
| `sound_map` | role, track name or device function → device names | Your preferred sounds, tried first by templates. Keys can be a role (`bass`, `chords`, `keys`, `pad`, `lead`, `drums`), a template track name (`Organ`) or a function (`drum_kit`, `synth_bass`, `organ`) |
| `favourite_genres`, `workflows`, `equipment`, `plugins` | lists of text | Context for suggestions; plugins are never required |
| `language` | e.g. `es`, `en` | The language you prefer answers in |

Deleting or replacing content always asks for confirmation, in every mode and whatever the profile says.

## Tool profiles

| Profile | Tools | For |
|---|---|---|
| `essentials` | 18 | Starting tracks, listening, arranging, getting help, approving and undoing |
| `standard` | 33 | Adds editing, devices, automation and explanations (recommended) |
| `full` | 49 | Everything, including saving, importing and exporting templates |

Choose with `cadence --profile standard` in your MCP client's configuration, the `ACA_TOOL_PROFILE`
environment variable, or `tool_profile` in the profile, in that order of precedence. Default: `full`.

## Environment variables

Set them in your MCP client's server entry (`"env": {...}` in Claude Desktop's configuration) or your shell.

| Variable | Default | What it does |
|---|---|---|
| `ACA_TOOL_PROFILE` | `full` | Tool profile (see above) |
| `ACA_DATA_DIR` | per OS (above) | Use another data folder |
| `ACA_TEMPLATES_DIR` | `<data>/templates` | Use another folder for your templates |
| `ACA_LIVE_HOST` | `127.0.0.1` | Where Live is. Inside Live it also widens what the Remote Script listens on: only for two machines on a network you trust |
| `ACA_LIVE_PORT` | `9877` | The port the server connects to (the Remote Script listens on 9877) |
| `ACA_BRIDGE_TOKEN` | from `bridge_token` | Overrides the shared secret (tests, unusual setups) |
| `ACA_SKIP_SCRIPT_INSTALL` | unset | `1` makes `cadence-install` skip copying the script |
| `ACA_COMPANION_TOKEN` | random per launch | Fixed key for the companion app (previews, tests) |

Example Claude Desktop entry with a smaller tool set:

```json
"Cadence": {
  "command": "uvx",
  "args": ["--from", "git+https://github.com/jefgmz/ableton-cadence", "cadence"],
  "env": {"ACA_TOOL_PROFILE": "essentials"}
}
```

## Installer options

`cadence-install` finds Live's User Library from Live's preferences. Options:

```bash
cadence-install --help
cadence-install --rotate-token      # new bridge secret (then restart Live)
```

## Your own styles, patterns and templates

- **Styles**: a JSON file in `<data>/styles/` can extend a built-in style with `"base": "reggae"` and override
  only what differs. `list_styles` reports files that don't validate.
- **Patterns**: JSON files in `<data>/patterns/` in the format of `src/aca/data/patterns/` (drum step grids,
  or chord-relative events). They appear in `generate_part`.
- **Templates**: `save_template` (from Claude) or the companion's template browser; `import_template` and
  `export_template` to share them as `.json`.

The formats are documented in [CREATIVE_ENGINE.md](../../CREATIVE_ENGINE.md) and
[TEMPLATE_BUILDER.md](../../TEMPLATE_BUILDER.md).

## Companion app settings

The companion (`cadence-companion`) has a Settings page for the connection to Live (host, port, timeout),
confirmations, logging and interface level, stored in the data folder. It uses the same profile and the same
approval rules as Claude.
