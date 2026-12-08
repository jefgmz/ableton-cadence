"""Generate a part from the pattern library and vary existing clips. Deterministic (seeded); anything written
to Live is a plan that waits for approval per mode and can be undone."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from mcp.server.fastmcp import FastMCP

from aca import patterns as pl
from aca.analysis import fit
from aca.analysis.context import ProjectContext, gather
from aca.coach import create as coach_create
from aca.devices.drum_map import DrumMap, fit as fit_kit, layout
from aca.rhythm import feel
from aca.mcp.results import Result, error, read_ok
from aca.mcp.service import SERVICE
from aca.midi import edit as notes_edit
from aca.paths import user_data_dir

DRAFT = "Generated from built-in patterns that are not yet ear-reviewed (review status: draft)."
MODE = "mode: guided | copilot | autopilot, capped by the producer profile."
VARY_KINDS = tuple(notes_edit.VARIATIONS) + tuple("groove_" + f for f in coach_create.FOCUSES)
_ROLE_WORDS = ("drum", "kick", "snare", "hat", "perc", "beat", "clap")
DEFAULT_SOUND = {"drums": ("808 Core Kit", "drums"), "percussion": ("808 Core Kit", "drums")}


def _swing_amount(value: Optional[float]) -> Optional[float]:
    """0..1 as is; a drum-machine percentage (50..75) converted."""
    if value is None:
        return None
    v = float(value)
    return feel.from_percent(v) if v > 1 else max(0.0, min(1.0, v))


def _key_text(root: str, scale: str) -> str:
    return "%s %s" % (root, scale.replace("_", " "))


def _render_one(p: Dict[str, Any], variation: str, bars: int, root: str, scale: str, progression: str,
                bars_per_chord: float, m: Tuple[int, int], voice_map: Optional[Dict[str, int]], seed: int, fill: bool,
                phrase: str, swing: Optional[float], humanize: Optional[float], bass_present: bool,
                velocity_scale: float = 1.0, voices: Tuple[str, ...] = ()) -> List[Dict[str, Any]]:
    ctx = pl.context(root, scale, progression, bars_per_chord=bars_per_chord, meter=m,
                     voice_map={**pl.GM_VOICES, **(voice_map or {})}, seed=seed, phrase=phrase, swing=swing,
                     humanize=humanize, bass_present=bass_present, velocity_scale=velocity_scale)
    return pl.render(p, variation, bars, ctx, fill=fill, voices=voices)


def _patterns() -> pl.PatternLibrary:
    return pl.library((user_data_dir() / "patterns",))


def _meter(text: str) -> Tuple[int, int]:
    a, b = text.split("/")
    return int(a), int(b)


def register(mcp: FastMCP) -> None:
    @mcp.tool(description="Generate one part as MIDI from the pattern library: drums, percussion, bass, chords, melody, "
              "arp or motif. Without pattern it lists the patterns for role (and tag, e.g. a genre, and meter). With "
              "pattern (e.g. \"bass/one_drop\") it renders it: chords are voiced as a progression (smooth voice "
              "leading, no clusters, rootless over a bass), every 4-bar phrase closes with an answer bar "
              "(phrase: auto | loop | e.g. \"AAAB\"), and the part gets its feel (swing 0..1 or a drum-machine "
              "percentage like 56; humanize 0..1; by default the pattern's own). Use the same swing for every part "
              "of one song. write_to={track_index, clip_index} (an empty slot) or {new_track: name, instrument: "
              "\"Organ Soft\"} writes it to Live as a plan. scenes=[1, 2, 3] or \"all\" writes one clip per "
              "scene into that track in a single plan, each as long as the scene's clips, played lighter in intros "
              "and verses than in hooks, with a fill before a bigger section. When writing to Live and key or "
              "progression is left empty, they come from the set: the song's key, and each scene's chords read "
              "from its chords/keys/pad (or bass) track. Occupied slots are never overwritten. " + MODE)
    def generate_part(role: str = "", pattern: str = "", variation: str = "A", key: str = "", scale: str = "",
                      progression: str = "", bars: int = 4, bars_per_chord: float = 1.0, meter: str = "4/4",
                      tag: str = "", fill: bool = False, voice_map: Optional[Dict[str, int]] = None,
                      write_to: Optional[Dict[str, Any]] = None, scenes: Optional[Any] = None, phrase: str = "auto",
                      swing: Optional[float] = None, humanize: Optional[float] = None, seed: int = 0,
                      mode: Optional[str] = None) -> Result:
        lib = _patterns()
        try:
            m = _meter(meter)
        except ValueError:
            return error("input.invalid", "meter must look like 4/4")
        if not pattern:
            if role and role not in pl.ROLES:
                return error("input.invalid", "role must be one of %s" % ", ".join(pl.ROLES))
            rows = [lib.summary(str(p["id"])) for p in lib.find(role or None, tag or None, m)]
            return read_ok("%d patterns%s; pick one and call again with pattern." % (len(rows), " for " + role if role else ""),
                           {"patterns": rows, "user_dir": str(user_data_dir() / "patterns")}, warnings=lib.load_errors)
        try:
            p = lib.get(pattern)
        except pl.PatternError as e:
            return error("input.invalid", str(e))
        bars = max(1, min(64, int(bars)))
        swing_amount = _swing_amount(swing)
        notes_info: List[str] = []
        warnings: List[str] = [DRAFT]

        # ── the set, when writing to Live ──
        pc: Optional[ProjectContext] = None
        target_track: Optional[int] = None
        if write_to:
            live = SERVICE.connected()
            if isinstance(live, dict):
                return live
            pc = gather(live[0])
            if not write_to.get("new_track"):
                try:
                    target_track = int(write_to["track_index"])
                except (KeyError, TypeError, ValueError):
                    return error("input.invalid", "write_to needs {track_index, clip_index} (an empty Session slot) or "
                                 "{new_track: name}")
                if not 0 <= target_track < len(pc.tracks):
                    return error("input.invalid", "No track %d (the set has %d)" % (target_track, len(pc.tracks)))
            if pc.time_signature != m and meter == "4/4":
                m = pc.time_signature
            if not pl.supports_meter(p, m):
                return error("input.invalid", "%s is not written for the set's %d/%d" % (pattern, m[0], m[1]))
        elif scenes is not None:
            return error("input.invalid", "scenes needs write_to (a track_index, or new_track)")

        root, scl = (key, scale or "major") if key else ("C", scale or "major")
        if not key and pc is not None:
            found = fit.set_key(pc)
            if found:
                root, scl = found[0], scale or found[1]
                notes_info.append("Key %s from %s" % (_key_text(root, scl), found[2]))
            else:
                warnings.append("The set has no key and none could be estimated: rendered in C major. Give key and scale.")
        bass_present = bool(pc and any(t.role == "bass" and t.clips for t in pc.tracks if t.index != target_track))

        # ── drum voices onto the kit's real pads ──
        kit_map: Optional[DrumMap] = None
        if p["role"] in pl.DRUM_ROLES and write_to:
            voices = list(dict.fromkeys(str(v) for name in sorted(p["variations"]) for v in p["variations"][name]
                                        if v != "note"))           # as written: the main voice claims its pad first
            pads: Optional[List[Dict[str, Any]]] = None
            kit_name = ""
            if target_track is not None:
                try:
                    found = SERVICE.connected()[0].drum_pads(target_track)  # type: ignore[index]
                    pads, kit_name = list(found.get("pads") or []), str(found.get("device_name") or "")
                    if found.get("device_index") is None:
                        warnings.append("That track has no Drum Rack; the notes stay General MIDI.")
                        pads = None
                except Exception:  # noqa: BLE001 - an older Remote Script cannot read pads
                    warnings.append("This Remote Script cannot read drum pads (update to 1.14); notes stay General MIDI.")
            else:                                    # a new track: its kit is fitted once loaded (drums.fit_pads)
                kit_name = str(write_to.get("instrument") or DEFAULT_SOUND["drums"][0])
                known = layout(kit_name)
                if known:
                    preview_map = fit_kit(known, voices, kit=kit_name)
                    if preview_map.describe():
                        notes_info.append("On %s: %s" % (kit_name, "; ".join(preview_map.describe())))
                else:
                    notes_info.append("The pads of %s are read once it is loaded, and each voice moves to its pad."
                                      % kit_name)
            if pads:
                kit_map = fit_kit(pads, voices, kit=kit_name)
                voice_map = {**(voice_map or {}), **kit_map.notes}
                if kit_map.missing:
                    warnings.append("%s has no pad for %s; those hits are left out." % (
                        kit_name, ", ".join(v.replace("_", " ") for v in kit_map.missing)))
                moved = kit_map.describe()
                if moved:
                    notes_info.append("On %s: %s" % (kit_name, "; ".join(moved)))

        # ── which slots ──
        if scenes is not None:
            if pc is None:
                return error("input.invalid", "scenes needs write_to")
            if scenes == "all":
                wanted = fit.used_scenes(pc, target_track)
            elif isinstance(scenes, list) and all(isinstance(x, (int, float)) for x in scenes):  # pyright: ignore[reportUnknownVariableType]
                wanted = sorted({int(x) for x in scenes})  # pyright: ignore[reportUnknownArgumentType, reportUnknownVariableType]
            else:
                return error("input.invalid", "scenes must be a list of scene indexes or \"all\"")
            if not wanted:
                return error("input.invalid", "No scenes with clips to follow; give scene indexes")
        elif write_to and not write_to.get("new_track"):
            try:
                wanted = [int(write_to["clip_index"])]
            except (KeyError, TypeError, ValueError):
                return error("input.invalid", "write_to needs clip_index (an empty slot), or pass scenes")
        else:
            wanted = [0]
        occupied: set[int] = set(pc.tracks[target_track].clips) if pc is not None and target_track is not None else set()
        skipped = [s for s in wanted if s in occupied]
        wanted = [s for s in wanted if s not in occupied]
        if not wanted:
            return error("input.invalid", "Every requested slot on that track already has a clip (scenes %s); nothing is "
                         "overwritten. Pick empty slots or another track." % ", ".join(str(s + 1) for s in skipped))
        fits = fit.fit_scenes(pc, wanted, (root, scl), bars, target_track) if pc is not None else []
        multi = scenes is not None

        # ── render ──
        clips: List[Dict[str, Any]] = []
        name = "%s %s" % (p.get("name", pattern), variation)
        for k, s in enumerate(wanted):
            f = fits[k] if fits else None
            clip_bars = f.bars if (f is not None and multi) else bars
            prog = progression or (" ".join(f.progression) if f is not None and f.progression else "I")
            if not progression and f is not None and f.progression:
                notes_info.append("Scene %d (%s): chords %s from %s" % (s + 1, f.name, " ".join(f.progression), f.source))
            elif not progression and pc is not None and p["role"] not in pl.DRUM_ROLES:
                warnings.append("Scene %d: no chords found in the set; the part stays on I. Give progression." % (s + 1))
            ph = phrase
            vel = 1.0
            use_fill = fill
            if multi and f is not None:
                vel = f.velocity_scale
                if phrase == "auto":
                    ph = f.phrase
                nxt = fits[k + 1] if k + 1 < len(fits) else None
                use_fill = fill or (p["role"] in pl.DRUM_ROLES and nxt is not None and nxt.energy_rank > f.energy_rank)
            try:
                notes = _render_one(p, variation, clip_bars, root, scl, prog, bars_per_chord if not (
                    f is not None and f.progression and not progression) else 1.0, m, voice_map, seed + s, use_fill, ph,
                    swing_amount, humanize, bass_present and p["role"] in ("chords", "arp"), vel,
                    tuple(v for v in kit_map.notes) if kit_map is not None else ())
            except (pl.PatternError, ValueError) as e:
                return error("input.invalid", str(e))
            clips.append({"slot": s, "name": name, "notes": notes_edit.clean(notes), "length": pl.clip_length(clip_bars, m),
                          "bars": clip_bars, "progression": prog, "scene": (f.name if f else None), "phrase": ph,
                          "fill": use_fill})
        own = pl.feel_for(p, pl.context(swing=swing_amount, humanize=humanize))
        data: Dict[str, Any] = {
            "pattern": pattern, "role": p["role"], "variation": variation, "variations": pl.variation_names(p),
            "key": _key_text(root, scl), "feel": {"swing": own.swing, "swing_percent": own.percent, "humanize": own.humanize},
            "voicing": "rootless over the bass" if bass_present and p["role"] == "chords" else p.get("voicing", "close"),
            "clips": [{k2: v for k2, v in c.items() if k2 != "notes"} | {"notes": len(c["notes"])} for c in clips],
            "notes": clips[0]["notes"] if len(clips) == 1 else None, "length_beats": clips[0]["length"],
            "skipped_occupied": [s + 1 for s in skipped], "context": notes_info}
        if skipped:
            warnings.append("Scenes %s already have a clip on that track and were left alone." % ", ".join(str(s + 1) for s in skipped))
        if not write_to:
            return read_ok("%d notes over %g beats (%s, swing %d%%). Not written to Live (pass write_to to do so)." % (
                len(clips[0]["notes"]), clips[0]["length"], _key_text(root, scl), own.percent), data, warnings=warnings)

        assert pc is not None
        if write_to.get("new_track"):
            track_name = str(write_to["new_track"])
            sound: Optional[Tuple[str, str]]
            if write_to.get("instrument"):
                sound = (str(write_to["instrument"]), str(write_to.get("category") or ""))
            else:
                drums = p["role"] in pl.DRUM_ROLES or any(w in track_name.lower() for w in _ROLE_WORDS)
                sound = DEFAULT_SOUND["drums"] if drums else ("Drift", "instruments")
            reqs = coach_create.new_track_requests(len(pc.tracks), track_name, clips, sound)
            if p["role"] in pl.DRUM_ROLES:
                reqs.append({"op": "drums.fit_pads", "args": {"track_index": len(pc.tracks),
                                                              "clip_indexes": [int(c["slot"]) for c in clips]}})
            title = "new track %s with %d clip%s" % (track_name, len(clips), "s" if len(clips) > 1 else "")
        else:
            assert target_track is not None
            reqs = [{"op": "clip.create_with_notes", "args": {"track_index": target_track, "clip_index": c["slot"],
                                                              "length": float(c["length"]), "notes": c["notes"],
                                                              "name": c["name"]}} for c in clips]
            title = "write %s into %d slot%s of %s" % (name, len(clips), "s" if len(clips) > 1 else "",
                                                       pc.tracks[target_track].name)
        written = SERVICE.change(reqs, mode, title=title)
        written["data"] = dict(written.get("data") or {}, generated=data)
        written["warnings"] = list(written.get("warnings", [])) + warnings
        return written

    @mcp.tool(description="Vary one of your MIDI clips (track_index/clip_index; -1 = the clip selected in Live). kind: "
              + ", ".join(VARY_KINDS) + ". target: preview (return the notes only), new_slot (a copy in the next empty "
              "slot of the same track, the original untouched) or in_place (replace the clip's notes; undo restores "
              "them exactly). amount 0-1 applies to the groove_ kinds. " + MODE)
    def vary_clip(track_index: int = -1, clip_index: int = -1, kind: str = "groove_accents", amount: float = 0.5,
                  target: str = "preview", seed: int = 0, mode: Optional[str] = None) -> Result:
        if kind not in VARY_KINDS:
            return error("input.invalid", "kind must be one of %s" % ", ".join(VARY_KINDS))
        if target not in ("preview", "new_slot", "in_place"):
            return error("input.invalid", "target must be preview, new_slot or in_place")
        live = SERVICE.connected()
        if isinstance(live, dict):
            return live
        adapter, caps = live
        o = adapter.overview()
        if track_index < 0 or clip_index < 0:
            selection: Dict[str, Any] = dict(o.get("selection") or {})
            slot: Dict[str, Any] = dict(selection.get("clip_slot") or {})
            if not slot or not slot.get("has_clip"):
                return error("input.invalid", "No clip is selected in Live; select one or give track_index and clip_index")
            track_index, clip_index = int(slot["track_index"]), int(slot["slot_index"])
        tracks: List[Dict[str, Any]] = list(o.get("tracks", []))
        if not 0 <= track_index < len(tracks) or clip_index not in tracks[track_index].get("clips", []):
            return error("input.invalid", "No clip at track %d, slot %d" % (track_index, clip_index))
        [info] = adapter.inspect([{"path": ["tracks", track_index, "clip_slots", clip_index, "clip"],
                                   "props": ["name", "length", "is_midi_clip"]}])
        values: Dict[str, Any] = dict(info.get("values") or {})
        if values.get("is_midi_clip") is False:
            return error("input.invalid", "That is an audio clip; only MIDI clips can be varied")
        length = float(values.get("length") or 4.0)
        old = adapter.clip_notes(track_index, clip_index)
        if not old:
            return error("input.invalid", "The clip has no notes to vary")
        sig: List[Any] = list(o.get("time_signature") or [4, 4])
        bar = int(sig[0]) * 4.0 / int(sig[1])
        track_name = str(tracks[track_index].get("name", ""))
        try:
            if kind.startswith("groove_"):
                role = "drums" if any(w in track_name.lower() for w in _ROLE_WORDS) else "melodic"
                new, changes = coach_create.improve_groove(old, length, bar, kind[len("groove_"):], role, amount, seed)
            else:
                new, changes = notes_edit.variation(old, kind, length, seed), [kind.replace("_", " ")]
        except (coach_create.CreateError, ValueError) as e:
            return error("input.invalid", str(e))
        new = notes_edit.clean(new)
        info_out: Dict[str, Any] = {"track": track_name, "slot": clip_index, "kind": kind, "changes": changes,
                                    "notes_before": len(old), "notes_after": len(new)}
        name = str(values.get("name") or "clip")
        if target == "preview":
            return read_ok("Variation ready (%s). Nothing was changed." % "; ".join(changes), dict(info_out, notes=new),
                           warnings=[DRAFT])
        if target == "new_slot":
            used = {int(s) for s in tracks[track_index].get("clips", [])}
            slot_index = next(i for i in range(clip_index + 1, clip_index + 1000) if i not in used)
            out = SERVICE.change([{"op": "clip.create_with_notes", "args": {
                "track_index": track_index, "clip_index": slot_index, "length": length, "notes": new,
                "name": "%s (%s)" % (name, kind)}}], mode, title="variation of '%s' into slot %d" % (name, slot_index))
        else:
            if not caps.available("notes.replace"):
                return error("capability.unavailable", "Changing notes in place is not available on this setup",
                             category="capability")
            from aca.mcp.tools.edit import _replace  # pyright: ignore[reportPrivateUsage]
            out = _replace(track_index, clip_index, old, new, "vary '%s' (%s)" % (name, kind), mode)
        out["data"] = dict(out.get("data") or {}, variation=info_out)
        out["warnings"] = list(out.get("warnings", [])) + [DRAFT]
        return out
