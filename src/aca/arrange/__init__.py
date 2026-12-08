"""Arrangement Engine: section plans from a style's form, with energy curves and role entries.

Forms are genre-specific (club tracks build and drop, songs alternate verse and chorus, jazz
plays head-solos-head, dub loops and mutes, film cues develop through), never one pop template
for everything. Operations are pure: each returns a new list of SectionPlan.
"""

from __future__ import annotations

from typing import Dict, List, Optional, Sequence, Tuple

from aca.contracts.music import SectionPlan

# kind -> role groups that play. Groups: rhythm (drums), perc, low (bass), harmony (chords/keys),
# pad, melody (lead), arp.
KIND_GROUPS: Dict[str, Tuple[str, ...]] = {
    "intro": ("rhythm", "perc", "pad"),
    "groove": ("rhythm", "perc", "low", "harmony", "arp"),
    "build": ("rhythm", "perc", "low", "harmony", "arp", "pad"),
    "drop": ("rhythm", "perc", "low", "harmony", "pad", "melody", "arp"),
    "breakdown": ("pad", "harmony", "melody", "arp"),
    "verse": ("rhythm", "perc", "low", "harmony"),
    "pre_chorus": ("rhythm", "low", "harmony", "pad", "arp"),
    "chorus": ("rhythm", "perc", "low", "harmony", "pad", "melody", "arp"),
    "hook": ("rhythm", "perc", "low", "harmony", "melody", "pad"),
    "bridge": ("low", "harmony", "pad", "melody"),
    "break": ("rhythm", "low"),
    "head": ("rhythm", "perc", "low", "harmony", "melody"),
    "solo": ("rhythm", "perc", "low", "harmony", "melody"),
    "loop": ("rhythm", "perc", "low", "harmony", "pad", "melody", "arp"),
    "dub": ("rhythm", "low", "pad"),
    "development": ("low", "harmony", "pad", "arp", "perc"),
    "climax": ("rhythm", "perc", "low", "harmony", "pad", "melody", "arp"),
    "resolution": ("pad", "harmony", "melody"),
    "outro": ("rhythm", "pad", "low"),
}
ROLE_GROUP = {"drums": "rhythm", "percussion": "perc", "bass": "low", "chords": "harmony", "keys": "harmony",
              "pad": "pad", "lead": "melody", "arp": "arp", "fx": "pad"}

# form -> [(kind, length in units of the style's section_bars, energy)]
FORMS: Dict[str, List[Tuple[str, float, float]]] = {
    "club": [("intro", 1, 0.35), ("groove", 1, 0.6), ("breakdown", 0.5, 0.3), ("build", 0.5, 0.75),
             ("drop", 1, 0.95), ("groove", 1, 0.7), ("outro", 1, 0.35)],
    "pop_song": [("intro", 0.5, 0.35), ("verse", 1, 0.5), ("pre_chorus", 0.5, 0.65), ("chorus", 1, 0.85),
                 ("verse", 1, 0.55), ("pre_chorus", 0.5, 0.7), ("chorus", 1, 0.9), ("bridge", 1, 0.5),
                 ("chorus", 1, 1.0), ("outro", 0.5, 0.35)],
    "verse_hook": [("intro", 0.5, 0.4), ("hook", 1, 0.85), ("verse", 2, 0.6), ("hook", 1, 0.85), ("verse", 2, 0.65),
                   ("hook", 1, 0.9), ("outro", 0.5, 0.4)],
    "loop": [("loop", 1, 0.7), ("dub", 1, 0.5), ("loop", 1, 0.8), ("dub", 1, 0.45)],
    "head_solos": [("intro", 0.25, 0.4), ("head", 1, 0.65), ("solo", 1, 0.75), ("solo", 1, 0.8), ("head", 1, 0.7),
                   ("outro", 0.25, 0.4)],
    "through_composed": [("intro", 1, 0.2), ("development", 1, 0.45), ("build", 1, 0.7), ("climax", 1, 1.0),
                         ("resolution", 1, 0.35)],
}
SHORT_FORMS: Dict[str, List[str]] = {   # 'section' and 'loop' outputs keep the form's character
    "club": ["drop"], "pop_song": ["chorus"], "verse_hook": ["hook"], "loop": ["loop"], "head_solos": ["head"],
    "through_composed": ["climax"],
}
DEFAULT_ENERGY = {kind: e for form in FORMS.values() for kind, _, e in form}


def roles_for(kind: str, roles: Sequence[str], energy: float) -> List[str]:
    groups = KIND_GROUPS.get(kind, KIND_GROUPS["loop"])
    playing = [r for r in roles if ROLE_GROUP.get(r, "pad") in groups]
    if kind == "intro" and not playing and roles:
        playing = [roles[0]]
    if energy < 0.3:                                    # very calm sections thin out further
        playing = [r for r in playing if r not in ("percussion", "arp")] or playing
    return playing or list(roles[:1])


def _place(sections: List[SectionPlan]) -> List[SectionPlan]:
    bar = 0
    out: List[SectionPlan] = []
    counts: Dict[str, int] = {}
    for s in sections:
        counts[s.kind] = counts.get(s.kind, 0) + 1
        out.append(s.model_copy(update={"start_bar": bar}))
        bar += s.bars
    # disambiguate names: verse, verse 2, ...
    seen: Dict[str, int] = {}
    final: List[SectionPlan] = []
    for s in out:
        seen[s.kind] = seen.get(s.kind, 0) + 1
        name = s.kind.replace("_", " ").title() if counts[s.kind] == 1 or seen[s.kind] == 1 else "%s %d" % (
            s.kind.replace("_", " ").title(), seen[s.kind])
        final.append(s.model_copy(update={"name": name}))
    return final


def _bars(unit: int, factor: float, meter_bars_multiple: int = 4) -> int:
    bars = int(round(unit * factor))
    return max(meter_bars_multiple if unit >= meter_bars_multiple else 1, bars - bars % (2 if bars > 2 else 1))


def arrange(form: str, roles: Sequence[str], unit: int = 8, output: str = "song",
            kinds: Optional[Sequence[str]] = None, total_bars: Optional[int] = None) -> List[SectionPlan]:
    """Sections for an output: 'song'/'arrangement'/'template' use the full form; 'loop' one section;
    'section' the requested kinds (or the form's signature section)."""
    if form not in FORMS:
        raise ValueError("Unknown form '%s' (known: %s)" % (form, ", ".join(FORMS)))
    blueprint = FORMS[form]
    if kinds:
        lookup = {k: (f, e) for k, f, e in blueprint}
        items = [(k, lookup.get(k, (1.0, DEFAULT_ENERGY.get(k, 0.6)))[0], lookup.get(k, (1.0, DEFAULT_ENERGY.get(k, 0.6)))[1])
                 for k in kinds]
    elif output in ("song", "arrangement", "template"):
        items = list(blueprint)
    else:
        kind = "loop" if output == "loop" and form in ("loop",) else SHORT_FORMS[form][0]
        if output == "loop":
            kind = "loop"
        items = [(kind, 1.0, max(0.7, DEFAULT_ENERGY.get(kind, 0.7)))]
    sections = [SectionPlan(name=k, kind=k, bars=_bars(unit, f), energy=e, roles=roles_for(k, roles, e))
                for k, f, e in items]
    if total_bars and output in ("loop", "section") and len(sections) == 1:
        sections = [sections[0].model_copy(update={"bars": total_bars})]
    elif total_bars:
        sections = fit_length(sections, total_bars)
    return _place(sections)


def fit_length(sections: List[SectionPlan], total_bars: int) -> List[SectionPlan]:
    """Scale section lengths to about `total_bars`, keeping even bar counts and order."""
    current = sum(s.bars for s in sections)
    if current == 0:
        return sections
    ratio = total_bars / current
    scaled = [s.model_copy(update={"bars": max(2, int(round(s.bars * ratio / 2)) * 2)}) for s in sections]
    return _place(scaled)


# ── edits ────────────────────────────────────────────────────────────────

def extend(sections: List[SectionPlan], name: str, bars: int) -> List[SectionPlan]:
    if bars <= 0:
        raise ValueError("bars must be positive")
    out = [s.model_copy(update={"bars": s.bars + bars}) if s.name == name else s for s in sections]
    if out == sections:
        raise KeyError("No section named '%s'" % name)
    return _place(out)


def insert(sections: List[SectionPlan], kind: str, bars: int, after: Optional[str], roles: Sequence[str],
           energy: Optional[float] = None) -> List[SectionPlan]:
    e = DEFAULT_ENERGY.get(kind, 0.6) if energy is None else energy
    new = SectionPlan(name=kind, kind=kind, bars=bars, energy=e, roles=roles_for(kind, roles, e))
    if after is None:
        return _place([new, *sections])
    idx = next((i for i, s in enumerate(sections) if s.name == after), None)
    if idx is None:
        raise KeyError("No section named '%s'" % after)
    return _place([*sections[: idx + 1], new, *sections[idx + 1:]])


def remove(sections: List[SectionPlan], name: str) -> List[SectionPlan]:
    out = [s for s in sections if s.name != name]
    if len(out) == len(sections):
        raise KeyError("No section named '%s'" % name)
    return _place(out)


def add_role(sections: List[SectionPlan], role: str, kinds: Optional[Sequence[str]] = None) -> List[SectionPlan]:
    return [s.model_copy(update={"roles": [*s.roles, role]}) if role not in s.roles and (kinds is None or s.kind in kinds)
            else s for s in sections]


def remove_role(sections: List[SectionPlan], role: str, kinds: Optional[Sequence[str]] = None) -> List[SectionPlan]:
    return [s.model_copy(update={"roles": [r for r in s.roles if r != role] or s.roles})
            if kinds is None or s.kind in kinds else s for s in sections]


def simplify(sections: List[SectionPlan], max_roles: int = 3) -> List[SectionPlan]:
    """Keep the most structural roles per section (rhythm, low end, harmony first)."""
    priority = ["drums", "bass", "chords", "keys", "pad", "lead", "percussion", "arp", "fx"]
    return [s.model_copy(update={"roles": sorted(s.roles, key=lambda r: priority.index(r) if r in priority else 99)[:max_roles]})
            for s in sections]


def vary(sections: List[SectionPlan], name: str, note: str = "variation") -> List[SectionPlan]:
    """Mark a section to get varied patterns (new seed) instead of repeating its kind's patterns."""
    out = [s.model_copy(update={"notes": (s.notes + "; " if s.notes else "") + note}) if s.name == name else s
           for s in sections]
    if out == sections:
        raise KeyError("No section named '%s'" % name)
    return out


def energy_curve(sections: Sequence[SectionPlan]) -> List[Tuple[str, float]]:
    return [(s.name, s.energy) for s in sections]


def total_bars(sections: Sequence[SectionPlan]) -> int:
    return sum(s.bars for s in sections)
