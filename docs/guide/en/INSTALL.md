# Installing Cadence

Cadence is a music production assistant for Ableton Live. It runs as an MCP server that Claude
(Claude Desktop or Claude Code) talks to, plus a small Remote Script that runs inside Live.

```
Claude ──MCP──▶ Cadence server (Python, on your computer) ──local socket──▶ Remote Script inside Live
```

Everything stays on your machine. The server makes no AI calls of its own and collects no data.

*Versión en español: [../es/INSTALACION.md](../es/INSTALACION.md)*

## What you need

| | |
|---|---|
| Ableton Live | 11 or 12. Verified on **Live 11.3.22 Suite, macOS**. Live 12 and Windows are expected to work but are not verified yet |
| Claude | Claude Desktop, or Claude Code |
| uv | Only for the command-line install (not for the one-click bundle): [docs.astral.sh/uv](https://docs.astral.sh/uv/). On macOS: `curl -LsSf https://astral.sh/uv/install.sh \| sh` |

You don't need a specific Live edition, plugin or sound pack. Cadence uses the native devices
your edition has and tells you when it has to substitute a sound.

## Quickest: one click in Claude Desktop

1. Download `cadence-<version>.mcpb` from the [latest release](https://github.com/jefgmz/ableton-cadence/releases/latest).
2. Open it (double-click, or drag it onto Claude Desktop) and choose **Install**. Claude Desktop provides Python
   and the dependencies itself. You can pick the tool set (standard is recommended).
3. In a chat, ask: *"Set up Cadence in Live."* Claude shows where the Remote Script will go and installs it when
   you agree (the `install_remote_script` tool).
4. **Quit Live completely and open it again**, then in **Settings → Link, Tempo & MIDI → Control Surface** choose
   **AbletonCreativeAssistant** (Input and Output: None).
5. Ask: *"What do I have open in Live?"*

That's all. The rest of this page is the command-line install (Claude Code, other setups, development).

## 1. Check that it runs

```bash
uvx --from ableton-cadence cadence --version
```

The first run downloads Cadence from PyPI into uv's cache, which can take a minute. To try the latest unreleased
code instead, replace `--from ableton-cadence` with `--from git+https://github.com/jefgmz/ableton-cadence` in
every command on this page.

## 2. Put the Remote Script into Live

```bash
uvx --from ableton-cadence cadence-install
```

This copies the script into your User Library's `Remote Scripts` folder, found from Live's
preferences. If an older copy is there, it is backed up as `__init__.py.bak` first.

Then:

1. **Quit Live completely and open it again.** Live only loads a new or updated script on start.
   Switching the control surface off and on is not enough.
2. In Live, open **Settings → Link, Tempo & MIDI**. Under **Control Surface**, choose
   **AbletonCreativeAssistant**, with Input and Output set to **None**.

## 3. Connect Claude

### Claude Desktop

Open the configuration from **Claude → Settings → Developer → Edit Config**. The file is
`~/Library/Application Support/Claude/claude_desktop_config.json` on macOS and
`%APPDATA%\Claude\claude_desktop_config.json` on Windows. Add Cadence under `mcpServers`:

```json
{
  "mcpServers": {
    "Cadence": {
      "command": "uvx",
      "args": ["--from", "ableton-cadence", "cadence", "--profile", "standard"]
    }
  }
}
```

- Claude Desktop starts servers with a reduced PATH. If it can't find `uvx`, put the full path
  in `command`; `which uvx` shows it (often `~/.local/bin/uvx`).
- **If you had the original `AbletonMCP` (`uvx ableton-mcp`) configured, remove it.** It can't
  talk to this Remote Script, and both servers would use the same port.
- Quit Claude Desktop (Cmd+Q) and open it again.

### Claude Code

```bash
claude mcp add cadence -- uvx --from ableton-cadence cadence --profile standard
```

The Code tab of the Claude desktop app uses the servers configured in Claude Desktop.

## 4. Verify

```bash
uvx --from ableton-cadence cadence --check
```

The output shows:
- the version;
- the tool profile;
- the data folder;
- the Remote Script found in your User Library;
- whether Live answers, and which Remote Script version Live is actually running.

In Claude, ask: *"What do I have open in Live, and what can this setup do?"*

## Tool profiles

Cadence offers 50 tools. Some clients work better with fewer, so there are three profiles:

| Profile | Tools | For |
|---|---|---|
| `essentials` | 19 | Setting up, starting tracks, listening, arranging, getting help, approving and undoing |
| `standard` | 34 | Adds editing, devices, automation and explanations (recommended) |
| `full` | 50 | Everything, including templates you save, import and export |

Choose one with `--profile`, with the `ACA_TOOL_PROFILE` environment variable, or with
`"tool_profile"` in your producer profile. The default is `standard`; use `full` for all 50 tools. Everything else you can set (modes, preferred
sounds, folders, environment variables) is in [CONFIGURATION.md](CONFIGURATION.md).

## Optional extras

- **Audio analysis**: loudness in LUFS and the spectrum of an exported WAV. Add
  `--with "aca-audio @ git+https://github.com/jefgmz/ableton-cadence#subdirectory=packages/aca-audio"`
  after `uvx`. Without it, Cadence says plainly that it can't analyse audio.
- **Companion app (beta)**: a local window for setup, templates and your studio profile.
  Start it with `uvx --from ableton-cadence cadence-companion`.

## From a clone (for development)

```bash
git clone https://github.com/jefgmz/ableton-cadence.git
cd ableton-cadence
uv sync
uv run cadence-install
uv run cadence --check
./scripts/check.sh            # tests, types, layer rules
```

In Claude Desktop, use `"command": "uv"` and
`"args": ["run", "--directory", "/path/to/ableton-cadence", "cadence"]`.

## Updating

```bash
uvx --refresh --from ableton-cadence cadence-install
```

Then restart Live, and restart Claude Desktop (Cmd+Q). If `--check` or `get_session_status` says
the versions don't match, it also says which side to restart.

## Uninstalling

1. Remove the `Cadence` entry from your Claude configuration.
2. In Live, set the control surface to None, then delete
   `User Library/Remote Scripts/AbletonCreativeAssistant`.
3. Delete the data folder if you want: `~/Library/Application Support/AbletonCreativeAssistant` on
   macOS, `%APPDATA%\AbletonCreativeAssistant` on Windows.

## Troubleshooting

| What you see | What to do |
|---|---|
| "Ableton Live is not reachable" | Open Live, check the control surface (step 2), and restart Live after installing |
| "Bridge token missing or wrong" | Run `cadence-install` again and restart Live |
| `--check` says Live runs an older Remote Script | Restart Live (a control surface toggle doesn't reload it) |
| It says the Remote Script is newer than the server | Restart Claude Desktop so it loads the updated server |
| Claude shows tools such as `submit_intent` or `load_drum_kit` | That's the original `AbletonMCP` package: remove it from the config |
| A sound you asked for is replaced | The plan shows the substitution before anything is built; it's a sound this Live doesn't have, so choose another one or approve the native one |
| `uvx` says git is not found | Install git (`xcode-select --install` on macOS, [git-scm.com](https://git-scm.com/) on Windows) |

Next: [USAGE.md](USAGE.md) · [CONFIGURATION.md](CONFIGURATION.md).
