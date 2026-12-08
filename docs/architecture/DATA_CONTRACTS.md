# Data contracts

Status: approved (D20). Contracts are **pydantic v2 models** in `aca/contracts/` (pydantic already ships with
the MCP SDK — no new dependency). They validate every boundary (MCP input, data files, adapter
results) and generate the JSON Schemas used as MCP `inputSchema` / `outputSchema`.

Conventions
- Time in **beats** (quarter notes) unless a field says bars; bars are derived from the meter.
- Pitch: MIDI 0–127. Velocity: 1–127. Pan: −1..1. Levels: 0..1 normalized fader (0.85 ≈ 0 dB).
- Every model has `schema_version`. Unknown fields are rejected at the MCP boundary (`extra="forbid"`).
- IDs are server-minted strings (`plan_…`, `op_…`); never Live indices across calls (indices move).
- All `ProducerProfile` fields are optional.

Two families, joined only by the operation engine:

```mermaid
flowchart LR
  subgraph musical["Musical (no DAW knowledge)"]
    CI[CreativeIntent] --> PP[ProductionPlan]
    PP --> TD[TrackDefinition] --> MP[MidiPattern]
    PP --> AS[ArrangementSection]
    TD --> DR[DeviceRequirement]
  end
  subgraph daw["DAW execution"]
    SC[SessionContext]
    AC[AdapterCapabilities]
    EP[ExecutionPlan] --> OR[OperationResult]
  end
  PP -- "operation engine + SessionContext + AdapterCapabilities" --> EP
```

## Musical contracts

```python
class CreativeIntent(Contract):
    """What the producer wants, already structured (by the client's model or the lexicon parser)."""
    text: str | None = None                       # original words, for explanations only
    genre: str | None = None                      # "house", "reggae"; free text allowed
    style_modifiers: list[str] = []               # "melodic", "relaxed", "fusion:jazz"
    tempo_bpm: float | None = None                # 40..220
    key: KeySpec | None = None                    # {root: "A", scale: "minor"}
    time_signature: tuple[int, int] | None = None
    mood: list[str] = []                          # "emotional", "dark", "uplifting"
    energy: Literal["low", "medium", "high"] | None = None
    sections: list[SectionIntent] = []            # [{name: "Intro", character: ["atmospheric"]}, …]
    roles: list[RoleIntent] = []                  # requested/forbidden parts: {role: "bass", wanted: True, sound: "acid"}
    content_level: Literal["guide", "starter", "sketch"] = "guide"   # D5
    references: list[str] = []                    # artists/tracks as words; used only as style hints
    constraints: list[str] = []                   # "no plugins", "only native devices"

class ProducerProfile(Contract):                  # every field optional
    level: Literal["beginner", "intermediate", "advanced"] | None = None
    mode: Literal["guided", "copilot", "autopilot"] | None = None
    autopilot_scope: set[Literal["create", "add_clips", "substitute"]] = set()
    favourite_genres: list[str] = []
    workflows: list[Literal["session_first", "arrangement_first"]] = []
    equipment: list[EquipmentItem] = []           # controllers, audio interfaces, instruments (informational)
    plugins: list[DeclaredDevice] = []            # user-declared plugins/racks with browser names
    sound_map: dict[str, list[str]] = {}          # role -> preferred browser names (phase 6)
    accessibility: AccessibilityPrefs | None = None   # verbosity, avoid colour-only cues, units
    language: str | None = None

class ArrangementSection(Contract):
    name: str                                     # "Intro", "Breakdown"
    bars: int                                     # > 0
    character: list[str] = []                     # "atmospheric", "strong groove", "emotional"
    energy: float | None = None                   # 0..1 relative to the song
    harmony: Progression | None = None            # overrides the plan's default
    goal: str | None = None                       # producer-facing guidance

class MidiPattern(Contract):
    """A musical idea, not a clip."""
    kind: Literal["drums", "bass", "chords", "lead", "notes"]
    source: PatternRef | None = None              # library pattern/style id + review status
    length_beats: float
    notes: list[Note] = []                        # rendered; Note = pitch, start, duration, velocity, mute
    seed: int | None = None
    review_status: Literal["draft", "reviewed", "approved"] = "draft"   # D12

class DeviceRequirement(Contract):
    role: str                                     # "bass", "drums", "reverb_return"
    kind: Literal["instrument", "drum_kit", "audio_effect", "midi_effect"]
    character: list[str] = []                     # "round", "sub", "vintage"
    preferred: list[str] = []                     # names in order; plugins allowed but optional
    acceptable_classes: list[str] = []            # native device classes that satisfy it
    params: dict[str, float | str] = {}           # by parameter name; "30%" = range position
    substitution: Literal["ask", "inform", "forbid"] = "ask"

class TrackDefinition(Contract):
    role: str
    name: str
    kind: Literal["midi", "audio"]
    instrument: DeviceRequirement | None = None
    effects: list[DeviceRequirement] = []
    mix: MixHint = MixHint()                      # level, pan, sends by return role
    parts: dict[str, MidiPattern | None] = {}     # section name -> idea (None = silent)
    color: str | None = None                      # semantic ("drums", "bass") → palette in adapter

class ProductionPlan(Contract):
    plan_id: str
    intent: CreativeIntent
    genre: str
    tempo_bpm: float
    key: KeySpec
    time_signature: tuple[int, int]
    progression: Progression
    sections: list[ArrangementSection]
    tracks: list[TrackDefinition]
    returns: list[TrackDefinition] = []
    explanations: list[Explanation] = []          # why each choice was made (level-dependent)
    unmet: list[Unmet] = []                        # what the request asked that cannot be satisfied here
```

## DAW contracts

```python
class SessionContext(Contract):
    """A read-only snapshot normalized by the adapter."""
    captured_at: datetime
    daw: DawInfo                                  # product, version (e.g. 11.3.22), edition hint, os, python
    tempo_bpm: float
    time_signature: tuple[int, int]
    key: KeySpec | None
    tracks: list[TrackState]                      # ref, name, kind, color, mixer, devices, clip slots
    returns: list[TrackState]
    scenes: list[SceneState]                      # ref, name, has_clips, tempo
    locators: list[LocatorState]
    is_playing: bool
    fingerprint: str                              # hash of structure, to detect concurrent edits

class CapabilityEntry(Contract):                  # see CAPABILITY_MODEL.md
    op: OperationId
    available: bool
    integration: Literal["remote_script", "extensions_sdk", "none"]
    daw_versions: VersionRange
    platforms: set[Literal["macos", "windows"]]
    requires: list[str] = []                      # "suite", "browser", "extensions_beta"
    limitations: list[str] = []
    verification: Literal["verified", "documented", "claimed", "unverified"]
    verified_on: list[str] = []                   # "live-11.3.22/macos-arm64"

class AdapterCapabilities(Contract):
    adapter: str                                  # "ableton_remote_script@1.8.0"
    daw: DawInfo
    entries: dict[OperationId, CapabilityEntry]
    probed_at: datetime

class Operation(Contract):
    op_id: str
    op: OperationId                               # "track.create_midi", "clip.write_notes", …
    args: dict[str, Any]                          # validated per OperationId (tagged union in code)
    depends_on: list[str] = []                    # op_ids whose results it needs (e.g. created track ref)
    impact: Literal["create", "modify", "destructive"]
    expected: Expectation                         # what read-back must show
    undo: Operation | None = None                 # compensating operation, if any

class ExecutionPlan(Contract):
    plan_id: str
    production_plan_id: str | None
    session_fingerprint: str                      # plan is stale if the set changed
    adapter: str
    operations: list[Operation]
    substitutions: list[Substitution]             # requested → resolved, class (D16)
    approval: ApprovalState                       # required? by mode; token; expiry
    preview: list[str]                            # human-readable lines

class OperationResult(Contract):
    op_id: str
    status: Literal["succeeded", "failed", "skipped", "rolled_back"]
    verified: bool | None                         # None = not verifiable
    actual: dict[str, Any] = {}                   # what Live reports after read-back
    created_refs: list[ObjectRef] = []            # for recovery
    error: ErrorInfo | None = None                # ERROR_HANDLING.md
    duration_ms: int
```

`ObjectRef` is adapter-defined (stable object id where the API offers one; otherwise kind + index +
name, re-resolved before use). It never crosses into musical contracts.
