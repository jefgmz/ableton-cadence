"""Genre Knowledge Engine: style profiles as data, subgenre inheritance, hybrid blending and
user-defined styles.

A profile describes conventions (tempo, meter, rhythm rules, roles and their sound/pattern
styles, harmony grammar, arrangement form, production techniques). Conventions are defaults
to depart from, not rules: generation reads them, validation reports deviations as notes.

Profiles never reference songs or artists; references in an intent only steer these attributes.
"""

from __future__ import annotations

import copy
import json
import re
from importlib import resources
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from aca.rhythm import DRUMS, KICK_RULES, SNARE_RULES
from aca.theory.core import SCALES
from aca.theory.harmony import FIXED, GRAMMARS

Profile = Dict[str, Any]
REQUIRED = ("id", "name", "tempo", "meter", "rhythm", "roles", "harmony", "arrangement")
FORMS = ("club", "pop_song", "verse_hook", "loop", "head_solos", "through_composed")
HAT_DENSITIES = ("none", "quarter", "eighth", "sixteenth", "offbeat")
EXTENSIONS = ("triads", "sevenths", "extended")
_EXT_RANK = {e: i for i, e in enumerate(EXTENSIONS)}


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower().replace("&", "n")).strip("_")


def deep_merge(base: Profile, override: Profile) -> Profile:
    """Dicts merge recursively; lists and scalars in `override` replace the base value."""
    out = copy.deepcopy(base)
    for key, value in override.items():
        current = out.get(key)
        if isinstance(current, dict) and isinstance(value, dict):
            out[key] = deep_merge(current, value)  # type: ignore[arg-type]
        else:
            out[key] = copy.deepcopy(value)
    return out


def validate_profile(profile: Profile) -> List[str]:
    """Structural and vocabulary errors (empty list means usable)."""
    errors = ["missing '%s'" % k for k in REQUIRED if k not in profile]
    if errors:
        return errors
    lo, hi = profile["tempo"].get("range", [0, 0])
    typical = profile["tempo"].get("typical", 0)
    if not 20 <= lo <= typical <= hi <= 300:
        errors.append("tempo must satisfy 20 <= low <= typical <= high <= 300 (got %s, %s)" % ([lo, hi], typical))
    meter = profile["meter"]
    if len(meter) != 2 or meter[1] not in (2, 4, 8, 16) or not 1 <= meter[0] <= 15:
        errors.append("meter must be [numerator, 2|4|8|16]")
    rhythm = profile["rhythm"]
    if rhythm.get("kick", "backbeat") not in KICK_RULES:
        errors.append("unknown kick rule '%s'" % rhythm.get("kick"))
    if rhythm.get("snare", "backbeat") not in SNARE_RULES:
        errors.append("unknown snare rule '%s'" % rhythm.get("snare"))
    if rhythm.get("hats", "eighth") not in HAT_DENSITIES:
        errors.append("unknown hat density '%s'" % rhythm.get("hats"))
    if not 0 <= float(rhythm.get("swing", 0)) <= 1:
        errors.append("swing must be 0..1")
    if float(rhythm.get("swing_unit", 0.25)) not in (0.25, 0.5):
        errors.append("swing_unit must be 0.25 (sixteenths) or 0.5 (eighths)")
    for role, offset in dict(rhythm.get("pocket") or {}).items():
        if not -0.05 <= float(offset) <= 0.05:
            errors.append("pocket for %s must be within ±0.05 beats" % role)
    harmony = profile["harmony"]
    if harmony.get("style") not in GRAMMARS and harmony.get("style") not in FIXED:
        errors.append("unknown harmony style '%s'" % harmony.get("style"))
    for scale in harmony.get("scales", []):
        if scale not in SCALES:
            errors.append("unknown scale '%s'" % scale)
    if harmony.get("extensions", "triads") not in EXTENSIONS:
        errors.append("extensions must be one of %s" % ", ".join(EXTENSIONS))
    if profile["arrangement"].get("form") not in FORMS:
        errors.append("unknown form '%s' (known: %s)" % (profile["arrangement"].get("form"), ", ".join(FORMS)))
    for perc in rhythm.get("percussion", []):
        if perc.get("voice") not in DRUMS:
            errors.append("unknown percussion voice '%s'" % perc.get("voice"))
        steps = str(perc.get("steps", "")).replace(" ", "").replace("|", "")
        if steps and set(steps) - set("Xxo."):
            errors.append("percussion steps use X x o . only (%s)" % perc.get("voice"))
        if not steps and not 0 <= int(perc.get("hits", -1)) <= 16:
            errors.append("percussion '%s' needs hits (0-16) or steps" % perc.get("voice"))
    if not profile["roles"]:
        errors.append("a style needs at least one role")
    return errors


class StyleLibrary:
    """Built-in families plus optional user directories (user styles win on id clashes)."""

    def __init__(self, extra_dirs: Sequence[Path] = ()) -> None:
        self.families: Dict[str, Profile] = {}
        self.user_ids: set[str] = set()
        self.load_errors: Dict[str, List[str]] = {}
        root = resources.files("aca") / "data" / "styles"
        for entry in sorted(root.iterdir(), key=lambda e: e.name):
            if entry.name.endswith(".json"):
                self._add(json.loads(entry.read_text(encoding="utf-8")), user=False)
        for directory in extra_dirs:
            for path in sorted(Path(directory).glob("*.json")) if Path(directory).is_dir() else []:
                try:
                    self._add(json.loads(path.read_text(encoding="utf-8")), user=True)
                except (ValueError, OSError) as exc:
                    self.load_errors[path.name] = [str(exc)]

    def _add(self, raw: Profile, user: bool) -> None:
        profile = self._expand_base(raw)
        errors = validate_profile(profile)
        if errors:
            self.load_errors[str(raw.get("id", "?"))] = errors
            return
        profile.setdefault("subgenres", {})
        profile.setdefault("aliases", [])
        profile.setdefault("production", [])
        self.families[profile["id"]] = profile
        if user:
            self.user_ids.add(profile["id"])

    def _expand_base(self, raw: Profile) -> Profile:
        """User styles may say {"base": "house", "subgenre_of": ...} and override only what differs."""
        base_id = raw.get("base")
        if not base_id:
            return copy.deepcopy(raw)
        base = self.resolve(str(base_id))
        merged = deep_merge({k: v for k, v in base.items() if k not in ("subgenres", "aliases", "id", "name")}, raw)
        merged.pop("base", None)
        merged.setdefault("subgenres", {})
        return merged

    # ── lookup ───────────────────────────────────────────────────────────

    def names(self) -> Dict[str, List[str]]:
        return {fid: sorted(p["subgenres"]) for fid, p in sorted(self.families.items())}

    def _vocabulary(self) -> List[Tuple[str, str, Optional[str]]]:
        """(phrase, family, subgenre) longest-first, so 'deep house' beats 'house'."""
        vocab: List[Tuple[str, str, Optional[str]]] = []
        for fid, p in self.families.items():
            for phrase in [fid, p["name"], *p["aliases"]]:
                vocab.append((phrase.lower().replace("_", " "), fid, None))
            for sid, sub in p["subgenres"].items():
                for phrase in [sid, sub.get("name", sid), *sub.get("aliases", [])]:
                    vocab.append((phrase.lower().replace("_", " "), fid, sid))
        return sorted(vocab, key=lambda v: (-len(v[0]), v[2] is None))

    def find_all(self, text: str) -> List[Tuple[str, Optional[str]]]:
        """Every style mentioned in free text, in order of appearance, without overlaps."""
        lowered = " " + re.sub(r"[^a-z0-9&+\-' ]+", " ", text.lower()).replace("-", " ") + " "
        taken: List[Tuple[int, int]] = []
        found: List[Tuple[int, str, Optional[str]]] = []
        for phrase, fid, sid in self._vocabulary():
            phrase = phrase.replace("-", " ")
            for m in re.finditer(r"(?<=[ ])" + re.escape(phrase) + r"(?=[ ])", lowered):
                span = (m.start(), m.end())
                if any(a < span[1] and span[0] < b for a, b in taken):
                    continue
                taken.append(span)
                found.append((m.start(), fid, sid))
        seen: set[Tuple[str, Optional[str]]] = set()
        out: List[Tuple[str, Optional[str]]] = []
        for _, fid, sid in sorted(found):
            if (fid, sid) not in seen:
                seen.add((fid, sid))
                out.append((fid, sid))
        return out

    def find(self, text: str) -> Optional[Tuple[str, Optional[str]]]:
        hits = self.find_all(text)
        return hits[0] if hits else None

    def resolve(self, family: str, subgenre: Optional[str] = None) -> Profile:
        """A family, or a subgenre merged over its family. Accepts names and aliases too."""
        fid = family if family in self.families else None
        if fid is None:
            hit = self.find(family)
            if hit is None:
                raise KeyError("Unknown style '%s' (known: %s)" % (family, ", ".join(sorted(self.families))))
            fid, subgenre = hit[0], subgenre or hit[1]
        profile = self.families[fid]
        resolved = {k: copy.deepcopy(v) for k, v in profile.items() if k != "subgenres"}
        resolved["family"] = fid
        resolved["subgenre"] = None
        resolved["subgenres_available"] = sorted(profile["subgenres"])
        if subgenre:
            sid = subgenre if subgenre in profile["subgenres"] else slug(subgenre)
            if sid not in profile["subgenres"]:
                raise KeyError("'%s' has no subgenre '%s' (known: %s)" % (fid, subgenre, ", ".join(sorted(profile["subgenres"]))))
            sub = profile["subgenres"][sid]
            resolved = deep_merge(resolved, {k: v for k, v in sub.items() if k != "aliases"})
            # a subgenre can drop a family role with null (salsa has no drum kit: the percussion is the groove)
            resolved["roles"] = {k: v for k, v in resolved["roles"].items() if v is not None}
            resolved["production"] = list(profile.get("production", [])) + [
                p for p in sub.get("production", []) if p not in profile.get("production", [])]
            resolved["id"] = "%s/%s" % (fid, sid)
            resolved["subgenre"] = sid
        return resolved


def blend(primary: Profile, secondary: Profile, weight: float = 0.35) -> Profile:
    """Hybrid style: `primary` keeps its groove skeleton, `secondary` colors it by `weight` (0..1).

    - tempo: typical value interpolated, range the overlap (or primary's when disjoint)
    - rhythm: kick/snare from the primary; swing interpolated; percussion layers combined
    - harmony: the secondary grammar wins when weight >= 0.5; extensions take the richer side
    - roles: primary roles, secondary's sounds preferred first when weight >= 0.5, plus its extra roles
    - production notes: both, primary first
    """
    w = max(0.0, min(1.0, weight))
    out = copy.deepcopy(primary)
    out["id"] = "%s+%s" % (primary["id"], secondary["id"])
    out["name"] = "%s + %s" % (primary["name"], secondary["name"])
    out["hybrid_of"] = [primary["id"], secondary["id"]]
    out["blend_weight"] = round(w, 2)

    p_lo, p_hi = primary["tempo"]["range"]
    s_lo, s_hi = secondary["tempo"]["range"]
    lo, hi = max(p_lo, s_lo), min(p_hi, s_hi)
    rng = [lo, hi] if lo <= hi else [p_lo, p_hi]
    typical = primary["tempo"]["typical"] * (1 - w) + secondary["tempo"]["typical"] * w
    out["tempo"] = {"range": rng, "typical": int(round(min(max(typical, rng[0]), rng[1])))}

    rhythm = out["rhythm"]
    rhythm["swing"] = round(float(primary["rhythm"].get("swing", 0)) * (1 - w)
                            + float(secondary["rhythm"].get("swing", 0)) * w, 2)
    voices = {p["voice"] for p in rhythm.get("percussion", [])}
    rhythm["percussion"] = list(rhythm.get("percussion", [])) + [
        p for p in secondary["rhythm"].get("percussion", []) if p["voice"] not in voices]
    rhythm["feel"] = list(dict.fromkeys(list(rhythm.get("feel", [])) + list(secondary["rhythm"].get("feel", []))))

    if w >= 0.5:
        out["harmony"]["style"] = secondary["harmony"]["style"]
        out["harmony"]["scales"] = list(secondary["harmony"].get("scales", out["harmony"].get("scales", [])))
    ext_p = primary["harmony"].get("extensions", "triads")
    ext_s = secondary["harmony"].get("extensions", "triads")
    out["harmony"]["extensions"] = ext_p if _EXT_RANK[ext_p] >= _EXT_RANK[ext_s] else ext_s

    for role, spec in secondary["roles"].items():
        if role not in out["roles"]:
            out["roles"][role] = copy.deepcopy(spec)
        elif w >= 0.5:
            sounds = list(spec.get("sound", [])) + [s for s in out["roles"][role].get("sound", []) if s not in spec.get("sound", [])]
            out["roles"][role]["sound"] = sounds
            if role not in ("drums", "bass") and "style" in spec:
                out["roles"][role]["style"] = spec["style"]
    out["production"] = list(primary.get("production", [])) + [
        p for p in secondary.get("production", []) if p not in primary.get("production", [])]
    return out


def describe(profile: Profile) -> Dict[str, Any]:
    """Compact, human-facing summary (for tools and explanations)."""
    return {
        "id": profile["id"], "name": profile["name"],
        "tempo": profile["tempo"], "meter": profile["meter"],
        "groove": {k: profile["rhythm"].get(k) for k in ("kick", "snare", "hats", "swing", "feel")},
        "roles": {r: s.get("style", "") for r, s in profile["roles"].items()},
        "harmony": profile["harmony"], "form": profile["arrangement"]["form"],
        "production": profile.get("production", []),
        "subgenres": profile.get("subgenres_available", sorted(profile.get("subgenres", {}))),
        "hybrid_of": profile.get("hybrid_of"),
    }


def all_role_styles(library: StyleLibrary) -> Dict[str, set[str]]:
    """Every (role -> pattern style) a library uses, resolved through subgenres (for generator coverage)."""
    used: Dict[str, set[str]] = {}
    for fid, family in library.families.items():
        for sid in [None, *family["subgenres"]]:
            for role, spec in library.resolve(fid, sid)["roles"].items():
                if "style" in spec:
                    used.setdefault(role, set()).add(str(spec["style"]))
    return used


def iter_profiles(library: StyleLibrary) -> Iterable[Profile]:
    for fid, family in library.families.items():
        yield library.resolve(fid)
        for sid in family["subgenres"]:
            yield library.resolve(fid, sid)


_cache: Dict[str, StyleLibrary] = {}


def library() -> StyleLibrary:
    """The built-in library (cached). User styles: StyleLibrary(extra_dirs=[...])."""
    if "default" not in _cache:
        _cache["default"] = StyleLibrary()
    return _cache["default"]
