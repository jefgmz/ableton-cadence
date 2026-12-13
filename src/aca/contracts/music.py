"""Musical contracts (DATA_CONTRACTS.md "Musical contracts"). No DAW knowledge here.

Times are beats (quarter notes); pitches MIDI 0-127; velocities 1-127.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

Energy = Literal["low", "medium", "high"]
Output = Literal["song", "loop", "section", "drums", "bass", "chords", "melody", "arpeggio", "pad", "arrangement",
                 "template"]
Role = Literal["drums", "percussion", "bass", "chords", "keys", "pad", "lead", "arp", "fx"]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid")


class KeySpec(Contract):
    root: str = "C"
    scale: str = "major"


class Note(Contract):
    pitch: int = Field(ge=0, le=127)
    start_time: float = Field(ge=0)
    duration: float = Field(gt=0)
    velocity: float = Field(ge=1, le=127)
    mute: bool = False


class SectionIntent(Contract):
    name: str
    character: list[str] = []


class CreativeIntent(Contract):
    """What the producer wants. Every field optional; the interpreter fills defaults later."""
    text: str | None = None
    genre: str | None = None
    subgenre: str | None = None
    secondary_genres: list[str] = []          # hybrids: "reggae fusion", "afro house + jazz"
    mood: list[str] = []
    energy: Energy | None = None
    tempo_bpm: float | None = Field(default=None, ge=20, le=999)   # Live's tempo range
    time_signature: tuple[int, int] | None = None
    key: KeySpec | None = None
    instrumentation: list[str] = []          # words or roles: "rhodes", "808", "strings"
    exclude: list[str] = []
    rhythm: list[str] = []                   # swing, half-time, double-time, syncopated, straight, shuffle
    complexity: Literal["simple", "moderate", "complex"] | None = None
    extensions: Literal["triads", "sevenths", "extended"] | None = None   # chord colour asked for in words
    output: Output | None = None
    level: Literal["beginner", "intermediate", "advanced"] | None = None
    sections: list[SectionIntent] = []
    bars: int | None = None
    references: list[str] = []               # descriptive only, never used to copy material
    emphasis: list[Literal["bass"]] = []     # a part the producer wants in front ("a leading bass line")
    deep_bass: bool = False                  # "bajo profundo", "deep bass": keep the bass low and round
    percussion: Literal["minimal", "rich"] | None = None   # how much percussion beyond the kit
    seed: int | None = None


class Explanation(Contract):
    topic: str
    text: str


class MidiPattern(Contract):
    role: str
    bars: int
    length_beats: float
    notes: list[Note]
    seed: int
    description: str = ""
    review_status: Literal["draft", "reviewed", "approved"] = "draft"


class DeviceRequirement(Contract):
    role: str
    kind: Literal["instrument", "drum_kit", "audio_effect"]
    character: list[str] = []
    preferred: list[str] = []                # browser names, native first


class SectionPlan(Contract):
    name: str
    kind: str                                # intro, verse, chorus, drop, breakdown, build, bridge, outro, ...
    bars: int
    energy: float = Field(ge=0, le=1)
    roles: list[str]                         # which tracks play
    start_bar: int = 0                       # 0-based, for arrangement placement
    notes: str = ""


class TrackPlan(Contract):
    name: str
    role: str
    instrument: DeviceRequirement
    effects: list[DeviceRequirement] = []
    pitch_range: tuple[int, int]             # MIDI low..high the part stays in
    patterns: dict[str, MidiPattern] = {}    # section name -> pattern


class ProductionPlan(Contract):
    title: str
    intent: CreativeIntent
    genre_profile: str
    tempo_bpm: float
    time_signature: tuple[int, int]
    key: KeySpec
    progression: list[str]
    chord_names: list[str]
    sections: list[SectionPlan]
    tracks: list[TrackPlan]
    production_notes: list[str] = []
    explanations: list[Explanation] = []
    validation: dict[str, Any] = {}
    constraints: list[str] = []              # e.g. "Session View clips; one scene per section"
    assumptions: list[str] = []              # defaults the interpreter chose
