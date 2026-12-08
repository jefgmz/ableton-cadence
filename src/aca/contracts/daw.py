"""DAW-side contracts (docs/architecture/DATA_CONTRACTS.md, "DAW contracts").

Musical code never imports these; only the operation engine, the capability
and device registries, adapters and the MCP layer do.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

ImpactLevel = Literal["create", "modify", "destructive"]
Verification = Literal["verified", "documented", "claimed", "unverified"]
ResultStatus = Literal["succeeded", "failed", "skipped", "rolled_back"]
SubstitutionClass = Literal["exact", "equivalent", "different", "missing"]
Mode = Literal["guided", "copilot", "autopilot"]


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DawInfo(Contract):
    product: str = "Ableton Live"
    version: str | None = None             # "11.3.22"
    python: str | None = None              # embedded Python of the Remote Script
    platform: str | None = None            # "darwin", "win32"
    bridge: str | None = None              # "AbletonCreativeAssistant 1.10.0"

    @property
    def target_key(self) -> str:
        os_name = {"darwin": "macos", "win32": "windows"}.get(self.platform or "", self.platform or "unknown")
        return "live-%s/%s" % (self.version or "unknown", os_name)


class ProbeResult(Contract):
    """What an adapter learns from Live at connect time."""
    adapter: str
    connected: bool
    daw: DawInfo = Field(default_factory=DawInfo)
    commands: list[str] = []               # bridge commands present
    error: str | None = None


class CapabilityEntry(Contract):
    op: str
    available: bool
    integration: Literal["remote_script", "extensions_sdk", "none"] = "remote_script"
    daw_versions: str | None = None        # human range, e.g. ">=11.0" (documented)
    platforms: list[Literal["macos", "windows"]] = ["macos", "windows"]
    requires: list[str] = []
    limitations: list[str] = []
    verification: Verification = "unverified"
    verified_on: list[str] = []
    reason: str | None = None              # why unavailable


class AdapterCapabilities(Contract):
    adapter: str
    daw: DawInfo
    entries: dict[str, CapabilityEntry]
    probed_at: datetime = Field(default_factory=utcnow)

    def available(self, op: str) -> bool:
        entry = self.entries.get(op)
        return bool(entry and entry.available)


class ErrorInfo(Contract):
    code: str
    category: Literal["validation", "capability", "connection", "daw", "verification",
                      "conflict", "approval", "internal"]
    message: str
    detail: dict[str, Any] = {}
    retryable: bool = False
    alternatives: list[str] = []
    changed_state: Literal["none", "partial", "unknown"] = "none"


class ObjectRef(Contract):
    """Where a created object lives. Re-checked by name before destructive use."""
    kind: Literal["track", "return", "scene", "clip", "device", "locator", "arrangement_clip"]
    index: int
    name: str | None = None
    track_index: int | None = None         # for clips and devices
    track_kind: Literal["track", "return", "master"] | None = None


class Expectation(Contract):
    """What read-back must show after an operation (lom_get query + expected values)."""
    path: list[str | int]
    values: dict[str, Any] = {}
    counts_at_least: dict[str, int] = {}
    description: str = ""


class Operation(Contract):
    op_id: str
    op: str                                 # catalogue OperationId
    args: dict[str, Any] = {}
    label: str = ""
    impact: ImpactLevel = "create"
    fatal: bool = False                     # abort and recover if it fails
    expect: Expectation | None = None


class OperationResult(Contract):
    op_id: str
    op: str
    status: ResultStatus
    verified: bool | None = None            # None = not verifiable
    actual: dict[str, Any] = {}
    created: list[ObjectRef] = []
    error: ErrorInfo | None = None
    mismatches: list[str] = []
    duration_ms: int = 0


class Substitution(Contract):
    role: str                               # track or return name it belongs to
    requested: str                          # first requested sound
    resolved: str | None                    # what will be loaded
    uri: str | None = None
    cls: SubstitutionClass
    note: str = ""


class ExecutionPlan(Contract):
    plan_id: str
    title: str
    created_at: datetime = Field(default_factory=utcnow)
    expires_at: datetime
    session_fingerprint: str
    adapter: str
    operations: list[Operation]
    substitutions: list[Substitution] = []
    unmet: list[str] = []
    preview: list[str] = []
    requires_approval: bool = True
    requires_confirm: bool = False
    approval_reasons: list[str] = []


class ExecutionReport(Contract):
    plan_id: str
    status: Literal["completed", "completed_with_issues", "rolled_back", "recovery_incomplete", "refused"]
    results: list[OperationResult] = []
    verified_count: int = 0
    unverified_count: int = 0
    issues: list[str] = []
    rolled_back: list[str] = []
    left_behind: list[str] = []
    error: ErrorInfo | None = None


class SceneState(Contract):
    index: int
    name: str
    has_clips: bool


class SessionContext(Contract):
    """Structural snapshot used for placement and staleness checks."""
    daw: DawInfo = Field(default_factory=DawInfo)
    tempo: float | None = None
    root_note: int | None = None
    scale_name: str | None = None
    track_names: list[str] = []
    return_names: list[str] = []
    scenes: list[SceneState] = []

    @property
    def fingerprint(self) -> str:
        import hashlib
        import json
        shape = {"t": self.track_names, "r": self.return_names,
                 "s": [(s.name, s.has_clips) for s in self.scenes]}
        return hashlib.sha256(json.dumps(shape, sort_keys=True).encode()).hexdigest()[:16]
