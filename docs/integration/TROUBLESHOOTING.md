# Troubleshooting

The step-by-step install guide with its own troubleshooting table is in [../guide/en/INSTALL.md](../guide/en/INSTALL.md) ([español](../guide/es/INSTALACION.md)); this page is the technical reference.

Start with `get_session_status`; it says what is wrong and what to do.

| Symptom | Cause | Fix |
|---|---|---|
| `connected: false`, "Could not connect" | Live closed, or the control surface is not selected | Open Live; Settings → Link, Tempo & MIDI → Control Surface → AbletonCreativeAssistant |
| `bridge.auth_failed` | Token missing or different on each side | `uv run cadence-install`, restart Live |
| `bridge_up_to_date: false` / `bridge.version_mismatch` | Live still runs an older script | Reinstall the script and **restart Live** (Live loads scripts at start) |
| AbletonCreativeAssistant not in the Control Surface list | Script not in the User Library's `Remote Scripts` | `cadence-install --list-targets`; check Live's User Library location in Settings → Library |
| Two control surfaces from this project | Old `AbletonMCP` folder still present | Re-run the installer (it moves it to backups) or remove that folder; select only AbletonCreativeAssistant |
| Locators "not placed: beyond the end of the Arrangement" | Live cannot move the playhead past the end of the Arrangement | Add content to the Arrangement first, or place locators earlier |
| Locators numbered 1, 2, 3 instead of section names | Live 11 cannot name locators through its API | Rename them by hand; names map is in the result |
| A sound came out as Drift / an empty Drum Rack | The preset is not in this Live's library (edition or packs) | The plan lists every substitution before building; choose another sound or install the pack |
| `session.changed` when approving a plan | The set changed between preview and approval | Preview again |
| `confirm.required` | The plan deletes or replaces content | Approve again with `confirm=true` once you agree |
| `device.insert_native` unavailable | Needs Live 12.3+ | Use `device.load` (browser) on Live 11 |
| Plugin shows only "Device On" | Live exposes plugin parameters only after Configure | Click Configure in the plugin's device header and move the parameters you need |
| Timeout on large builds | Live busy (big browser walks, heavy set) | Retry; check Live's Log.txt (`~/Library/Preferences/Ableton/Live <version>/Log.txt`) for "Creative Assistant" lines |

Logs: the server logs to stderr of your MCP client; the bridge logs into Live's `Log.txt`. The local
journal (`<data dir>/journal/*.jsonl`) lists every operation of every plan with its result.
