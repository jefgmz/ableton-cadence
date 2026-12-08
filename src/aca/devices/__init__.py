"""Device & plugin registry (A13): resolve a device request to what this Live has.

Sources, in order: the requested candidates (genre guide, template, user),
then the native floor (data/devices/native.json). Availability is always
confirmed by searching Live's browser through the adapter. Every result is a
Substitution with a class (D16):

- exact       the first requested sound was found
- equivalent  another requested candidate the author listed as an alternative
- different   a generic native device or the native floor (character changes)
- missing     nothing usable; the operation is skipped and reported
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable, Literal, Sequence

from aca.contracts.daw import Substitution

DeviceKind = Literal["instrument", "drum_kit", "audio_effect"]
BrowseFn = Callable[[str, Sequence[str] | None], list[dict[str, Any]]]

_NATIVE_PATH = Path(__file__).resolve().parent.parent / "data" / "devices" / "native.json"
_EFFECT_ROLES = {
    "reverb": ("reverb",), "delay": ("delay", "echo"), "compressor": ("compressor", "glue"),
    "eq": ("eq ",), "filter": ("filter",), "saturation": ("saturator", "drive"),
}


def _native() -> dict[str, Any]:
    return json.loads(_NATIVE_PATH.read_text(encoding="utf-8"))


def native_floor(kind: DeviceKind, hint: str = "") -> list[dict[str, Any]]:
    data = _native()
    if kind != "audio_effect":
        return list(data[kind])
    text = hint.lower() + " "
    for role, words in _EFFECT_ROLES.items():
        if any(w in text for w in words):
            return list(data["audio_effect"][role])
    return []


def generic_device_names() -> set[str]:
    """Bare native devices: loading one instead of a preset changes the character."""
    data = _native()
    names = {d["name"].lower() for d in data["instrument"] + data["drum_kit"]}
    for group in data["audio_effect"].values():
        names |= {d["name"].lower() for d in group}
    names |= {"analog", "wavetable", "electric", "collision", "tension", "sampler", "impulse"}
    return names


def _strip_ext(name: str) -> str:
    for ext in (".adg", ".adv", ".amxd"):
        if name.lower().endswith(ext):
            return name[: -len(ext)]
    return name


class Resolution:
    def __init__(self, substitution: Substitution, note_audible: bool = True):
        self.substitution = substitution
        self.audible = note_audible


class DeviceRegistry:
    def __init__(self, browse: BrowseFn):
        self._browse = browse
        self._cache: dict[tuple[str, tuple[str, ...]], dict[str, Any] | None] = {}

    def _find(self, name: str, categories: Sequence[str] | None) -> dict[str, Any] | None:
        key = (name.lower(), tuple(categories or ()))
        if key not in self._cache:
            matches = self._browse(name, categories)
            exact = [m for m in matches if int(m.get("score", 0)) == 3]
            self._cache[key] = (exact or matches or [None])[0]
        return self._cache[key]

    def resolve(self, role: str, kind: DeviceKind, candidates: Sequence[str],
                categories: Sequence[str] | None = None) -> Resolution:
        requested = candidates[0] if candidates else "(none)"
        generic = generic_device_names()
        for i, name in enumerate(candidates):
            item = self._find(name, categories)
            if item is None:
                continue
            resolved = _strip_ext(str(item.get("name", name)))
            if i == 0:
                cls = "exact"
                note = ""
            elif resolved.lower() in generic:
                cls = "different"
                note = "%s not found; loading the bare %s device instead" % (requested, resolved)
            else:
                cls = "equivalent"
                note = "%s not found; using %s, listed as an alternative" % (requested, resolved)
            return Resolution(Substitution(role=role, requested=requested, resolved=resolved,
                                           uri=str(item.get("uri")), cls=cls, note=note))
        for floor in native_floor(kind, hint=" ".join(candidates)):
            item = self._find(str(floor["name"]), None)
            if item is None:
                continue
            note = "%s not found; native fallback %s" % (requested, floor["name"])
            if not floor.get("audible", True):
                note += " (%s)" % floor.get("note", "makes no sound on its own")
            return Resolution(Substitution(role=role, requested=requested, resolved=str(floor["name"]),
                                           uri=str(item.get("uri")), cls="different", note=note),
                              note_audible=bool(floor.get("audible", True)))
        return Resolution(Substitution(role=role, requested=requested, resolved=None, cls="missing",
                                       note="nothing suitable found in this Live's browser"),
                          note_audible=False)
