# Architecture decisions

Status: **approved by the owner (Nov 2026, D20).** Architecture-level records (A-numbers). Product and
project decisions stay in [../DECISIONS.md](../DECISIONS.md) (D-numbers); these build on D1–D19.

| # | Decision | Alternatives considered | Trade-off |
|---|---|---|---|
| A1 | **Contracts as pydantic v2 models**, generating MCP JSON Schemas | dataclasses + hand validation; TypedDict | pydantic is already a dependency of the MCP SDK; one definition gives validation, schemas and docs; costs some runtime overhead (irrelevant at our scale) |
| A2 | **One Python distribution with enforced internal boundaries** (`aca.*` subpackages + import-linter); separate units only where runtimes differ (`bridges/remote_script`, `bridges/extensions_sdk`) | nine packages as in the brief | fewer release artefacts and simpler installs; boundaries are checked in CI instead of by packaging; split later when a second consumer exists |
| A3 | **`DawAdapter` port with `inspect`, `browse`, `execute_batch`, `cancel`** beyond the brief's 4 methods | the 4-method example | slightly larger interface, but each method maps to a verified need (read-back, discovery, transactions, cancellation) |
| A4 | **Closed catalogue of typed `OperationId`s** instead of free command strings | pass-through commands | adding an operation needs a catalogue entry, capability, expectation and fake behaviour — slower to add, much safer to verify |
| A5 | **Capabilities = static definitions + runtime probes + verification log** | version tables only; probes only | version tables lie across editions/builds; probes alone cannot say "verified"; the merge needs three sources but answers both "available" and "trustworthy" |
| A6 | **Language understanding stays in the MCP client**; server gets structured `CreativeIntent`; deterministic lexicon fallback; optional `ReasoningProvider` port later | server-side LLM calls; MCP Sampling | model-agnostic and testable (D11); relies on the client's model to fill intents well — mitigated by rich tool schemas and the lexicon fallback. Sampling is deprecated in MCP 2026-07-28 |
| A7 | **Approval through server-minted `plan_id` + `confirm` for destructive ops**, with TTL and set fingerprint | trust the client entirely; per-tool flags | one extra round trip in guided/copilot; prevents accidental execution and stale plans; cannot prove a human approved (stated) |
| A8 | **Recovery by compensating operations from a local journal**; never global undo | Live's `undo()`; snapshots | precise and safe; requires every create operation to return a ref; the SDK path additionally groups a build into one undo step |
| A9 | **SDK adapter is a thin bridge speaking our operation vocabulary**, not a second MCP server inside Live | adopt the ulm0/norrby model (MCP server in the Extension Host) | keeps one MCP server and one set of tools; avoids making the long-lived-MCP-in-host pattern (R3) a product dependency; costs a small HTTP protocol of our own |
| A10 | **Generic allowlisted LOM layer in the Remote Script** alongside domain batch commands | a handler per feature (today); fully generic RPC | fewer custom handlers and smaller script growth; allowlist keeps it safe; domain commands remain where batching or multi-tick logic is needed |
| A11 | **FakeAdapter simulates only verified behaviour** | rich simulated Live | tests stay truthful; unverified features need live tests before they get fake behaviour |
| A12 | **stdio first; Python SDK 2.x migration gated by a client matrix test** | migrate now; offer HTTP now | maximum client compatibility today; we carry 1.x for a while (it still gets security fixes) |
| A13 | **Device registry has four sources**: native catalogue (data, per version/edition), browser discovery (adapter), user-declared devices (profile), live probes of loaded devices; resolution yields candidates with `exact/equivalent/different` class | browser discovery only | works without browser access (SDK path) and for plugins that cannot be discovered; the native catalogue must be curated and kept current |
| A14 | **Profile is optional local JSON** read at request time; defaults when absent | account/cloud profile | local-first and private; no sync across machines until a companion app exists |
| A15 | **Rename to `aca` and migrate install paths once** (Python package, Remote Script folder, user dirs), with an installer migration | keep upstream names (`MCP_Server`, `AbletonMCP`, `~/.ableton-mcp`) | one breaking change for current installs (only the owner today); clear identity afterwards |

## Device resolution (A13) in brief

```mermaid
flowchart TB
  req["DeviceRequirement<br/>role, kind, character, preferred, acceptable_classes"] --> cand
  cand["candidates = profile sound_map / declared devices<br/>+ preferred names<br/>+ native catalogue matches by class/character"] --> check
  check{"available here?<br/>browser search · insert_native capability · declared"} -->|first available| classify
  classify["class: exact (preferred[0]) · equivalent (author-listed) · different (other class or native floor)"] --> sub["Substitution in ExecutionPlan"]
  check -->|none| err["device.not_found + native alternatives"]
```

## Risks of this architecture

| Risk | Mitigation |
|---|---|
| Over-design for the MVP (many layers for a small team) | build layers as thin modules first; the MVP path is guided session + idea generation only; no companion app, no SDK adapter, no reasoning port in the MVP |
| The client's model fills `CreativeIntent` poorly | rich schemas with enums and examples, lexicon fallback, dry-run preview shown to the producer before anything is built |
| Typed operation catalogue slows feature work | generic LOM layer for simple get/set; catalogue entries are small |
| Capability probes that need to write (e.g. locator naming) | only probe writes on objects the plan itself creates, never on existing content |
| Refactor of current code breaks the working flow | behaviour-preserving moves with tests green at each step; live smoke test after the move |
| Two adapters drift apart | shared operation catalogue and the same contract tests run against both (and the fake) |

## Questions raised at approval (resolved)

1. Single distribution with enforced boundaries (A2) — **approved**.
2. Rename to `aca`, product package `ableton-creative-assistant`, with install migration (A15) — **approved**.
3. Live 12 machine for verification (D18) — **open**.
4. Journal retention 30 days, local — **approved** (proposal default).

## Amendments during implementation

| # | Decision | Why |
|---|---|---|
| A16 | **`DawAdapter` is synchronous for now** (ADAPTER_ARCHITECTURE §1 said async) | the only transport is a blocking local socket and the MCP tools are synchronous; async adds machinery with no benefit yet. Revisit when an adapter needs concurrency (e.g. the SDK bridge). |
