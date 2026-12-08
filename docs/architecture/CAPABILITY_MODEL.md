# Capability model

Status: approved (D20). Implements brief §5 and D9: detect, never assume; communicate what is unsupported.

## 1. Three sources, one answer

```mermaid
flowchart LR
  static["Static definitions<br/>data/capabilities/*.json<br/>(documented / claimed)"] --> merge
  probes["Adapter probes at connect<br/>(present / absent)"] --> merge
  verified["Verification log<br/>data/capabilities/verified.json<br/>(from live test runs)"] --> merge
  merge["Capability registry"] --> answer["CapabilityEntry per operation"]
```

1. **Static definitions** (versioned with the code): for each `OperationId` and integration —
   documented version range, platforms, requirements (`suite`, `browser`, `extensions_beta`),
   known limitations, source (LOM page, SDK types, our notes).
2. **Probes** (runtime): the adapter checks what *this* Live actually exposes — e.g. `hasattr(Track,
   "insert_device")`, `hasattr(ClipSlot, "create_audio_clip")`, browser roots present, whether
   `CuePoint.name` accepts writes (probed on a scratch cue only when the user creates locators —
   never by modifying the set unasked). Probes beat static ranges: if a documented function is missing,
   it is unavailable.
3. **Verification log**: results of `tests/live` runs, keyed `live-<version>/<os>-<arch>`, giving
   each entry `verification = verified` with where it was verified.

Merge rule: `available = probe_present (or static, if the operation cannot be probed safely)`;
`verification = verified if logged for this DAW version/OS, else documented / claimed / unverified`.

## 2. Entry fields (brief §3)

| Field | Meaning |
|---|---|
| `op` | operation identifier (`clip.create_midi_arrangement`) |
| `available` | usable right now on this connection |
| `integration` | `remote_script`, `extensions_sdk` or `none` |
| `daw_versions` | version range where it exists (from docs or probes) |
| `platforms` | `macos`, `windows` |
| `requires` | optional features: `suite`, `browser`, `max_for_live`, `extensions_beta` |
| `limitations` | e.g. "names are read-only on Live 11.3", "native devices only" |
| `verification` | `verified` / `documented` / `claimed` / `unverified` |
| `verified_on` | list of `live-11.3.22/macos-arm64` style keys |

## 3. Edition and content

Editions cannot be read from the API. The registry records an **edition hint** with a confidence,
inferred from content probes (e.g. presence of Suite-only devices in the browser). It is never used
to block an operation — only to choose fallbacks and explain them.

## 4. How capabilities are used

- **Planning**: the operation engine checks every operation of an `ExecutionPlan` before preview. An
  unavailable operation gets a documented **fallback strategy** or becomes an `unmet` item:

  | Operation | Fallback | Result communicated |
  |---|---|---|
  | `locator.rename` unavailable | create unnamed, report mapping | "Live 11 cannot name locators; 1 = Intro…" |
  | `clip.create_midi_arrangement` unavailable | session clip + `clip.duplicate_to_arrangement` | noted in preview |
  | `device.insert_native` unavailable | `device.load_from_browser` | none (equivalent) |
  | `browser.search` unavailable (SDK only) | native insert by name; presets unavailable | substitution list (D16) |
  | `audio.render_pre_fx` unavailable | analysis limited to structure/levels | stated in report |

- **Creative engine** reads capabilities only to avoid planning what cannot exist (e.g. no
  arrangement-first plan when arrangement clips cannot be created) — it never calls adapters.
- **MCP**: `get_capabilities` tool and `aca://capabilities` resource; unsupported requests return a
  structured `CapabilityUnavailable` error with the reason and alternatives (ERROR_HANDLING).

## 5. Lifetime

Probed on first connection and whenever `status().session_epoch` changes (Live restarted, script
reloaded, version changed). Cached in memory only; the verification log is the only persisted part.
