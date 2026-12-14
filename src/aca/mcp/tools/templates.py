"""Template tools: the universal template builder (library, preview, build, storage, presets) and the
MIDI pattern library. Previews never change Live; builds return a plan that waits for approval per mode."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from mcp.server.fastmcp import FastMCP

from aca import patterns as pl
from aca import profile
from aca.contracts.daw import AdapterCapabilities
from aca.contracts.templates import Preset, TemplateOptions
from aca.devices.resolver import Environment, browser_inventory
from aca.integrations.port import DawAdapter
from aca.mcp.results import Result, error, read_ok
from aca.mcp.service import SERVICE
from aca.mcp.tools.creative import DRAFT, MODE
from aca.paths import user_data_dir
from aca.templates import builder, engine
from aca.templates import library as tl

OPTIONS_HELP = ("options: level (beginner|intermediate|advanced), complexity / arrangement (minimal|standard|advanced), "
                "processing (none|minimal|standard|advanced), midi (none|basic|full), groups (bool), variations (1-4), "
                "max_tracks, only_groups / only_tracks / only_sections (partial builds), remove_tracks, add_tracks, "
                "instrumentation ({track or role: [device names]}), tempo, key ({root, scale}), progression, seed.")


def _doc(*parts: str) -> str:
    return " ".join(" ".join(p.split()) for p in parts)


def _library() -> tl.TemplateLibrary:
    return tl.TemplateLibrary()


def _concrete(name: str, options: Optional[Dict[str, Any]], preset: Optional[str]) -> Tuple[tl.TemplateLibrary, builder.Concrete]:
    lib = _library()
    preset_options = None
    if preset:
        p = lib.preset(preset)
        preset_options = p.options
        name = name or p.template
    doc = lib.get(name)
    return lib, builder.customize(doc, tl.merge_options(preset_options, options))


def _state(adapter: DawAdapter) -> Dict[str, Any]:
    s = adapter.session()
    return {"track_count": len(s.track_names), "return_count": len(s.return_names), "return_names": list(s.return_names),
            "track_names": list(s.track_names), "tempo": s.tempo,
            "scenes": [{"name": sc.name, "has_clips": sc.has_clips} for sc in s.scenes], "live_version": s.daw.version}


def _env(adapter: Optional[DawAdapter], caps: Optional[AdapterCapabilities], live_version: Optional[str]) -> Environment:
    prof, _ = profile.load()
    choices = {k: list(v) for k, v in prof.sound_map.items()}
    if adapter is None or caps is None:
        return Environment(live_version=live_version, user_choices=choices, plugins=list(prof.plugins))
    return Environment(live_version=live_version, user_choices=choices, plugins=list(prof.plugins),
                       capabilities={op for op, e in caps.entries.items() if e.available},
                       inventory=browser_inventory(lambda q, c: adapter.browse(q, c)))


def _bad(e: Exception) -> Result:
    return error("input.invalid", str(e))


_PREVIEW = """Show what a template would build before anything changes: project structure, groups, tracks, tempo,
key, required devices and how each resolves on this setup, missing dependencies, generated MIDI, sections, and the
steps Live's API cannot do. Works without Live (devices are then unconfirmed). target: new | add."""
_BUILD = """Build a template in the open set through a verified, reversible plan. target 'new' needs an empty set and
applies tempo, key and meter; 'add' appends after your work and keeps the set's tempo and key unless
apply_song_settings=true. Existing tracks, scenes and clips are never changed. Partial builds and single groups:
options only_groups / only_tracks / only_sections. Execute the returned plan with execute_production_plan."""
_SAVE = """Save a template in your library: a copy of base (duplicate), base with changes (a new minor version
linked to it: top-level fields replace; "tracks" can map track names to a patch, or null to remove), a full
spec (aca.template v2), or the open set (from_session=true captures tracks, devices, mixer, sends and clips).
With preset_options and base it saves a reusable preset instead (pass preset=name when building). Built-in
templates are never overwritten; creates nothing in Live."""


def register(mcp: FastMCP) -> None:
    # ── library ──────────────────────────────────────────────────────────
    @mcp.tool()
    def list_templates(category: str = "", genre: str = "", level: str = "") -> Result:
        """Templates: genre and workflow templates (built-in, yours, imported, community), filterable by category
        (genre | workflow), genre and level. Each row: id, name, version, genre, tempo, key, groups, tracks, sections."""
        lib = _library()
        rows = lib.list(category or None, genre or None, level or None)
        return read_ok("%d templates." % len(rows), {"templates": rows, "presets": [p.name for p in lib.presets()],
                                                     "user_dir": str(lib.user_dir)}, warnings=lib.errors)

    @mcp.tool()
    def get_template_details(name: str) -> Result:
        """Read-only: one template's full document (format aca.template v2): groups, tracks, devices, patterns,
        sections, routing, notes and dependencies, plus the options it accepts and its saved presets. Use
        list_templates to find names and preview_template to see what it would build in the open set."""
        lib = _library()
        try:
            entry = lib.entry(name)
        except tl.LibraryError as e:
            return _bad(e)
        presets = [p.model_dump() for p in lib.presets() if tl.slug(p.template) == entry.doc.id]
        return read_ok("Template %s v%s (%s)." % (entry.doc.name, entry.doc.version, entry.source),
                       {"template": tl.export(entry.doc), "source": entry.source, "presets": presets, "options": OPTIONS_HELP})

    @mcp.tool(description=_doc(_PREVIEW, OPTIONS_HELP))
    def preview_template(name: str, options: Optional[Dict[str, Any]] = None, preset: str = "",
                         target: str = "add") -> Result:
        if target not in ("new", "add"):
            return error("input.invalid", "target must be 'new' or 'add'")
        try:
            _, concrete = _concrete(name, options, preset or None)
        except (tl.LibraryError, builder.BuildError, pl.PatternError) as e:
            return _bad(e)
        warnings: List[str] = []
        live = SERVICE.connected()
        state: Optional[Dict[str, Any]] = None
        if isinstance(live, dict):
            env = _env(None, None, None)
            warnings.append("Live is not connected: devices are checked against the native catalog only")
        else:
            adapter, caps = live
            state = _state(adapter)
            env = _env(adapter, caps, caps.daw.version or state.get("live_version"))
        pv = builder.preview(concrete, env, state, "new" if target == "new" else "add")
        data = dict(pv.data, text=builder.describe(pv))
        msg = "Preview of %s: %d tracks, %d scenes, %d MIDI clips. Nothing has changed." % (
            concrete.doc.name, len(concrete.tracks), len(concrete.scenes), len(pv.clips))
        return read_ok(msg, data, warnings=warnings + pv.data["warnings"] + ([DRAFT] if pv.clips else []))

    @mcp.tool(description=_doc(_BUILD, MODE, OPTIONS_HELP))
    def build_template(name: str, options: Optional[Dict[str, Any]] = None, preset: str = "", target: str = "add",
                       apply_song_settings: Optional[bool] = None, mode: Optional[str] = None) -> Result:
        if target not in ("new", "add"):
            return error("input.invalid", "target must be 'new' or 'add'")
        tgt: builder.Target = "new" if target == "new" else "add"
        try:
            _, concrete = _concrete(name, options, preset or None)
        except (tl.LibraryError, builder.BuildError, pl.PatternError) as e:
            return _bad(e)
        live = SERVICE.connected()
        if isinstance(live, dict):
            return live
        adapter, caps = live
        state = _state(adapter)
        env = _env(adapter, caps, caps.daw.version or state.get("live_version"))
        pv = builder.preview(concrete, env, state, tgt)
        if pv.blocking:
            return error("dependency.missing", "Cannot build %s here: %s" % (concrete.doc.name, "; ".join(pv.blocking)),
                         category="capability", detail=pv.data["missing_dependencies"],
                         alternatives=["Open a new Live Set", "Use target 'add'"] if tgt == "new" else [])
        try:
            res = SERVICE.build("template %s" % concrete.doc.id,
                                lambda st: builder.build_steps(concrete, env, st, tgt, apply_song_settings),
                                mode, context={"template": concrete.doc.id, "target": tgt})
        except builder.BuildError as e:
            return error("input.invalid", str(e))
        res["data"] = dict(res.get("data") or {}, template_preview={
            k: pv.data[k] for k in ("settings", "project", "devices", "missing_dependencies", "manual_steps", "left_out",
                                    "notes", "warnings")})
        res["warnings"] = list(res.get("warnings", [])) + pv.data["warnings"] + ([DRAFT] if pv.clips else [])
        return res

    # ── storage ──────────────────────────────────────────────────────────
    @mcp.tool(description=_doc(_SAVE, OPTIONS_HELP))
    def save_template(name: str, base: str = "", changes: Optional[Dict[str, Any]] = None,
                      spec: Optional[Dict[str, Any]] = None, from_session: bool = False,
                      preset_options: Optional[Dict[str, Any]] = None, overwrite: bool = False) -> Result:
        lib = _library()
        try:
            if preset_options is not None:
                if not base:
                    return error("input.invalid", "A preset needs the template it builds (base)")
                preset = Preset(name=name, template=lib.get(base).id,
                                options=TemplateOptions.model_validate(preset_options))
                builder.customize(lib.get(base), preset.options)          # the options must be buildable
                path = lib.save_preset(preset, overwrite=overwrite)
                return read_ok("Saved preset %s for %s; pass preset=%s to preview_template or build_template." % (
                    name, preset.template, name), {"path": str(path)})
            if from_session:
                live = SERVICE.connected()
                if isinstance(live, dict):
                    return live
                from aca.integrations.ableton_remote_script.connection import get_ableton_connection
                snapshot = get_ableton_connection().send_command("get_session_snapshot",
                                                                 {"include_notes": True, "include_params": True})
                doc = tl.upgrade_v1(engine.template_from_snapshot(snapshot, name))
                doc = doc.model_copy(update={"id": tl.slug(name), "name": name})
                path = lib.save(doc, overwrite=overwrite)
            elif spec is not None:
                raw = dict(spec, name=name)
                if raw.get("format"):
                    raw.setdefault("id", tl.slug(name))
                doc = tl.parse(raw).model_copy(update={"id": tl.slug(name), "name": name})
                path = lib.save(doc, overwrite=overwrite)
            elif base:
                doc = lib.customize(base, changes, name, overwrite=overwrite) if changes else \
                    lib.duplicate(base, name, overwrite=overwrite)
                path = lib.entry(doc.id).path
            else:
                return error("input.invalid", "give base (to copy or change a template), spec, from_session=true, "
                             "or preset_options with base")
        except (tl.LibraryError, builder.BuildError, engine.TemplateError, ValueError) as e:
            return _bad(e)
        return read_ok("Saved template %s v%s%s." % (doc.name, doc.version, " (from %s)" % doc.derived_from if doc.derived_from else ""),
                       {"path": str(path), "id": doc.id, "version": doc.version, "derived_from": doc.derived_from,
                        "tracks": [t.name for t in doc.tracks], "sections": [s.name for s in doc.sections]})

    @mcp.tool()
    def import_template(source: str, rename: str = "", overwrite: bool = False) -> Result:
        """Add a template to the producer's library from JSON text or a path to a .json file (as written by
        export_template). It is validated (schema, patterns, references) before it is stored, and templates are
        data, never executed. rename stores it under another name; overwrite replaces one with the same id.
        Live is not needed; build it with build_template."""
        try:
            doc = _library().import_template(source if source.lstrip().startswith("{") else Path(source),
                                             overwrite=overwrite, rename=rename or None)
        except (tl.LibraryError, OSError, ValueError) as e:
            return _bad(e)
        return read_ok("Imported %s v%s." % (doc.name, doc.version), {"id": doc.id, "tracks": len(doc.tracks)})

    @mcp.tool()
    def export_template(name: str, filename: str = "", overwrite: bool = False) -> Result:
        """Write one library template to a portable .json file (format aca.template v2) in the app's
        exports/templates folder and return its path, to share or back up. Fails if the file exists unless
        overwrite=true. Live is not needed. The reverse is import_template."""
        try:
            doc = _library().get(name)
        except tl.LibraryError as e:
            return _bad(e)
        stem = re.sub(r"[^a-z0-9_]+", "_", (filename or doc.id).lower()).strip("_")[:60] or doc.id
        folder = user_data_dir() / "exports" / "templates"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / (stem + ".json")
        if path.exists() and not overwrite:
            return error("input.invalid", "%s already exists (pass overwrite=true)" % path)
        path.write_text(json.dumps(tl.export(doc), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return read_ok("Wrote %s." % path, {"path": str(path), "id": doc.id, "version": doc.version})
