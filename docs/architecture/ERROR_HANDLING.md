# Error handling

Status: approved (D20). Every failure is structured, attributable to a layer, and honest about what changed.

## 1. Error shape

```python
class ErrorInfo(Contract):
    code: ErrorCode                    # stable identifier, e.g. "capability.unavailable"
    category: Literal["validation", "capability", "connection", "daw", "verification",
                      "conflict", "approval", "internal"]
    message: str                       # for the producer, plain language
    detail: dict[str, Any] = {}        # for the assistant/client: ids, expected vs actual
    retryable: bool = False
    alternatives: list[str] = []       # what can be done instead
    changed_state: Literal["none", "partial", "unknown"] = "none"
```

`changed_state` is mandatory on DAW errors: the producer must know whether their set changed.

## 2. Catalogue (initial)

| Code | Category | When | Retryable | Typical alternatives |
|---|---|---|---|---|
| `input.invalid` | validation | contract violation (range, unknown field) | no | corrected field list |
| `intent.unresolvable` | validation | genre/style unknown and no close match | no | closest genres |
| `capability.unavailable` | capability | operation not available on this setup | no | fallback or manual step |
| `device.not_found` | capability | no candidate resolves | no | native alternatives (D10) |
| `substitution.needs_approval` | approval | a "different" substitution in guided/copilot | no | approve / choose another |
| `approval.required` | approval | execute without valid `plan_id` | no | preview first |
| `approval.expired` | approval | TTL passed | no | re-preview |
| `confirm.required` | approval | destructive operation without `confirm` | no | — |
| `session.changed` | conflict | fingerprint mismatch before/while executing | no | re-preview |
| `bridge.unreachable` | connection | Remote Script not loaded / Live closed | yes | install/enable script, open Live |
| `bridge.auth_failed` | connection | wrong or missing token | no | re-run installer |
| `bridge.version_mismatch` | connection | script and server versions differ | no | reinstall script, restart Live |
| `bridge.timeout` | connection | no response within the command budget | yes (after read-back) | — |
| `daw.rejected` | daw | Live raised (index out of range, frozen track…) | no | detail from Live |
| `verification.mismatch` | verification | read-back differs from expectation | no | listed differences |
| `recovery.incomplete` | daw | compensation failed | no | objects left, by name |
| `internal.bug` | internal | invariant broken | no | report with journal id |

## 3. Rules

1. **Validate early**: MCP layer rejects bad input before any planning; nothing reaches Live.
2. **Never report success on an unverified write**: a bridge "success" without read-back is
   `verified: null`, and the summary says "not verified".
3. **Partial results are first-class**: plan results list each operation's status; a failed plan
   still reports what was created and whether it was rolled back.
4. **Timeouts are ambiguous**: after a timeout, read back before retrying or reporting — the
   operation may have happened (`changed_state: unknown` until checked).
5. **Errors at the right level**: adapters translate Live exceptions into `daw.rejected` with the
   Live message in `detail`; the engine never leaks Python tracebacks to the client (they go to the log).
6. **MCP mapping**: tool-level failures return a result with `isError: true` and `ErrorInfo` in
   `structuredContent`, so the model can recover; protocol-level problems (unknown tool, malformed
   request) use JSON-RPC errors. (Python SDK 2.x maps raised `MCPError` to JSON-RPC errors — use it only
   for protocol-level cases.)
7. **Messages by level**: `message` is plain language; beginners get the next step ("Open Live, then
   Settings → Link/Tempo/MIDI → Control Surface → AbletonMCP"), experienced users get it short.
8. **Logging**: every error logged once, with `plan_id`/`op_id`, without note data or tokens.

## 4. Remote Script side

- Handlers raise; the dispatcher returns `{"status": "error", "message", "code"}` (code to add).
- Main-thread tasks never let exceptions escape into Live; they are caught and returned (exists).
- Deferred (multi-tick) handlers always call `finish`, including on error (exists), and the server
  side has its own timeout above the script's.
