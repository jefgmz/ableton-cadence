# Operation model

Status: approved (D20). Implements principles 3–5, D7 (rollback), D15 (modes/approvals), D16 (substitution).

## 1. Lifecycle

```mermaid
stateDiagram-v2
  [*] --> Planned: ProductionPlan + SessionContext + capabilities
  Planned --> Previewed: resolve devices, check capabilities, compute substitutions
  Previewed --> AwaitingApproval: mode needs approval / destructive / "different" substitution
  Previewed --> Approved: autopilot within scope
  AwaitingApproval --> Approved: client sends plan_id (+ confirm for destructive)
  AwaitingApproval --> Expired: TTL passed or set changed (fingerprint)
  Approved --> Executing: fingerprint still matches
  Executing --> Verifying: all operations sent
  Executing --> Recovering: fatal error or cancellation
  Verifying --> Completed: every expectation met
  Verifying --> CompletedWithIssues: some expectations unmet (reported, not hidden)
  Recovering --> RolledBack: created objects removed
  Recovering --> RecoveryIncomplete: some objects could not be removed (listed)
  Completed --> [*]
  CompletedWithIssues --> [*]
  RolledBack --> [*]
  RecoveryIncomplete --> [*]
```

## 2. Building an ExecutionPlan

1. Read `SessionContext` (structure depth) and its `fingerprint`.
2. Translate the `ProductionPlan` into operations with dependencies (a clip depends on its track's
   creation; parameters depend on the device load). Placement never overwrites: tracks are appended,
   scenes start after the last used scene, existing matching returns are reused.
3. Resolve every `DeviceRequirement` through the device registry → `Substitution` entries with class
   `exact` / `equivalent` / `different` (D16).
4. Check each operation against capabilities; apply fallbacks or record `unmet`.
5. Classify impact per operation: `create`, `modify` (changes something that existed), `destructive`
   (deletes or replaces existing content).
6. Produce `preview` lines and an approval requirement.

## 3. Approval rules (D15)

| Mode | create | modify existing | destructive | "different" substitution |
|---|---|---|---|---|
| guided | approval + explanation | approval | approval + `confirm` | approval |
| copilot | approval | approval | approval + `confirm` | approval |
| autopilot | allowed if in scope | allowed if in scope | approval + `confirm` | allowed only if `substitute` in scope |

- Approval = calling the execute tool with the `plan_id` of an unexpired plan. Plans expire after a
  TTL (proposal: 10 min) or when the set's fingerprint changes.
- Honest limit: the server cannot prove a human approved; the client relays it. Tokens make
  approval explicit and impossible to skip by accident.

## 4. Execution

- Operations run in dependency order, batched per adapter when the adapter supports it.
- Before executing, the fingerprint is rechecked; if the set changed shape, the plan is re-previewed.
- Each operation records an entry in the **journal** (append-only JSONL in the user data directory):
  `plan_id, op_id, op, args summary, status, created_refs, timestamps`. No audio, no file contents.
- Progress notifications every operation (MCP progress on the request stream).
- **Cancellation** (MCP request cancel or client disconnect): stop at the next operation boundary,
  then recover according to mode (guided/copilot ask whether to keep partial results; autopilot rolls back).
- Retries only for idempotent reads and for transient transport errors on operations whose effect can
  be checked first (read before retry).

## 5. Verification

- Every operation carries an `Expectation` (e.g. "track at ref has name X and N devices; first device
  type instrument"; "clip has 44 notes, muted = true").
- After execution, the engine re-reads with `inspect` and compares; mismatches become
  `CompletedWithIssues` items with expected vs actual.
- A final structural check compares the new `SessionContext` with the plan (counts, names, order).
- Results distinguish **requested**, **reported by the bridge** and **verified by read-back**.

## 6. Recovery

- Compensation is built from `created_refs` in reverse order: delete clips, devices, tracks, scenes,
  returns **that this plan created**. Never delete or modify pre-existing objects to recover.
- Global `Song.undo` is never used (D7). On the SDK adapter, a batch inside `withinTransaction` also
  gives the user a single undo step.
- If a compensating operation fails, the result lists exactly what remains, with refs and names.
- Recovery results are journaled like any other operation.

## 7. Concurrency

- One executing plan per Live set at a time (server-side lock).
- The producer may keep working in Live: the fingerprint check and per-operation re-resolution of
  refs (by stable id or name + index) protect against acting on moved objects; ambiguity aborts the
  step and reports it rather than guessing.
