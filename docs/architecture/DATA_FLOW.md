# Data flow

Status: approved (D20). How requests move through the layers in the main workflows.

## 1. Quick Start (brief §12 success sentence)

"I want to create a melodic house track with an atmospheric intro, a strong groove and an emotional breakdown."

```mermaid
sequenceDiagram
  autonumber
  participant U as Producer
  participant C as MCP client + model
  participant M as MCP layer
  participant CE as Creative engine
  participant R as Device registry
  participant OE as Operation engine
  participant A as DawAdapter
  participant L as Ableton Live
  U->>C: request in natural language
  C->>M: plan_session(intent: CreativeIntent)
  Note over C,M: the client's model fills genre=house, modifiers=[melodic],<br/>sections=[Intro: atmospheric, Groove: strong, Breakdown: emotional]
  M->>M: validate CreativeIntent, load ProducerProfile (optional)
  M->>CE: build plan
  CE->>CE: genre guide + modifiers + section intents → ProductionPlan (theory, MIDI, templates)
  CE-->>M: ProductionPlan (+ explanations, unmet)
  M->>OE: preview(plan)
  OE->>A: session(structure) + capabilities
  A->>L: read
  OE->>R: resolve DeviceRequirements
  R->>A: browse / probe (if supported)
  OE-->>M: ExecutionPlan (plan_id, preview, substitutions, approval needed)
  M-->>C: structured preview
  C->>U: explains the plan, asks approval (guided/copilot)
  U->>C: approve
  C->>M: execute(plan_id)
  M->>OE: execute
  loop each operation (batched per adapter)
    OE->>A: execute(op)
    A->>L: Live API calls
    A-->>OE: OperationResult (actual)
  end
  OE->>A: inspect(...) read-back
  OE-->>M: results: verified / issues / created refs
  M-->>C: structured result + next steps (by level)
  C->>U: what was built, what to do next
```

What travels where:
- **Client → MCP**: `CreativeIntent` (structured). Free text is optional context.
- **Creative engine → MCP**: `ProductionPlan` — musical only (sections, roles, patterns, device
  requirements, explanations).
- **Operation engine ↔ adapter**: `Operation` / `OperationResult` — DAW only.
- **MCP → client**: preview, results and explanations as `structuredContent` plus a short text summary.

## 2. Guided start

The genre guides were retired in D26. A guided start is now a template (`preview_template` →
`build_template` → `execute_production_plan`) or an idea (`plan_from_idea` → `build_from_idea`), both
following the flow above.

## 3. Idea Generator

```mermaid
sequenceDiagram
  participant C as Client
  participant M as MCP layer
  participant CE as Creative engine
  participant OE as Operation engine
  participant A as Adapter
  C->>M: generate_idea(role=bass, target: clip slot or "new slot", variations=3)
  M->>OE: session context (key, progression from existing clips, tempo)
  M->>CE: idea request + context
  CE-->>M: MidiPattern × 3 (review status, explanation)
  M->>OE: preview: write to NEW slots only
  OE-->>C: preview (no overwrite) → approval by mode → execute → verify
```

## 4. Project Doctor (read-only)

`analyze_project()` → `adapter.session(full)` → analysis rules (organization, gain staging from
faders, device chains, MIDI ranges/density, structure) → report with findings and suggested
`ExecutionPlan`s. Nothing executes until the producer picks a suggestion, which then follows the
normal approval flow. Audio content is not analysed (not available through the API; R11).

## 5. Data at rest

| Data | Where | Format | Notes |
|---|---|---|---|
| Genre guides, templates, patterns, arrangements, device catalogue, capability definitions | `data/` in the package | JSON + JSON Schema | versioned, reviewed (D12) |
| Producer profile | user config dir | JSON | optional, local only |
| User templates | user data dir (`templates/`) | JSON | exists (`<user data dir>/templates`) |
| Operation journal | user data dir (`journal/`) | JSONL, rotated | local; no audio or file contents |
| Socket token | user config dir + next to Remote Script | text, owner-only permissions | D17 |
| Verification log | `data/capabilities/verified.json` (repo) | JSON | from live test runs |

Nothing is sent to any server by the assistant (no telemetry, D4). What the MCP client sends to its
model provider is outside the assistant's control and is stated in the docs.
