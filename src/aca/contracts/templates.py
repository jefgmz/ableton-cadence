"""Template contracts (format "aca.template", schema version 2). Data only: no DAW, no code.

A template describes a production setup that adapts to the producer: experience level,
complexity, available devices and Live version. Everything a template can build is
declared here; nothing in a template is executed as code.

Tiers ("minimal" < "standard" < "advanced") mark what each element needs to be included:
a track, effect, section, return or route with tier "standard" appears in standard and
advanced builds and is left out of minimal ones.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from aca.contracts.music import KeySpec, Note

FORMAT = "aca.template"
SCHEMA_VERSION = 2
Tier = Literal["minimal", "standard", "advanced"]
Level = Literal["beginner", "intermediate", "advanced"]
TIER_ORDER: dict[str, int] = {"minimal": 0, "standard": 1, "advanced": 2}
LEVEL_TIER: dict[str, Tier] = {"beginner": "minimal", "intermediate": "standard", "advanced": "advanced"}
DeviceKind = Literal["instrument", "drum_kit", "audio_effect", "midi_effect"]
Category = Literal["genre", "workflow"]
Source = Literal["builtin", "user", "community", "imported"]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DeviceSpec(Contract):
    """What a track needs, described by function and character, with optional preferred names.

    preferred: device or preset names in order of preference (any manufacturer). None of them
    is assumed to be installed: the resolver checks each against what this Live actually has.
    function: what the device does ("reverb", "synth_bass", "drum_kit"), used to find native
    alternatives when nothing preferred is available.
    """
    kind: DeviceKind
    function: str
    character: list[str] = []
    preferred: list[str] = []
    params: dict[str, str | float | int] = {}
    tier: Tier = "minimal"
    optional: bool = False
    note: str = ""


class ClipSpec(Contract):
    """One clip: a library pattern, literal notes, or nothing (an empty, named slot)."""
    source: Literal["pattern", "notes", "empty"] = "pattern"
    pattern: str | None = None               # library id, e.g. "drums/four_on_floor"
    variation: str = "A"
    notes: list[Note] = []
    length_bars: int | None = None           # default: the section's length
    transpose: int = 0
    octave: int = 0
    center: int | None = Field(default=None, ge=0, le=127)
    voice_map: dict[str, int] = {}           # drum voice -> MIDI note for this track's kit
    voices: list[str] = []                   # only these drum voices (split kits: kick, snare, hats)
    fill: bool = False
    name: str | None = None
    guide: bool = False                      # created deactivated, as a reference only

    @model_validator(mode="after")
    def _source_fields(self) -> "ClipSpec":
        if self.source == "pattern" and not self.pattern:
            raise ValueError("a pattern clip needs 'pattern'")
        if self.source == "notes" and not self.notes:
            raise ValueError("a notes clip needs 'notes'")
        return self


class Mixer(Contract):
    volume: float | None = Field(default=None, ge=0, le=1)
    pan: float | None = Field(default=None, ge=-1, le=1)
    sends: dict[str, float] = {}             # return name -> amount 0..1


class TrackSpec(Contract):
    name: str
    role: str                                # drums, bass, chords, keys, pad, lead, vocal, fx, ... (free)
    type: Literal["midi", "audio"] = "midi"
    group: str | None = None
    color_index: int | None = Field(default=None, ge=0, le=69)
    tier: Tier = "minimal"
    priority: int = 50                       # lower is kept first when a track count is imposed
    instrument: DeviceSpec | None = None
    effects: list[DeviceSpec] = []
    mixer: Mixer = Mixer()
    clip: ClipSpec | None = None             # default clip for every section the track plays in
    clips: dict[str, ClipSpec | None] = {}   # per section: override, or null for silence
    arm: bool = False
    notes: str = ""                          # explanation shown to beginners

    @field_validator("instrument")
    @classmethod
    def _instrument_kind(cls, v: DeviceSpec | None) -> DeviceSpec | None:
        if v is not None and v.kind not in ("instrument", "drum_kit"):
            raise ValueError("instrument must be of kind instrument or drum_kit")
        return v


class GroupSpec(Contract):
    name: str
    color_index: int | None = Field(default=None, ge=0, le=69)
    tier: Tier = "minimal"
    notes: str = ""


class ReturnSpec(Contract):
    name: str
    effects: list[DeviceSpec] = []
    volume: float | None = Field(default=None, ge=0, le=1)
    tier: Tier = "minimal"
    notes: str = ""


class RouteSpec(Contract):
    """Routing beyond sends (sidechain, resampling, inputs, bus outputs). Applied where the
    DAW integration supports it; otherwise reported as a step for the producer."""
    kind: Literal["sidechain", "input", "output", "resample"]
    source: str                              # track name, or an input such as "Ext. In 1"
    target: str                              # track, group, "Master" or device on a track
    tier: Tier = "standard"
    notes: str = ""


class SectionSpec(Contract):
    name: str
    kind: str = "section"                    # intro, verse, chorus, drop, breakdown, loop, ...
    bars: int = Field(ge=1, le=128)
    energy: float = Field(default=0.6, ge=0, le=1)
    tier: Tier = "minimal"
    tracks: list[str] | None = None          # which tracks play (None: every track with a clip)
    vary: bool = True                        # gets variation scenes at intermediate/advanced
    color_index: int | None = Field(default=None, ge=0, le=69)
    notes: str = ""


class Tempo(Contract):
    bpm: float | None = Field(default=None, ge=20, le=999)
    range: tuple[float, float] | None = None

    @model_validator(mode="after")
    def _one(self) -> "Tempo":
        if self.bpm is None and self.range is None:
            raise ValueError("give bpm or range")
        if self.range is not None:
            lo, hi = self.range
            if not 20 <= lo <= hi <= 999:
                raise ValueError("tempo range must be ascending within 20..999")
            if self.bpm is not None and not lo <= self.bpm <= hi:
                raise ValueError("bpm %s is outside the range %s-%s" % (self.bpm, lo, hi))
        return self

    def default(self) -> float:
        if self.bpm is not None:
            return self.bpm
        assert self.range is not None
        return round((self.range[0] + self.range[1]) / 2)


class Dependencies(Contract):
    min_live_version: str | None = None      # e.g. "11.0"
    capabilities: list[str] = []             # operations the build needs, e.g. "clip.create_with_notes"
    packs: list[str] = []                    # optional packs a preferred sound comes from (never required)


class TemplateDoc(Contract):
    format: Literal["aca.template"] = FORMAT
    schema_version: int = SCHEMA_VERSION
    id: str = Field(pattern=r"^[a-z0-9_]+$")
    name: str
    version: str = Field(default="1.0.0", pattern=r"^\d+\.\d+\.\d+$")
    description: str
    category: Category
    genre: str | None = None
    subgenre: str | None = None
    mood: list[str] = []
    level: Level = "beginner"                # who the defaults are written for
    levels: list[Level] = ["beginner", "intermediate", "advanced"]
    tempo: Tempo
    time_signature: tuple[int, int] = (4, 4)
    key: KeySpec | None = None
    progression: list[str] = []
    bars_per_chord: float = Field(default=1.0, gt=0)
    swing: float = Field(default=0.0, ge=0, le=1)
    humanize: float = Field(default=0.0, ge=0, le=1)
    seed: int = 0
    groups: list[GroupSpec] = []
    tracks: list[TrackSpec] = Field(min_length=1)
    returns: list[ReturnSpec] = []
    routing: list[RouteSpec] = []
    sections: list[SectionSpec] = Field(min_length=1)
    production_notes: list[str] = []
    notes_by_level: dict[str, list[str]] = {}
    dependencies: Dependencies = Dependencies()
    tags: list[str] = []
    author: str | None = None
    license: str | None = None
    derived_from: str | None = None          # id@version this one was duplicated or customized from


class TemplateOptions(Contract):
    """How to adapt a template. Every field optional; the level fills the rest."""
    level: Level | None = None
    complexity: Tier | None = None           # tracks, groups, routing
    arrangement: Tier | None = None          # which sections and how many variation scenes
    processing: Literal["none", "minimal", "standard", "advanced"] | None = None   # effects and returns
    midi: Literal["none", "basic", "full"] | None = None
    groups: bool | None = None               # organize tracks into groups
    variations: int | None = Field(default=None, ge=1, le=4)
    max_tracks: int | None = Field(default=None, ge=1, le=64)
    only_groups: list[str] = []              # partial: build just these groups
    only_tracks: list[str] = []              # partial: build just these tracks
    only_sections: list[str] = []
    remove_tracks: list[str] = []
    add_tracks: list[TrackSpec] = []
    instrumentation: dict[str, list[str]] = {}   # track name or role -> preferred devices (first wins)
    tempo: float | None = Field(default=None, ge=20, le=999)
    key: KeySpec | None = None
    progression: list[str] | None = None
    seed: int | None = None


class Preset(Contract):
    """A saved, reusable way of building a template."""
    format: Literal["aca.template_preset"] = "aca.template_preset"
    schema_version: int = 1
    name: str
    template: str
    options: TemplateOptions = TemplateOptions()
    description: str = ""
