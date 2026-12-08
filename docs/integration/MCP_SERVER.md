# MCP server

Cadence is a plain MCP server over **stdio**, built with the official **Python** MCP SDK
(`mcp` 1.29; the project language is Python with strict typing, decisions D2/D14). It works with any MCP
client and makes no model calls. Full tool, resource and prompt list: [../api/MCP_REFERENCE.md](../api/MCP_REFERENCE.md)
(generated from the server).

## Result shape (every tool)

```json
{"success": true, "state": "completed", "operation_id": "plan_3f2a…", "message": "Done and verified in Live.",
 "data": {}, "warnings": [], "errors": [],
 "verification": {"status": "verified", "verified_operations": 3, "unverified_operations": 0}}
```

- `success` is true **only** when the requested thing happened (for changes: Live was changed and read back).
- `state`: `completed`, `completed_with_issues`, `awaiting_approval`, `rejected`, `failed`, `rolled_back`,
  `recovery_incomplete`, `unavailable`.
- A change waiting for approval is `success: false, state: "awaiting_approval"` with an `operation_id`.
- `errors[]`: `{code, category, message, detail, alternatives, changed_state}` — see ERROR_HANDLING.

## Changes, approval and modes

Every tool that changes Live (tracks, MIDI, song/arrangement, devices, `write_to` on generators, templates,
production plans) creates a plan. The **server** decides whether it runs now:

| Mode | Behaviour |
|---|---|
| `guided` | always returns the plan for approval; tools explain each step |
| `copilot` (default) | returns the plan; runs after `execute_production_plan(operation_id)` |
| `autopilot` | runs in one call, unless something is destructive or a sound substitution changes the character |

- The mode a tool asks for can only be **stricter** than the producer profile allows. Autopilot needs
  `"max_mode": "autopilot"` in the profile; a client cannot raise itself.
- Deletions and replacements always need `execute_production_plan(operation_id, confirm=true)`.
- A plan runs at most once, expires after 10 minutes, and is refused if the set changed since preview.
- `get_operation_status(operation_id)` reports pending / executed / journaled plans.
- `undo_last_operation(confirm=true)` undoes the last executed plan of the session (removes what it
  created; restores names, tempo, key and previous notes). It refuses if the set changed afterwards.

### Producer profile (optional)
`<user data dir>/profile.json` (macOS: `~/Library/Application Support/AbletonCreativeAssistant/profile.json`):

```json
{"level": "beginner", "mode": "copilot", "max_mode": "autopilot", "allow_substitutions_in_autopilot": false,
 "favourite_genres": ["reggae"], "plugins": ["Kontakt 7 Rack: Upright Bass"], "language": "es"}
```
Every field is optional; a missing or invalid file falls back to defaults (reported in warnings).
Readable as the `producer://profile` resource.

## What is not offered
`create_track_group` and `move_track` from the brief are **not exposed**: Live's API cannot create groups or
reorder tracks. `get_session_context` lists them with the reason. Generated musical material is labelled
`draft` until it has been reviewed by ear (D12).

## Clients

All configurations start the same stdio server; replace the path.

| Client | Configuration | Notes |
|---|---|---|
| Claude Desktop | `claude_desktop_config.json`: `{"mcpServers": {"AbletonCreativeAssistant": {"command": "uv", "args": ["run", "--directory", "/path/to/repo", "cadence"]}}}` | restart the app after changes |
| Claude Code | `claude mcp add cadence -- uv run --directory /path/to/repo cadence` | |
| Cursor | `~/.cursor/mcp.json` with the same `mcpServers` block as Claude Desktop | |
| VS Code (Copilot) | `.vscode/mcp.json`: `{"servers": {"aca": {"type": "stdio", "command": "uv", "args": ["run", "--directory", "/path/to/repo", "cadence"]}}}` | |
| Any MCP client | stdio command `uv run --directory /path/to/repo cadence` | |

Clients differ: some show **tools only** and ignore resources or prompts — every resource has an equivalent
tool (`get_session_context`, `list_templates`, `list_styles`…), and prompts are optional
shortcuts. Results are returned both as `structuredContent` and as JSON text.

**Verified so far:** the official MCP Python client over stdio (scripted, no model), Live 11.3.22 on macOS.
Not yet observed end-to-end in Claude Desktop, Claude Code, Cursor or VS Code (ROADMAP 1c client matrix).

## Testing
- `uv run --with pytest pytest -q` — includes `tests/test_mcp_server.py`: discovery, result shape, input
  validation, disconnected Live, unsupported and failed operations, confirmation, operation status, modes,
  undo (against the FakeAdapter).
- `ACA_LIVE_TESTS=1 uv run --with pytest pytest tests/live -v` — against real Live (dedicated test project).
