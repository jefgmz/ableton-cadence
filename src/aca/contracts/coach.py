"""Music Coach and Project Doctor contracts. Data only.

Every claim says where it comes from (Evidence.kind). Session metadata and MIDI content are what
the DAW integration can read; "audio_analysis" evidence may only appear when an audio analyzer
actually received and analyzed audio (aca.analysis.audio). Nothing here infers sound from names.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

Level = Literal["beginner", "intermediate", "advanced"]
EvidenceKind = Literal[
    "session_metadata",       # names, devices, clip slots, scenes, tempo, mute/solo: read from Live
    "midi_content",           # notes read from MIDI clips
    "producer_statement",     # what the producer told us ("my bass sounds muddy")
    "audio_analysis",         # only from a completed AudioAnalysisResult
    "general_knowledge",      # production practice, not about this project
]
Nature = Literal["technical_fact", "musical_observation", "creative_suggestion"]
Confidence = Literal["high", "medium", "low"]
Area = Literal["organization", "arrangement", "musical", "technical", "mix"]
AudioKind = Literal["spectral", "loudness", "phase", "masking", "transients", "mix"]
AUDIO_KINDS: tuple[str, ...] = ("spectral", "loudness", "phase", "masking", "transients", "mix")


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Evidence(Contract):
    kind: EvidenceKind
    detail: str
    source: str = ""                          # where it was read, e.g. "tracks[2].devices"


class Automation(Contract):
    """How the assistant could apply the suggestion (always as a plan that waits for approval)."""
    tool: str
    args: dict[str, Any] = {}
    note: str = ""


class Recommendation(Contract):
    id: str                                   # stable rule id, e.g. "org.default_name"
    area: Area
    nature: Nature
    finding: str
    evidence: list[Evidence] = Field(min_length=1)
    why_it_matters: str
    suggestion: str
    expected_benefit: str
    confidence: Confidence
    automatable: bool
    automation: Automation | None = None
    where: dict[str, Any] = {}                # track_index, track, scene, clip_index...


class NotChecked(Contract):
    check: str
    reason: str


class DoctorReport(Contract):
    summary: str
    facts: dict[str, Any]
    recommendations: list[Recommendation]
    not_checked: list[NotChecked]
    read_only: Literal[True] = True
    limits: str


class Consideration(Contract):
    """One thing the coach looked at for a question, with what it could and could not know."""
    topic: str
    observation: str
    evidence: list[Evidence]
    nature: Nature


class CoachAnswer(Contract):
    question: str
    level: Level
    understood_as: str                        # the symptom or topic matched
    considerations: list[Consideration]       # from this project (metadata, MIDI, the producer's words)
    needs_audio: list[str]                    # what only listening or audio analysis could confirm
    suggestions: list[str]                    # adapted to the level, from general practice
    try_in_live: list[Automation] = []
    lesson: str | None = None                 # related lesson id
    limits: str


class AudioInput(Contract):
    path: str
    source: Literal["export", "bounce", "stem", "recording"] = "export"
    sample_rate: int | None = None
    channels: int | None = None


class AudioAnalysisResult(Contract):
    kind: str
    status: Literal["completed", "unavailable", "failed"]
    analyzer: str | None = None
    reason: str = ""
    metrics: dict[str, Any] = {}
    how_to_enable: str = ""
