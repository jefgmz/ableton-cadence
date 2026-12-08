# Adapter architecture

Status: approved (D20). Implements D19 (multiple adapters, Remote Script first).

## 1. The port

The brief's example (`getConnectionStatus`, `getCapabilities`, `getSessionContext`,
`executeOperation`) is the right core but not sufficient for verified behaviour:

| Need (from research) | Why the 4-method interface falls short | Added |
|---|---|---|
| Verification by read-back (principle 3) | a full session snapshot (every track, device and parameter) is the heaviest call; re-reading it after each step does not scale (timing not yet measured) | `inspect(query)` — targeted reads |
| Device registry discovery | browser access is a capability of only one integration | `browse(query)` (optional capability) |
| One undo step per build on the SDK; fewer round trips | single-op execution cannot group | `execute_batch(ops)` |
| Cancellation | builds run tens of seconds | `cancel(token)` honoured at op boundaries |
| Live restarted / script reloaded | capabilities can change mid-session | `status()` carries a `session_epoch` |

```python
class DawAdapter(Protocol):
    """One integration method. Implementations: RemoteScriptAdapter (MVP), ExtensionsSdkAdapter
    (post-MVP), FakeAdapter (tests, dry runs)."""

    name: str                                                     # "ableton_remote_script"

    async def status(self) -> ConnectionStatus: ...               # connected?, daw info, session_epoch
    async def probe(self) -> AdapterCapabilities: ...             # feature probes; cached by the registry
    async def session(self, depth: Literal["structure", "devices", "full"] = "structure") -> SessionContext: ...
    async def inspect(self, query: InspectQuery) -> InspectResult: ...       # e.g. devices of track ref, notes of clip ref
    async def execute(self, op: Operation, ctx: ExecContext) -> OperationResult: ...
    async def execute_batch(self, ops: Sequence[Operation], ctx: ExecContext) -> list[OperationResult]: ...
    async def browse(self, query: BrowseQuery) -> list[BrowserItem]: ...     # raises CapabilityUnavailable if unsupported
    async def cancel(self, ctx: ExecContext) -> None: ...
```

Design rules
- **Typed operations, not command strings.** `Operation.op` is an `OperationId` from a closed
  catalogue (§3); args are validated per id. Adapters translate to their wire format.
- **Adapters report what Live did**, never what was asked. `OperationResult.actual` comes from the
  bridge's post-call read; the operation engine still verifies independently (OPERATION_MODEL §5).
- **No musical types** in adapter signatures.
- Async at the port (the MCP server is async); the Remote Script client runs blocking socket I/O in a
  worker thread with its own lock (as the current `AbletonConnection` does).

## 2. Implementations

```mermaid
flowchart LR
  ops[Operation engine] --> router[CapabilityRouter]
  router --> rs[RemoteScriptAdapter]
  router --> sdk[ExtensionsSdkAdapter<br/>post-MVP]
  router --> fake[FakeAdapter<br/>tests · dry run]
  rs -- "TCP 127.0.0.1:9877<br/>JSON + token" --> rsb[Remote Script in Live]
  sdk -- "HTTP 127.0.0.1<br/>bearer token" --> sdkb[Extension in Live]
```

### 2.1 RemoteScriptAdapter (MVP)
- **Wire**: one JSON request → one JSON response over TCP on loopback (*exists*), plus a `token`
  field (D17) and a `request_id`. Large payloads are fine (16 MiB cap, *exists*).
- **Handshake**: `get_script_info` returns script version, protocol version, capability list (*exists*)
  and — to add — Live version (`Application.get_major_version/minor/bugfix`), Python version, OS.
- **Bridge structure** (inside Live): keep domain commands where batching matters
  (`create_clip_with_notes`, `set_device_parameters`, `create_locators`); add a **generic LOM layer**
  with an allowlist (`get(path, props)`, `set(path, prop, value)`, `call(path, fn, args)`) so simple
  operations do not each need a handler (research R15). The allowlist blocks file-system-touching
  calls except the explicit audio import operation.
- **Threading**: state changes on Live's main thread (`schedule_message`), multi-tick work through
  deferred handlers (*exists*). Reads of large structures are chunked.
- **Python 3.7 compatible**; bundled copy kept byte-identical (*exists*, tested).

### 2.2 ExtensionsSdkAdapter (post-MVP, Live 12.4.5+ Suite)
- A thin TypeScript extension exposing the **same operation vocabulary** over loopback HTTP with a
  bearer token and Origin checks — not an MCP server inside Live (keeps one MCP server, avoids R3's
  dependence on long-lived MCP inside the host as the product's only path).
- Uses `withinTransaction` for `execute_batch` → a build is one undo step.
- Preferred by the router for: arrangement clip creation, named locators, device insert by name
  (12.3+ also available to the Remote Script), pre-FX audio render.
- Never vendors the SDK; built against the SDK fetched from Ableton (licence, research §6).

### 2.3 FakeAdapter
- In-memory model of a Live set that reproduces **verified** behaviours (playhead moves next tick,
  instruments inserted at chain front, read-only cue names on 11.3, normalized parameters).
- Used for unit/contract tests and to compute dry-run previews without touching Live.
- Each simulated behaviour cites its LIVE_API_NOTES entry; behaviour not verified is not simulated.

### 2.4 CapabilityRouter (composite)
- Chooses an adapter **per operation** from capability entries (`available` and verification status),
  preferring verified over documented, and the user's configured preference.
- A batch never spans adapters; the router splits batches at adapter boundaries and the operation
  engine treats each part as its own recovery unit.

## 3. Operation catalogue (initial)

Availability per integration comes from the [compatibility matrix](../research/COMPATIBILITY_MATRIX.md).
`V` = verified on Live 11.3.22 through the Remote Script.

| Group | OperationIds | RS | SDK |
|---|---|---|---|
| song | `song.set_tempo`, `song.set_time_signature`, `song.set_key` | V | tempo only |
| tracks | `track.create_midi`, `track.create_audio`, `track.delete`, `track.set_name`, `track.set_color`, `track.set_mix` (volume/pan/sends/mute/solo/arm) | V | partial (no color, append only) |
| returns | `return.create`, `return.delete`, `return.set_mix` | V (create) | ✗ create |
| scenes | `scene.create`, `scene.duplicate`, `scene.delete`, `scene.set` (name/tempo/color), `scene.fire` | V | partial |
| clips | `clip.create_midi_session`, `clip.create_midi_arrangement`, `clip.set` (name/loop/launch/muted/color), `clip.delete`, `clip.duplicate_to_arrangement` | V (session) / ❓ arrangement on 11 | ✓ both |
| notes | `notes.write`, `notes.read` | V | ✓ |
| devices | `device.load_from_browser`, `device.insert_native`, `device.delete`, `device.set_params` | V browser, insert 12.3+ | insert native, no browser |
| locators | `locator.create`, `locator.rename`, `locator.delete` | V create/delete, rename ✗ on 11.3 | ✓ |
| transport | `transport.play`, `transport.stop`, `transport.stop_clips` | V | ✗ |
| browser | `browser.search`, `browser.list` | V | ✗ |
| render | `audio.render_pre_fx` | ✗ | ✓ |

New operations require: a catalogue entry, a capability definition, a fake-adapter behaviour (only
if verified) and an expectation for verification.
