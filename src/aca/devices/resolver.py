"""Device requirement resolver: what a template asks for -> what this setup can load, and why.

Order (the template brief, section 4):
1. capabilities: can this integration load devices at all, and is the Live version new enough;
2. available devices: each candidate is checked against an inventory (Live's browser when
   connected; unknown offline, reported as "unconfirmed", never assumed);
3. native alternatives from data/devices/catalog.json that do the same job;
4. the producer's own choices (profile sound map, plugins, per-build instrumentation) come first;
5. alternatives are always listed;
6. any change of character is explained, and needs review: nothing is replaced silently.

No manufacturer or plugin is assumed installed. Pure: the inventory is injected.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Literal, Sequence

from aca.contracts.templates import DeviceSpec

CATALOG_PATH = Path(__file__).resolve().parent.parent / "data" / "devices" / "catalog.json"
Status = Literal["exact", "user_choice", "equivalent", "different", "unconfirmed", "missing", "reused"]
Inventory = Callable[[str, str], "bool | None"]      # (name, kind) -> found / not found / unknown


def _version(v: str | None) -> tuple[int, ...]:
    out: list[int] = []
    for piece in str(v or "").split("."):
        digits = "".join(ch for ch in piece if ch.isdigit())
        if not digits:
            break
        out.append(int(digits))
    return tuple(out)


def catalog() -> list[dict[str, Any]]:
    data: dict[str, Any] = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    return list(data["devices"])


def catalog_entry(name: str) -> dict[str, Any] | None:
    low = name.strip().lower()
    return next((d for d in catalog() if str(d["name"]).lower() == low), None)


@dataclass
class Environment:
    live_version: str | None = None                  # "11.3.22"; None = unknown
    capabilities: set[str] | None = None             # available operations; None = unknown (offline)
    inventory: Inventory | None = None               # None = offline, nothing can be confirmed
    user_choices: dict[str, list[str]] = field(default_factory=lambda: {})   # role / function / track -> names
    plugins: list[str] = field(default_factory=lambda: [])                   # plugins the producer owns

    @property
    def online(self) -> bool:
        return self.inventory is not None


@dataclass
class Candidate:
    name: str
    source: Literal["user_choice", "template", "native"]
    note: str = ""


@dataclass
class DeviceResolution:
    owner: str                                       # track or return name
    kind: str
    function: str
    requested: str                                   # what the template (or producer) asked for first
    status: Status
    chosen: str | None
    source: str | None
    alternatives: list[str]
    differences: list[str]
    explanation: str
    candidates: list[str]                            # ranked list the build will try, in order
    optional: bool = False

    @property
    def needs_review(self) -> bool:
        return self.status in ("different", "missing") and not (self.status == "missing" and self.optional)

    def as_dict(self) -> dict[str, Any]:
        return {"owner": self.owner, "kind": self.kind, "function": self.function, "requested": self.requested,
                "status": self.status, "chosen": self.chosen, "source": self.source, "alternatives": self.alternatives,
                "differences": self.differences, "explanation": self.explanation, "needs_review": self.needs_review,
                "optional": self.optional}


def native_alternatives(spec: DeviceSpec, live_version: str | None = None) -> list[dict[str, Any]]:
    """Catalog devices of the same kind that do the job, best character match first.

    Devices newer than a known Live version are left out; editions are advisory only.
    """
    version = _version(live_version)
    wanted = {c.lower() for c in spec.character}
    scored: list[tuple[int, int, dict[str, Any]]] = []
    for i, d in enumerate(catalog()):
        if d["kind"] != spec.kind or spec.function not in d["functions"]:
            continue
        if version and _version(str(d.get("since"))) > version:
            continue
        overlap = len(wanted & {str(c).lower() for c in d["character"]})
        primary = 1 if d["functions"][0] == spec.function else 0
        scored.append((-(overlap * 2 + primary), i, d))
    return [d for _, _, d in sorted(scored, key=lambda t: (t[0], t[1]))]


def _user_names(spec: DeviceSpec, owner: str, role: str, env: Environment) -> list[str]:
    names: list[str] = []
    for key in (owner, role, spec.function):
        for n in env.user_choices.get(key, []) + env.user_choices.get(key.lower(), []):
            if n not in names:
                names.append(n)
    return names


def ranked_candidates(spec: DeviceSpec, owner: str, role: str, env: Environment) -> list[Candidate]:
    out: list[Candidate] = []
    seen: set[str] = set()

    def add(name: str, source: Literal["user_choice", "template", "native"], note: str = "") -> None:
        if name.lower() not in seen:
            seen.add(name.lower())
            out.append(Candidate(name, source, note))

    for n in _user_names(spec, owner, role, env):
        add(n, "user_choice")
    for n in spec.preferred:
        add(n, "template")
    for d in native_alternatives(spec, env.live_version):
        add(str(d["name"]), "native", str(d.get("note", "")))
    return out


def _differences(spec: DeviceSpec, chosen: str) -> list[str]:
    entry = catalog_entry(chosen)
    diffs: list[str] = []
    if entry is None:
        return diffs
    have = {str(c).lower() for c in entry["character"]}
    lacking = [c for c in spec.character if c.lower() not in have]
    if lacking:
        diffs.append("%s is not described as %s" % (chosen, ", ".join(lacking)))
    if not entry.get("audible", True):
        diffs.append(str(entry.get("note") or "%s makes no sound on its own" % chosen))
    if spec.function not in entry["functions"][:1]:
        diffs.append("%s is a general-purpose device here, not a dedicated %s" % (chosen, spec.function.replace("_", " ")))
    return diffs


def resolve(spec: DeviceSpec, owner: str, role: str, env: Environment) -> DeviceResolution:
    candidates = ranked_candidates(spec, owner, role, env)
    names = [c.name for c in candidates]
    requested = names[0] if names else "(a %s)" % spec.function.replace("_", " ")
    template_first = spec.preferred[0] if spec.preferred else None
    base: dict[str, Any] = dict(owner=owner, kind=spec.kind, function=spec.function, requested=requested,
                                candidates=names, optional=spec.optional)
    alternatives = [n for n in names[1:]][:6]

    if env.capabilities is not None and "device.load" not in env.capabilities:
        return DeviceResolution(status="missing", chosen=None, source=None, alternatives=alternatives, differences=[],
                                explanation="This setup cannot load devices; the track is created without %s" % requested,
                                **base)
    if not candidates:
        return DeviceResolution(status="missing", chosen=None, source=None, alternatives=[], differences=[],
                                explanation="No device or native alternative is known for '%s'" % spec.function, **base)

    if not env.online:
        first = candidates[0]
        if catalog_entry(first.name) is not None:
            entry = catalog_entry(first.name) or {}
            expl = "Native %s (Live %s+, %s); confirmed when Live is connected" % (
                first.name, entry.get("since", "?"), entry.get("editions", "edition unverified"))
        else:
            expl = ("%s is preferred but cannot be confirmed offline; native fallbacks: %s" % (
                first.name, ", ".join(c.name for c in candidates if c.source == "native")[:200] or "none"))
        return DeviceResolution(status="unconfirmed", chosen=first.name, source=first.source,
                                alternatives=alternatives, differences=[], explanation=expl, **base)

    assert env.inventory is not None
    skipped: list[str] = []
    for c in candidates:
        found = env.inventory(c.name, spec.kind)
        if not found:
            skipped.append(c.name)
            continue
        rest = [n for n in names if n != c.name][:6]
        if c.source == "user_choice":
            return DeviceResolution(status="user_choice", chosen=c.name, source=c.source, alternatives=rest, differences=[],
                                    explanation="Your choice for %s: %s" % (owner, c.name), **base)
        if c.name == template_first and not skipped:
            return DeviceResolution(status="exact", chosen=c.name, source=c.source, alternatives=rest, differences=[],
                                    explanation="%s is available" % c.name, **base)
        if c.source == "template":
            return DeviceResolution(status="equivalent", chosen=c.name, source=c.source, alternatives=rest, differences=[],
                                    explanation="%s not found; %s is listed by the template as an alternative" % (
                                        ", ".join(skipped), c.name), **base)
        if not skipped and template_first is None:
            return DeviceResolution(status="equivalent", chosen=c.name, source=c.source, alternatives=rest, differences=[],
                                    explanation="Native %s (the template asks for a %s, not a specific device)" % (
                                        c.name, spec.function.replace("_", " ")), **base)
        diffs = _differences(spec, c.name)
        what = ", ".join(skipped)
        return DeviceResolution(status="different", chosen=c.name, source=c.source, alternatives=rest, differences=diffs,
                                explanation="%s%s; native %s instead%s" % (
                                    what, " not found", c.name,
                                    (" (" + "; ".join(diffs) + ")") if diffs else ""), **base)
    return DeviceResolution(status="missing", chosen=None, source=None, alternatives=[], differences=[],
                            explanation="None of %s is available here%s" % (
                                ", ".join(names[:6]), "; the track is created empty" if not spec.optional else
                                "; it is optional and is skipped"), **base)


def browser_inventory(browse: Callable[[str, Sequence[str] | None], list[dict[str, Any]]]) -> Inventory:
    """An inventory backed by Live's browser search (exact-name matches count as found)."""
    cache: dict[tuple[str, str], bool] = {}
    cats = {"instrument": ["instruments", "sounds", "user_library", "packs", "plugins"],
            "drum_kit": ["drums", "user_library", "packs"],
            "audio_effect": ["audio_effects", "user_library", "packs", "plugins"],
            "midi_effect": ["midi_effects", "user_library", "packs"]}

    def has(name: str, kind: str) -> bool | None:
        key = (name.lower(), kind)
        if key not in cache:
            try:
                matches = browse(name, cats.get(kind))
            except Exception:  # noqa: BLE001 - a failing search is "unknown", never "found"
                return None
            stem = [str(m.get("name", "")).lower().rsplit(".", 1)[0] for m in matches]
            cache[key] = any(s == name.lower() for s in stem) or any(int(m.get("score", 0)) >= 3 for m in matches)
        return cache[key]
    return has


__all__ = ["Candidate", "DeviceResolution", "Environment", "Inventory", "browser_inventory", "catalog",
           "catalog_entry", "native_alternatives", "ranked_candidates", "resolve"]
