"""Fit drum voices to a real kit: map Cadence's abstract voices (kick, conga_open, guiro_short, ...) to the
pads a Drum Rack actually has, by pad name.

Patterns write General MIDI notes by default, but Live's kits do not follow General MIDI: a Core kit has 16
pads from C1 (36) up, and the Percussion Core Kit puts a conga where GM expects a kick. Without this map a
cumbia's guacharaca lands on an empty pad and is silent. Each voice lists the pad names that can play it,
best first (a kit without a güiro plays the guacharaca on its cabasa or shaker); a voice no pad can play is
reported, never silently dropped.

Pure: pads come in as [{"note", "name"}] (read from Live by the Remote Script, or from the recorded layouts in
data/devices/kits.json).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Mapping, Optional, Sequence

KITS_FILE = Path(__file__).resolve().parent.parent / "data" / "devices" / "kits.json"

# voice -> pad-name words, best first. Matching is on whole words of the lower-cased pad name.
VOICE_WORDS: Dict[str, List[str]] = {
    "kick": ["kick", "bd", "bass drum", "bombo"],
    "rim": ["rim", "side stick", "sidestick", "rimshot", "cross stick", "stick", "clave", "snare"],   # a one drop needs its 3
    "snare": ["snare", "sd"], "snare_ghost": ["snare", "sd"],
    "clap": ["clap", "handclap", "snap"], "snap": ["snap", "finger", "clap"],
    "hat_closed": ["closed hat", "hat closed", "closed hh", "hh closed", "chh", "closed", "hihat", "hi hat", "hat", "hh"],
    "hat_open": ["open hat", "hat open", "open hh", "hh open", "ohh", "open"],
    "hat_pedal": ["pedal hat", "pedal", "foot"],
    "ride": ["ride"], "ride_bell": ["ride bell", "bell"], "crash": ["crash", "cymbal"],
    "tom_low": ["low tom", "tom low", "floor tom", "tom 1", "tom"], "tom_mid": ["mid tom", "tom mid", "tom 2", "tom"],
    "tom_high": ["high tom", "hi tom", "tom high", "tom 3", "tom"],
    "tambourine": ["tambourine", "tamb", "tamb shake", "tamb open"],
    "cowbell": ["cowbell", "campana", "agogo", "bell"],
    "clave": ["clave", "claves", "wood block", "woodblock", "block"],
    "woodblock": ["wood block", "woodblock", "block", "clave"],
    "conga_high": ["conga mute", "conga slap", "conga high", "hi conga", "conga hi", "conga"],
    "conga_open": ["conga high", "conga open", "open conga", "hi conga", "conga"],
    "conga_low": ["conga low", "low conga", "tumba", "conga"],
    "bongo_high": ["bongo high", "hi bongo", "bongo hi", "bongo"], "bongo_low": ["bongo low", "low bongo", "bongo"],
    "shaker": ["shaker", "egg", "maraca", "maracas", "cabasa"], "maracas": ["maraca", "maracas", "shaker", "egg"],
    "cabasa": ["cabasa", "shaker", "egg"],
    "guiro_short": ["guiro", "güiro", "guira", "güira", "guacharaca", "scrape", "cabasa", "shaker", "egg", "maracas",
                    "maraca"],
    "guiro_long": ["guiro", "güiro", "guira", "güira", "guacharaca", "scrape", "cabasa", "shaker", "egg", "maracas",
                   "maraca"],
    "timbale_high": ["timbale high", "timbale", "timbal"], "timbale_low": ["timbale low", "timbale", "timbal"],
    "perc": ["perc", "percussion"],
}
# The General MIDI note each voice is written on before mapping (aca.patterns.GM_VOICES, duplicated here so
# the device layer needs no musical import).
GM_NOTE: Dict[str, int] = {
    "kick": 36, "rim": 37, "snare": 38, "clap": 39, "snare_ghost": 38, "tom_low": 41, "hat_closed": 42,
    "tom_mid": 45, "hat_pedal": 44, "hat_open": 46, "tom_high": 48, "crash": 49, "ride": 51, "ride_bell": 53,
    "tambourine": 54, "cowbell": 56, "conga_high": 62, "conga_open": 63, "conga_low": 64, "bongo_high": 60,
    "bongo_low": 61, "shaker": 70, "maracas": 70, "cabasa": 69, "clave": 75, "woodblock": 76, "perc": 67,
    "snap": 39, "timbale_high": 65, "timbale_low": 66, "guiro_short": 73, "guiro_long": 74,
}


def _norm(name: str) -> str:
    text = name.lower().replace("ü", "u").replace("-", " ").replace("_", " ")
    return " " + re.sub(r"[^a-z0-9 ]+", " ", text).strip() + " "


def _has(name: str, word: str) -> bool:
    return (" %s " % _norm(word).strip()) in re.sub(r"\s+", " ", _norm(name))


@dataclass
class DrumMap:
    """voice -> MIDI note on this kit, the pad each voice uses, and the voices no pad can play."""
    notes: Dict[str, int] = field(default_factory=lambda: {})
    pads: Dict[str, str] = field(default_factory=lambda: {})
    missing: List[str] = field(default_factory=lambda: [])
    kit: str = ""

    def remap(self, notes: Sequence[Mapping[str, object]]) -> List[Dict[str, object]]:
        """Move notes written on General MIDI pitches to this kit's pads. Notes of a voice the kit cannot play
        are left out: on a kit with other sounds on those notes they would play the wrong instrument."""
        by_gm: Dict[int, int] = {}
        for voice, note in self.notes.items():
            by_gm.setdefault(GM_NOTE.get(voice, -1), note)
        dropped = {GM_NOTE[v] for v in self.missing if v in GM_NOTE} - set(by_gm)
        out: List[Dict[str, object]] = []
        for n in notes:
            pitch = int(n["pitch"])  # type: ignore[call-overload]
            if pitch in dropped:
                continue
            out.append(dict(n, pitch=by_gm.get(pitch, pitch)))
        return out

    def describe(self) -> List[str]:
        return ["%s → %s" % (v.replace("_", " "), self.pads[v]) for v in sorted(self.pads)
                if _norm(self.pads[v]).strip() != v.replace("_", " ")]


def fit(pads: Sequence[Mapping[str, object]], voices: Sequence[str], kit: str = "") -> DrumMap:
    """Map each voice to the best-named pad. A pad already taken by another voice is used only when no
    other pad fits (a conga mute and an open conga should not collapse onto one pad)."""
    named = [(int(p["note"]), str(p.get("name", ""))) for p in pads]  # type: ignore[call-overload]
    result = DrumMap(kit=kit)
    taken: Dict[int, str] = {}
    for voice in dict.fromkeys(voices):
        words = VOICE_WORDS.get(voice, [voice.replace("_", " ")])
        choice: Optional[tuple[int, str]] = None
        fallback: Optional[tuple[int, str]] = None
        for word in words:
            hits = [(n, name) for n, name in named if _has(name, word)]
            free = [h for h in hits if h[0] not in taken]
            if free:
                choice = free[0]
                break
            if hits and fallback is None:
                fallback = hits[0]
        choice = choice or fallback
        if choice is None:
            result.missing.append(voice)
            continue
        result.notes[voice] = choice[0]
        result.pads[voice] = choice[1]
        taken.setdefault(choice[0], voice)
    return result


def voices_in(notes: Sequence[Mapping[str, object]]) -> List[str]:
    """The voices a GM-pitched drum clip uses (first voice per pitch)."""
    by_note: Dict[int, str] = {}
    for voice, note in GM_NOTE.items():
        by_note.setdefault(note, voice)
    seen: List[str] = []
    for n in notes:
        v = by_note.get(int(n["pitch"]))  # type: ignore[call-overload]
        if v and v not in seen:
            seen.append(v)
    return seen


def known_kits() -> Dict[str, List[Dict[str, object]]]:
    """Pad layouts recorded from Live (kit name -> pads). Empty when none are recorded."""
    if not KITS_FILE.is_file():
        return {}
    raw = json.loads(KITS_FILE.read_text(encoding="utf-8"))
    kits: Dict[str, List[Dict[str, object]]] = {}
    for name, entry in dict(raw.get("kits", {})).items():
        kits[str(name).lower()] = list(entry.get("pads", []))
    return kits


def layout(kit_name: str) -> Optional[List[Dict[str, object]]]:
    stem = kit_name.lower().rsplit(".", 1)[0]
    return known_kits().get(stem)


__all__ = ["DrumMap", "GM_NOTE", "VOICE_WORDS", "fit", "known_kits", "layout", "voices_in"]
