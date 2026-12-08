"""Template storage: versioned, validated libraries (built-in, user, community, imported).

- Built-in v2 templates: data/template_library/{genre,workflow}/*.json
- v1 files saved by earlier versions (in the user folder) load through upgrade_v1.
- User templates: <user templates dir>/*.json with "format": "aca.template".
- Community templates: <user templates dir>/community/*.json. Read-only here and validated
  like everything else; a template is data and is never executed.
- Presets (saved build options): <user templates dir>/presets/*.json.

Every file is validated on load; a bad file is reported in `errors` and never blocks the rest.
"""

from __future__ import annotations

import copy
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

from pydantic import ValidationError

from aca.contracts.templates import FORMAT, SCHEMA_VERSION, Preset, TemplateDoc, TemplateOptions
from aca.theory.core import bar_length_beats, normalize_scale, note_to_pc, parse_progression

BUILTIN_DIR = Path(__file__).resolve().parent.parent / "data" / "template_library"


class LibraryError(ValueError):
    pass


def slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", str(name).strip().lower()).strip("_")
    if not s:
        raise LibraryError("Template name is empty")
    return s


def _first_error(e: ValidationError) -> str:
    errs = e.errors()
    parts = ["%s: %s" % (".".join(str(x) for x in err["loc"]) or "template", err["msg"]) for err in errs[:3]]
    return "; ".join(parts) + (" (and %d more)" % (len(errs) - 3) if len(errs) > 3 else "")


def parse(data: Dict[str, Any]) -> TemplateDoc:
    """Validate a v2 document (or upgrade a v1 spec). Raises LibraryError with a readable reason."""
    if not isinstance(data, dict):  # pyright: ignore[reportUnnecessaryIsInstance]
        raise LibraryError("A template must be a JSON object")
    raw = {k: v for k, v in data.items() if not str(k).startswith("_")}
    if raw.get("format") != FORMAT:
        return upgrade_v1(raw)
    version = int(raw.get("schema_version", 0))
    if version > SCHEMA_VERSION:
        raise LibraryError("Template schema %d is newer than this version understands (%d); update the assistant"
                           % (version, SCHEMA_VERSION))
    try:
        doc = TemplateDoc.model_validate(raw)
    except ValidationError as e:
        raise LibraryError("Invalid template '%s': %s" % (raw.get("id") or raw.get("name"), _first_error(e)))
    problems = check(doc)
    if problems:
        raise LibraryError("Invalid template '%s': %s" % (doc.id, "; ".join(problems[:5])))
    return doc


def check(doc: TemplateDoc) -> List[str]:
    """Cross-field rules the schema alone cannot express (empty list = valid)."""
    from aca import patterns as pl
    from aca.theory.core import chord_from_numeral
    problems: List[str] = []
    lib = pl.library()
    meter = (int(doc.time_signature[0]), int(doc.time_signature[1]))
    try:
        bar_length_beats(*meter)
    except ValueError as e:
        problems.append(str(e))
    groups = [g.name for g in doc.groups]
    returns = [r.name for r in doc.returns]
    sections = [s.name for s in doc.sections]
    tracks = [t.name for t in doc.tracks]
    for label, names in (("group", groups), ("return", returns), ("section", sections), ("track", tracks)):
        dupes = sorted({n for n in names if names.count(n) > 1})
        if dupes:
            problems.append("duplicate %s names: %s" % (label, ", ".join(dupes)))
    if doc.key is not None:
        try:
            note_to_pc(doc.key.root)
            normalize_scale(doc.key.scale)
        except ValueError as e:
            problems.append(str(e))
        else:
            for numeral in doc.progression:
                try:
                    chord_from_numeral(numeral, doc.key.root, doc.key.scale)
                except ValueError as e:
                    problems.append(str(e))
    for t in doc.tracks:
        if t.group and t.group not in groups:
            problems.append("track %s is in unknown group '%s'" % (t.name, t.group))
        for send in t.mixer.sends:
            if send not in returns:
                problems.append("track %s sends to unknown return '%s'" % (t.name, send))
        for sec in t.clips:
            if sec not in sections:
                problems.append("track %s has a clip for unknown section '%s'" % (t.name, sec))
        clips = [c for c in [t.clip, *t.clips.values()] if c is not None]
        if clips and t.type != "midi":
            problems.append("track %s is audio and cannot hold MIDI clips" % t.name)
        for c in clips:
            if c.source != "pattern" or c.pattern is None:
                continue
            if c.pattern not in lib.patterns:
                problems.append("track %s uses unknown pattern '%s'" % (t.name, c.pattern))
                continue
            p = lib.patterns[c.pattern]
            if not pl.supports_meter(p, meter):
                problems.append("track %s: pattern %s is not written for %d/%d" % (t.name, c.pattern, *meter))
            if p["role"] not in pl.compatible_roles(t.role):
                problems.append("track %s (%s) cannot play a %s pattern (%s)" % (t.name, t.role, p["role"], c.pattern))
            if c.variation not in p["variations"]:
                problems.append("track %s: pattern %s has no variation '%s'" % (t.name, c.pattern, c.variation))
    for s in doc.sections:
        for name in s.tracks or []:
            if name not in tracks:
                problems.append("section %s lists unknown track '%s'" % (s.name, name))
    for r in doc.routing:
        for end in (r.source, r.target):
            if end not in tracks and end not in groups and end != "Master" and not end.startswith(("Ext.", "Resampling")):
                problems.append("route %s %s -> %s names an unknown track" % (r.kind, r.source, r.target))
    if doc.level not in doc.levels:
        problems.append("level '%s' is not among the supported levels" % doc.level)
    return problems


# ── v1 -> v2 ─────────────────────────────────────────────────────────────

_FX_FUNCTION = (("reverb", "reverb"), ("delay", "delay"), ("echo", "delay"), ("glue", "bus_compressor"),
                ("compress", "compressor"), ("eq", "eq"), ("filter", "filter"), ("saturat", "saturation"),
                ("limit", "limiter"), ("chorus", "chorus"), ("utility", "utility"), ("drum buss", "drum_bus"))
_PART_FUNCTION = {"drums": "drum_kit", "bass": "synth_bass", "chords": "keys", "lead": "lead", "notes": "keys"}


def _v1_device(raw: Any, kind: str, function: str) -> Dict[str, Any]:
    if isinstance(raw, str):
        raw = {"name": raw}
    spec: Dict[str, Any] = dict(raw or {})
    names: Any = spec.get("candidates") or spec.get("name") or []
    names = [names] if isinstance(names, str) else [str(n) for n in names]
    if kind == "audio_effect":
        low = " ".join(names).lower()
        function = next((f for word, f in _FX_FUNCTION if word in low), "utility")
    return {"kind": kind, "function": function, "preferred": names, "params": dict(spec.get("params") or {})}


def upgrade_v1(spec: Dict[str, Any]) -> TemplateDoc:
    """A v1 build spec as a v2 template. Generated v1 parts are rendered once into notes clips."""
    from aca.templates import engine
    try:
        engine.validate_spec(spec)
    except engine.TemplateError as e:
        raise LibraryError("Invalid v1 template '%s': %s" % (spec.get("name"), e))
    sig = spec.get("time_signature") or [4, 4]
    sections = spec["sections"]
    tracks: List[Dict[str, Any]] = []
    raw_tracks: List[Dict[str, Any]] = list(spec.get("tracks", []))
    for i, t in enumerate(raw_tracks):
        part: Dict[str, Any] = dict(t.get("part") or {})
        instrument: Any = t.get("instrument")
        category = str(instrument.get("category", "")) if isinstance(instrument, dict) else ""  # pyright: ignore[reportUnknownMemberType, reportUnknownArgumentType]
        kind = "drum_kit" if "drums" in category or part.get("kind") == "drums" else "instrument"
        role = {"drums": "drums", "bass": "bass", "chords": "chords", "lead": "lead"}.get(str(part.get("kind")), "keys")
        entry: Dict[str, Any] = {"name": t["name"], "role": role, "type": t.get("type", "midi"),
                                 "color_index": t.get("color_index"),
                                 "effects": [_v1_device(fx, "audio_effect", "") for fx in t.get("effects", [])]}
        if t.get("instrument"):
            entry["instrument"] = _v1_device(t["instrument"], kind, "drum_kit" if kind == "drum_kit" else
                                             _PART_FUNCTION.get(str(part.get("kind")), "keys"))
        mixer: Dict[str, Any] = dict(t.get("mixer") or {})
        raw_sends: Dict[str, Any] = dict(mixer.get("sends") or {})
        fields: Dict[str, Any] = {"volume": mixer.get("volume"), "pan": mixer.get("pan"),
                                  "sends": {str(k): float(v) for k, v in raw_sends.items()}}
        entry["mixer"] = {k: v for k, v in fields.items() if v is not None}
        clips: Dict[str, Any] = {}
        for s_i, section in enumerate(sections):
            p = engine._section_part(t, section)  # pyright: ignore[reportPrivateUsage]
            if not p:
                clips[section["name"]] = None
                continue
            notes, _ = engine.render_part_notes(p, spec, section, int(spec.get("seed", 0)) + 31 * i + s_i)
            clips[section["name"]] = {"source": "notes", "notes": notes, "guide": bool(section.get("guide"))} if notes else None
        if part:
            entry["clips"] = clips
        tracks.append(entry)
    key = {"root": spec["key"], "scale": normalize_scale(spec.get("scale", "major"))} if spec.get("key") else None
    doc: Dict[str, Any] = {
        "id": slug(spec["name"]), "name": str(spec["name"]).replace("_", " ").title(), "version": "1.0.0",
        "description": spec.get("description") or "Template", "category": "genre",
        "genre": spec.get("genre"), "tempo": {"bpm": float(spec.get("tempo") or 120)},
        "time_signature": [int(sig[0]), int(sig[1])], "key": key,
        "progression": parse_progression(spec["progression"]) if spec.get("progression") else [],
        "bars_per_chord": float(spec.get("bars_per_chord", 1)), "seed": int(spec.get("seed", 0)),
        "sections": [{"name": s["name"], "bars": int(round(float(s["bars"]))), "vary": False,
                      **({"color_index": s["color_index"]} if "color_index" in s else {})} for s in sections],
        "returns": [{"name": r["name"], "volume": r.get("volume"),
                     "effects": [_v1_device(fx, "audio_effect", "") for fx in r.get("effects", [])]}
                    for r in spec.get("returns", [])],
        "tracks": tracks, "tags": ["v1"],
        "production_notes": ["Upgraded from a v1 template: clips are fixed notes, so key and progression "
                             "options do not re-render them."],
    }
    try:
        return TemplateDoc.model_validate(doc)
    except ValidationError as e:
        raise LibraryError("v1 template '%s' could not be upgraded: %s" % (spec.get("name"), _first_error(e)))


# ── libraries ────────────────────────────────────────────────────────────

@dataclass
class Entry:
    doc: TemplateDoc
    source: str
    path: Optional[Path]


def _user_dir() -> Path:
    from aca.paths import user_templates_dir
    return user_templates_dir()


MAX_IMPORT_BYTES = 2 * 1024 * 1024


class TemplateLibrary:
    def __init__(self, user_dir: Optional[Path] = None):
        self.user_dir = user_dir if user_dir is not None else _user_dir()
        self.entries: Dict[str, Entry] = {}
        self.errors: List[str] = []
        for path in sorted(BUILTIN_DIR.glob("*/*.json")):
            self._load(path, "builtin")
        builtin_ids = set(self.entries)
        for path in sorted(self.user_dir.glob("*.json")) if self.user_dir.is_dir() else []:
            self._load(path, "user", protect=builtin_ids)
        community = self.user_dir / "community"
        for path in sorted(community.glob("*.json")) if community.is_dir() else []:
            self._load(path, "community", protect=set(self.entries))

    def _load(self, path: Path, source: str, rename_on_clash: Optional[set[str]] = None,
              protect: Optional[set[str]] = None) -> None:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            doc = parse(data)
        except (OSError, ValueError) as e:
            self.errors.append("%s: %s" % (path.name, e))
            return
        if rename_on_clash and doc.id in rename_on_clash:
            doc = doc.model_copy(update={"id": doc.id + "_classic", "name": doc.name + " (classic)"})
        if protect and doc.id in protect:
            self.errors.append("%s: id '%s' is already taken by a %s template; skipped" % (
                path.name, doc.id, self.entries[doc.id].source))
            return
        self.entries[doc.id] = Entry(doc, source, path)

    # ── lookup ──
    def get(self, name: str) -> TemplateDoc:
        return self.entry(name).doc.model_copy(deep=True)

    def entry(self, name: str) -> Entry:
        key = slug(name)
        if key in self.entries:
            return self.entries[key]
        for e in self.entries.values():
            if slug(e.doc.name) == key:
                return e
        matches = [e for e in self.entries.values() if e.doc.genre == key or e.doc.id.startswith(key)]
        if matches:
            return sorted(matches, key=lambda e: (e.doc.tags == ["v1"], e.doc.id))[0]
        raise LibraryError("Template '%s' not found. Available: %s" % (name, ", ".join(sorted(self.entries))))

    def list(self, category: Optional[str] = None, genre: Optional[str] = None,
             level: Optional[str] = None) -> List[Dict[str, Any]]:
        rows: List[Dict[str, Any]] = []
        for e in sorted(self.entries.values(), key=lambda e: (e.doc.category, e.doc.id)):
            d = e.doc
            if category and d.category != category:
                continue
            if genre and genre not in (d.genre, d.subgenre) and genre not in d.tags:
                continue
            if level and level not in d.levels:
                continue
            rows.append(summary(d, e.source))
        return rows

    # ── writing (user templates only) ──
    def _check_user_id(self, doc_id: str, overwrite: bool) -> Path:
        existing = self.entries.get(doc_id)
        if existing is not None and existing.source != "user":
            raise LibraryError("'%s' is a %s template and cannot be replaced; save it under a new name" % (
                doc_id, existing.source))
        path = self.user_dir / ("%s.json" % doc_id)
        if path.exists() and not overwrite:
            raise LibraryError("User template '%s' already exists (pass overwrite=true)" % doc_id)
        return path

    def save(self, doc: TemplateDoc, overwrite: bool = False, source: str = "user") -> Path:
        doc = parse(doc.model_dump(mode="json"))          # round-trip validation
        path = self._check_user_id(doc.id, overwrite)
        self.user_dir.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(export(doc), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        self.entries[doc.id] = Entry(doc, source, path)
        return path

    def duplicate(self, name: str, new_name: str, overwrite: bool = False) -> TemplateDoc:
        src = self.get(name)
        copy_doc = src.model_copy(update={"id": slug(new_name), "name": new_name, "version": "1.0.0",
                                          "derived_from": "%s@%s" % (src.id, src.version),
                                          "tags": [t for t in src.tags if t != "v1"]}, deep=True)
        self.save(copy_doc, overwrite=overwrite)
        return copy_doc

    def customize(self, name: str, patch: Dict[str, Any], save_as: str, overwrite: bool = False) -> TemplateDoc:
        """A new user template: the original with top-level fields replaced and tracks patched by name."""
        src = self.get(name).model_dump(mode="json")
        patch = copy.deepcopy(patch)
        track_patch = patch.pop("tracks", None)
        for k in ("id", "format", "schema_version", "derived_from"):
            patch.pop(k, None)
        src.update(patch)
        if isinstance(track_patch, dict):
            tracks: List[Dict[str, Any]] = src["tracks"]
            for tname, tp in track_patch.items():  # pyright: ignore[reportUnknownVariableType]
                idx = next((i for i, t in enumerate(tracks) if str(t["name"]).lower() == str(tname).lower()), None)  # pyright: ignore[reportUnknownArgumentType]
                if tp is None:
                    if idx is not None:
                        gone = str(tracks.pop(idx)["name"])
                        for sec in src["sections"]:
                            if sec.get("tracks") is not None:
                                sec["tracks"] = [n for n in sec["tracks"] if n != gone]
                        src["routing"] = [r for r in src.get("routing", []) if gone not in (r["source"], r["target"])]
                elif idx is None:
                    tracks.append(dict(tp, name=tp.get("name", tname)))  # pyright: ignore[reportUnknownArgumentType, reportUnknownMemberType]
                else:
                    tracks[idx] = {**tracks[idx], **tp}
        elif isinstance(track_patch, list):
            src["tracks"] = track_patch
        major, minor, _ = (int(x) for x in str(src.get("version", "1.0.0")).split("."))
        src.update({"id": slug(save_as), "name": save_as, "version": "%d.%d.0" % (major, minor + 1),
                    "derived_from": "%s@%s" % (self.get(name).id, self.get(name).version)})
        doc = parse(src)
        self.save(doc, overwrite=overwrite)
        return doc

    def import_template(self, data: Union[Dict[str, Any], str, Path], overwrite: bool = False,
                        rename: Optional[str] = None) -> TemplateDoc:
        """Validate and add a template from JSON text, a dict or a file. Never executes anything."""
        if isinstance(data, Path) or (isinstance(data, str) and not data.lstrip().startswith("{")):
            path = Path(data).expanduser()
            # Only template files: a model asked to "import" ~/.ssh/config or a 2 GB file gets a plain refusal.
            if path.suffix.lower() != ".json" or not path.is_file():
                raise LibraryError("%s is not a .json template file" % path.name)
            if path.stat().st_size > MAX_IMPORT_BYTES:
                raise LibraryError("%s is larger than %d MB; a template is a small JSON file" % (
                    path.name, MAX_IMPORT_BYTES // (1024 * 1024)))
            data = json.loads(path.read_text(encoding="utf-8"))
        elif isinstance(data, str):
            data = json.loads(data)
        doc = parse(data)  # pyright: ignore[reportArgumentType]
        if rename:
            doc = doc.model_copy(update={"id": slug(rename), "name": rename})
        self.save(doc, overwrite=overwrite, source="imported")
        return doc

    def delete(self, name: str) -> Path:
        e = self.entry(name)
        if e.source not in ("user", "imported") or e.path is None:
            raise LibraryError("Only your own templates can be deleted ('%s' is %s)" % (e.doc.id, e.source))
        e.path.unlink()
        self.entries.pop(e.doc.id, None)
        return e.path

    # ── presets ──
    @property
    def presets_dir(self) -> Path:
        return self.user_dir / "presets"

    def save_preset(self, preset: Preset, overwrite: bool = False) -> Path:
        self.get(preset.template)                       # the template must exist
        path = self.presets_dir / ("%s.json" % slug(preset.name))
        if path.exists() and not overwrite:
            raise LibraryError("Preset '%s' already exists (pass overwrite=true)" % preset.name)
        self.presets_dir.mkdir(parents=True, exist_ok=True)
        path.write_text(preset.model_dump_json(indent=2, exclude_defaults=False) + "\n", encoding="utf-8")
        return path

    def presets(self) -> List[Preset]:
        out: List[Preset] = []
        for path in sorted(self.presets_dir.glob("*.json")) if self.presets_dir.is_dir() else []:
            try:
                out.append(Preset.model_validate_json(path.read_text(encoding="utf-8")))
            except (OSError, ValidationError) as e:
                self.errors.append("preset %s: %s" % (path.name, e))
        return out

    def preset(self, name: str) -> Preset:
        key = slug(name)
        for p in self.presets():
            if slug(p.name) == key:
                return p
        raise LibraryError("No preset named '%s'" % name)


def export(doc: TemplateDoc) -> Dict[str, Any]:
    """The portable JSON form: format header first, defaults omitted where they add nothing."""
    data = doc.model_dump(mode="json", exclude_none=True)
    return {"format": FORMAT, "schema_version": SCHEMA_VERSION, **{k: v for k, v in data.items()
                                                                   if k not in ("format", "schema_version")}}


def summary(doc: TemplateDoc, source: str = "") -> Dict[str, Any]:
    return {"id": doc.id, "name": doc.name, "version": doc.version, "category": doc.category, "genre": doc.genre,
            "subgenre": doc.subgenre, "mood": doc.mood, "level": doc.level, "levels": doc.levels,
            "tempo": doc.tempo.bpm if doc.tempo.bpm is not None else list(doc.tempo.range or ()),
            "time_signature": list(doc.time_signature), "key": doc.key.model_dump() if doc.key else None,
            "groups": [g.name for g in doc.groups], "tracks": len(doc.tracks),
            "sections": [s.name for s in doc.sections], "source": source, "description": doc.description}


def merge_options(*layers: Optional[TemplateOptions | Dict[str, Any]]) -> TemplateOptions:
    """Later layers win field by field (a preset, then explicit options)."""
    merged: Dict[str, Any] = {}
    for layer in layers:
        if layer is None:
            continue
        data = layer.model_dump(exclude_unset=True) if isinstance(layer, TemplateOptions) else dict(layer)
        merged.update(data)
    try:
        return TemplateOptions.model_validate(merged)
    except ValidationError as e:
        raise LibraryError("Invalid options: %s" % _first_error(e))


__all__ = ["BUILTIN_DIR", "Entry", "check", "LibraryError", "TemplateLibrary", "export", "merge_options", "parse", "slug",
           "summary", "upgrade_v1"]
