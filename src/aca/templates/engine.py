"""Genre templates: a declarative song spec -> a full Live set.

A template is JSON. Minimal shape (tests/fixtures/templates_v1 has complete ones):

    {
      "name": "reggae_one_drop", "description": "...", "genre": "reggae",
      "tempo": 76, "time_signature": [4, 4], "key": "A", "scale": "minor",
      "progression": "i iv i v", "bars_per_chord": 1,
      "humanize": 0.2, "seed": 1,
      "sections": [{"name": "Intro", "bars": 4}, {"name": "Verse", "bars": 8}],
      "returns": [{"name": "Reverb", "effects": ["Reverb"]}],
      "tracks": [{
        "name": "Drums", "type": "midi", "color_index": 1,
        "instrument": {"category": "drums", "candidates": ["808 Core Kit", "Drum Rack"]},
        "effects": [{"name": "Compressor", "params": {"Ratio": "40%"}}],
        "mixer": {"volume": 0.8, "pan": 0.0, "sends": {"Reverb": 0.15}},
        "part": {"kind": "drums", "pattern": "one_drop"},
        "sections": {"Intro": {"pattern": "one_drop_sparse"}, "Outro": null}
      }]
    }

part.kind: drums (pattern), bass / chords / lead (style), notes (raw notes
given per section). A track's "sections" map overrides the part per section;
null/false leaves that scene empty for the track.

Device spec: a string (name) or {"name"|"candidates", "category", "uri",
"params"}. Candidates are tried in order against Live's browser, so a
template survives different Live editions and installed packs.

Rendering is pure (`plan_build`) and returns ordered build steps; the operation engine
(aca.operations) turns them into verified, approvable operations. This is the low-level build format:
v2 templates (aca.templates.library / builder) and production plans (aca.planner) compile to it, and
v1 files saved by earlier versions are upgraded from it.
"""

from __future__ import annotations

import copy
import re
from typing import Any, Dict, List, Optional, Tuple

from aca.midi import patterns as pat
from aca.theory.core import LIVE_SCALE_NAMES, bar_length_beats, normalize_scale, note_to_pc

_DEFAULT_CATEGORY = {"instrument": ["instruments", "sounds", "drums", "user_library", "packs"],
                     "effect": ["audio_effects", "midi_effects", "user_library", "packs"]}


class TemplateError(ValueError):
    pass


def _deep_merge(base: Any, patch: Any) -> Any:
    if isinstance(base, dict) and isinstance(patch, dict):
        out = dict(base)
        for k, v in patch.items():
            out[k] = _deep_merge(base.get(k), v) if k in base else copy.deepcopy(v)
        return out
    return copy.deepcopy(patch)


# ── validation ───────────────────────────────────────────────────────────

_PART_KINDS = {"drums", "bass", "chords", "lead", "notes"}


def validate_spec(spec: Dict[str, Any]) -> None:
    if not isinstance(spec, dict):
        raise TemplateError("Template spec must be an object")
    if not spec.get("name"):
        raise TemplateError("Template needs a name")
    sections = spec.get("sections") or []
    if not sections:
        raise TemplateError("Template needs at least one section")
    names = [s.get("name") for s in sections]
    if any(not n for n in names) or len(set(names)) != len(names):
        raise TemplateError("Section names must be present and unique")
    for s in sections:
        if float(s.get("bars", 0)) <= 0:
            raise TemplateError("Section '%s' needs bars > 0" % s.get("name"))
    try:
        if spec.get("key"):
            note_to_pc(spec["key"])
        if spec.get("scale"):
            normalize_scale(spec["scale"])
    except ValueError as e:
        raise TemplateError(str(e))
    sig = spec.get("time_signature") or [4, 4]
    try:
        bar_length_beats(int(sig[0]), int(sig[1]))
    except (ValueError, TypeError, IndexError):
        raise TemplateError("Invalid time signature %r" % (sig,))
    if [int(sig[0]), int(sig[1])] != [4, 4] and any((t.get("part") or {}).get("kind") not in (None, "notes")
                                                   for t in spec.get("tracks", [])):
        raise TemplateError("Generated patterns are written for 4/4 only; use 4/4 or remove the parts "
                            "(time signature %s/%s)" % (sig[0], sig[1]))
    return_names = {r.get("name") for r in spec.get("returns", [])}
    for t in spec.get("tracks", []):
        if not t.get("name"):
            raise TemplateError("Every track needs a name")
        kind = (t.get("part") or {}).get("kind")
        if kind and kind not in _PART_KINDS:
            raise TemplateError("Track '%s': unknown part kind '%s'" % (t["name"], kind))
        if kind and t.get("type", "midi") != "midi":
            raise TemplateError("Track '%s': only MIDI tracks can have a part" % t["name"])
        for send_name in ((t.get("mixer") or {}).get("sends") or {}):
            if send_name not in return_names and not str(send_name).isdigit():
                raise TemplateError("Track '%s' sends to unknown return '%s'" % (t["name"], send_name))
        for sec_name in (t.get("sections") or {}):
            if sec_name not in names:
                raise TemplateError("Track '%s' references unknown section '%s'" % (t["name"], sec_name))


# ── rendering parts ──────────────────────────────────────────────────────

def _section_part(track: Dict[str, Any], section: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    base = dict(track.get("part") or {})
    if not base:
        return None
    per = (track.get("sections") or {})
    if section["name"] in per:
        override = per[section["name"]]
        if override is None or override is False:
            return None
        if isinstance(override, str):
            key = "pattern" if base.get("kind") == "drums" else "style"
            override = {key: override}
        base = _deep_merge(base, override)
    elif section.get("only") and track["name"] not in section["only"]:
        return None
    return base


def render_part_notes(part: Dict[str, Any], spec: Dict[str, Any], section: Dict[str, Any], seed: int) -> Tuple[List[Dict[str, Any]], float]:
    """Notes and clip length (beats) for one track in one section."""
    sig = spec.get("time_signature") or [4, 4]
    bar_beats = bar_length_beats(int(sig[0]), int(sig[1]))
    beats_per_bar = int(sig[0])   # pattern grids are written per 4/4 bar; validate_spec keeps parts in 4/4
    bars = float(section["bars"])
    length = bars * bar_beats
    kind = part.get("kind")
    humanize = float(part.get("humanize", spec.get("humanize", 0.0)))
    key = section.get("key", spec.get("key", "C"))
    scale = section.get("scale", spec.get("scale", "major"))

    if kind == "notes":
        notes = copy.deepcopy(part.get("notes") or [])
        return notes, float(part.get("length", length))
    if kind == "drums":
        fill = part.get("fill", False)
        notes = pat.render_drums(
            part.get("pattern", "pop_backbeat"), int(bars), beats_per_bar,
            swing=part.get("swing"), fill=bool(fill), humanize=humanize, seed=seed,
            voice_map=part.get("voice_map"),
        )
        return notes, length

    timeline = pat.chord_timeline(
        part.get("progression") or section.get("progression") or spec.get("progression") or "I",
        key, scale, int(bars), beats_per_bar,
        bars_per_chord=float(part.get("bars_per_chord", section.get("bars_per_chord", spec.get("bars_per_chord", 1)))),
    )
    if kind == "bass":
        notes = pat.render_bass(part.get("style", "root_eighths"), timeline, key, scale,
                                octave=int(part.get("octave", 1)), beats_per_bar=beats_per_bar,
                                humanize=humanize, seed=seed)
    elif kind == "chords":
        notes = pat.render_chords(part.get("style", "sustained"), timeline,
                                  center=int(part.get("center", 62)), beats_per_bar=beats_per_bar,
                                  humanize=humanize, seed=seed)
    elif kind == "lead":
        notes = pat.render_lead(part.get("style", "hook"), timeline, key, scale,
                                center=int(part.get("center", 72)), beats_per_bar=beats_per_bar,
                                humanize=humanize, seed=seed)
    else:
        raise TemplateError("Unknown part kind '%s'" % kind)
    transpose = int(part.get("transpose", 0))
    if transpose:
        for n in notes:
            n["pitch"] = max(0, min(127, n["pitch"] + transpose))
    return notes, length


# ── planning ─────────────────────────────────────────────────────────────

def _device_spec(raw: Any, role: str) -> Dict[str, Any]:
    if isinstance(raw, str):
        raw = {"name": raw}
    spec = dict(raw or {})
    candidates = spec.get("candidates") or spec.get("name") or []
    if isinstance(candidates, str):
        candidates = [candidates]
    spec["candidates"] = list(candidates)
    cats = spec.get("category") or _DEFAULT_CATEGORY[role]
    spec["categories"] = [cats] if isinstance(cats, str) else list(cats)
    if not spec["candidates"] and not spec.get("uri"):
        raise TemplateError("Device spec needs a name, candidates or uri: %r" % raw)
    return spec


_RETURN_PREFIX = re.compile(r"^[A-L]-")


def return_key(name: str) -> str:
    """'A-Reverb' and 'Reverb' name the same return (Live adds the letter)."""
    return _RETURN_PREFIX.sub("", str(name or "")).strip().lower()


def _is_default_scene(scene: Dict[str, Any]) -> bool:
    name = str(scene.get("name") or "").strip()
    return not scene.get("has_clips") and (not name or name.isdigit())


def scene_offset(scenes: List[Dict[str, Any]]) -> int:
    """First scene after the last one that is in use (clips or a real name)."""
    last_used = -1
    for i, s in enumerate(scenes):
        if not _is_default_scene(s):
            last_used = i
    return last_used + 1


def plan_build(spec: Dict[str, Any], session: Dict[str, Any]) -> Dict[str, Any]:
    """Turn a validated spec into ordered steps for a given session state.

    session: {"track_count", "return_count", "return_names", "scenes": [...]}
    """
    validate_spec(spec)
    steps: List[Dict[str, Any]] = []
    track_base = int(session.get("track_count", 0))
    return_base = int(session.get("return_count", 0))
    existing_returns = list(session.get("return_names") or [])
    scenes = session.get("scenes") or []
    first_scene = scene_offset(scenes)
    sections = spec["sections"]
    seed = int(spec.get("seed", 0))

    song = {"tempo": spec.get("tempo")}
    sig = spec.get("time_signature")
    if sig:
        song["signature_numerator"], song["signature_denominator"] = int(sig[0]), int(sig[1])
    if spec.get("key"):
        song["root_note"] = note_to_pc(spec["key"])
        song["scale_name"] = LIVE_SCALE_NAMES.get(normalize_scale(spec.get("scale", "major")))
    if spec.get("song_settings", True):
        steps.append({"op": "command", "command": "set_song_properties",
                      "params": {k: v for k, v in song.items() if v is not None},
                      "label": "Tempo %s, %s %s" % (spec.get("tempo"), spec.get("key", "-"), spec.get("scale", ""))})
    else:
        steps.append({"op": "noop", "label": "Tempo, key and time signature of the open set are left as they are"})

    return_index: Dict[str, int] = {n: i for i, n in enumerate(existing_returns)}
    existing_by_key = {return_key(n): i for i, n in enumerate(existing_returns)}
    created = 0
    for ret in spec.get("returns", []):
        if spec.get("reuse_returns", True) and return_key(ret["name"]) in existing_by_key:
            idx = existing_by_key[return_key(ret["name"])]
            return_index[ret["name"]] = idx
            steps.append({"op": "noop", "label": "Return '%s': reusing existing '%s'" % (ret["name"], existing_returns[idx])})
            continue
        idx = return_base + created
        created += 1
        return_index[ret["name"]] = idx
        steps.append({"op": "command", "command": "create_return_track", "params": {"name": ret["name"]},
                      "label": "Return track '%s'" % ret["name"]})
        for fx in ret.get("effects", []):
            steps.append({"op": "load_device", "target": {"track_kind": "return", "track_index": idx},
                          "device": _device_spec(fx, "effect"), "label": "  %s on return '%s'" % (_label(fx), ret["name"])})
        mix = {k: ret[k] for k in ("volume", "color_index") if k in ret}
        if mix:
            steps.append({"op": "command", "command": "set_track_properties",
                          "params": dict(track_kind="return", track_index=idx, **mix), "label": "  mixer"})

    for i, section in enumerate(sections):
        params = {"index": first_scene + i, "name": section["name"]}
        if "color_index" in section:
            params["color_index"] = section["color_index"]
        if "tempo" in section:
            params["tempo"] = section["tempo"]
        steps.append({"op": "scene", "params": params, "label": "Scene %d: %s (%s bars)" % (first_scene + i, section["name"], section["bars"])})

    if spec.get("locators"):
        sig = spec.get("time_signature") or [4, 4]
        beats_per_bar = bar_length_beats(int(sig[0]), int(sig[1]))
        position = float(spec.get("locator_start_bar", 0)) * beats_per_bar
        locators = []
        for section in sections:
            if section.get("guide"):
                continue
            locators.append({"name": section["name"], "time": position})
            position += float(section["bars"]) * beats_per_bar
        if locators:
            steps.append({"op": "command", "command": "create_locators", "params": {"locators": locators},
                          "label": "Locators: " + ", ".join("%s (bar %d)" % (l["name"], l["time"] / beats_per_bar + 1)
                                                             for l in locators)})

    for i, track in enumerate(spec.get("tracks", [])):
        t_idx = track_base + i
        kind = track.get("type", "midi")
        steps.append({"op": "command", "command": "create_%s_track" % ("audio" if kind == "audio" else "midi"),
                      "params": {"index": -1}, "label": "Track %d: %s (%s)" % (t_idx, track["name"], kind),
                      "fatal": True, "expect_index": t_idx})
        mixer = dict(track.get("mixer") or {})
        props = {"track_kind": "track", "track_index": t_idx, "name": track["name"]}
        if "color_index" in track:
            props["color_index"] = track["color_index"]
        if "volume" in mixer:
            props["volume"] = mixer["volume"]
        if "pan" in mixer:
            props["panning"] = mixer["pan"]
        sends = {}
        for send_name, value in (mixer.get("sends") or {}).items():
            idx = int(send_name) if str(send_name).isdigit() else return_index[send_name]
            sends[str(idx)] = value
        if sends:
            props["sends"] = sends
        steps.append({"op": "command", "command": "set_track_properties", "params": props, "label": "  name/color/mixer"})
        if track.get("instrument"):
            steps.append({"op": "load_device", "target": {"track_kind": "track", "track_index": t_idx},
                          "device": _device_spec(track["instrument"], "instrument"),
                          "label": "  instrument: %s" % _label(track["instrument"])})
        for fx in track.get("effects", []):
            steps.append({"op": "load_device", "target": {"track_kind": "track", "track_index": t_idx},
                          "device": _device_spec(fx, "effect"), "label": "  effect: %s" % _label(fx)})
        drum_slots: List[int] = []
        drum_kit = bool(track.get("instrument")) and "drums" in list(
            _device_spec(track["instrument"], "instrument").get("category") or [])[:1]
        for s_i, section in enumerate(sections):
            part = _section_part(track, section)
            if not part:
                continue
            if drum_kit:
                drum_slots.append(first_scene + s_i)
            notes, length = render_part_notes(part, spec, section, seed + 31 * i + s_i)
            desc = part.get("pattern") or part.get("style") or part.get("kind")
            clip_name = part.get("clip_name") or "%s %s" % (section["name"], track["name"])
            steps.append({"op": "command", "command": "create_clip_with_notes",
                          "params": {"track_index": t_idx, "clip_index": first_scene + s_i, "length": length,
                                     "notes": notes, "name": clip_name, "replace": False},
                          "label": "  clip '%s': %s, %d notes%s" % (clip_name, desc, len(notes),
                                                                    " (deactivated guide)" if section.get("guide") or part.get("guide") else "")})
            if section.get("guide") or part.get("guide"):
                # Guide clips are references: deactivated so they never play
                # until the producer switches them on.
                steps.append({"op": "command", "command": "set_clip_properties",
                              "params": {"track_index": t_idx, "clip_index": first_scene + s_i, "muted": True},
                              "label": "    deactivate guide clip"})
        if drum_slots:
            # Live's kits are not General MIDI: once the kit is loaded, its pads are read and each voice moves to
            # the pad named for it (D29). Runs inside the plan, so a failure undoes with everything else.
            steps.append({"op": "command", "command": "fit_drum_pads",
                          "params": {"track_index": t_idx, "clip_indexes": drum_slots},
                          "label": "  fit the drum notes to the kit's pads"})

    return {"name": spec["name"], "first_scene": first_scene, "track_base": track_base, "steps": steps,
            "beats_per_bar": bar_length_beats(*[int(x) for x in (spec.get("time_signature") or [4, 4])])}


def _label(raw: Any) -> str:
    if isinstance(raw, str):
        return raw
    c = raw.get("candidates") or raw.get("name") or raw.get("uri")
    return " | ".join(c) if isinstance(c, list) else str(c)


def describe_plan(plan: Dict[str, Any]) -> str:
    lines = ["Plan for '%s' (scenes from %d, tracks from %d):" % (plan["name"], plan["first_scene"], plan["track_base"])]
    lines += [s["label"] for s in plan["steps"]]
    return "\n".join(lines)


# ── capturing the current set as a template ──────────────────────────────

def _capture_device(device: Dict[str, Any], role: str) -> Dict[str, Any]:
    names = [device.get("name")]
    if device.get("class_name") and device.get("class_name") not in names:
        names.append(device["class_name"])
    out: Dict[str, Any] = {"candidates": [n for n in names if n]}
    if device.get("type") == "drum_machine":
        out["category"] = ["drums", "user_library", "packs"]
    params = {}
    for p in device.get("parameters") or []:
        if p.get("is_enabled", True) and p.get("name") not in ("Device On",):
            params[p["name"]] = p["value"]
    if params:
        out["params"] = params
    return out


_EFFECT_TYPES = ("audio_effect", "midi_effect", "audio_effect_rack", "midi_effect_rack")


def template_from_snapshot(snapshot: Dict[str, Any], name: str, description: str = "", include_notes: bool = True) -> Dict[str, Any]:
    session = snapshot.get("session") or {}
    beats_per_bar = bar_length_beats(int(session.get("signature_numerator") or 4),
                                     int(session.get("signature_denominator") or 4))
    scenes = snapshot.get("scenes") or []
    tracks = snapshot.get("tracks") or []
    used = sorted({slot["index"] for t in tracks for slot in t.get("clip_slots", []) if slot.get("has_clip")})

    sections, section_by_scene = [], {}
    for idx in used:
        scene_name = str(scenes[idx]["name"]) if idx < len(scenes) and str(scenes[idx].get("name") or "").strip() else "Scene %d" % (idx + 1)
        base, n = scene_name, 2
        while scene_name in section_by_scene.values():
            scene_name, n = "%s %d" % (base, n), n + 1
        lengths = [float(slot["clip"]["length"]) for t in tracks for slot in t.get("clip_slots", [])
                   if slot["index"] == idx and slot.get("clip")]
        sections.append({"name": scene_name, "bars": max(1, int(round(max(lengths or [4.0]) / beats_per_bar)))})
        section_by_scene[idx] = scene_name

    returns = snapshot.get("return_tracks") or []
    return_names = [_RETURN_PREFIX.sub("", r.get("name") or "") or "Return %d" % i for i, r in enumerate(returns)]
    spec: Dict[str, Any] = {
        "name": name,
        "description": description or "Captured from a Live set",
        "genre": "custom",
        "tempo": round(float(session.get("tempo") or 120), 2),
        "time_signature": [beats_per_bar, int(session.get("signature_denominator") or 4)],
        "sections": sections or [{"name": "Main", "bars": 4}],
        "returns": [{"name": return_names[i], "volume": r.get("volume"),
                     "effects": [_capture_device(d, "effect") for d in r.get("devices", [])]}
                    for i, r in enumerate(returns)],
        "tracks": [],
    }
    for t in tracks:
        is_midi = bool(t.get("is_midi_track"))
        devices = t.get("devices") or []
        entry: Dict[str, Any] = {
            "name": t.get("name") or "Track %d" % (t.get("index", 0) + 1),
            "type": "midi" if is_midi else "audio",
            "mixer": {"volume": t.get("volume"), "pan": t.get("panning"),
                      "sends": {return_names[s["index"]]: s["value"] for s in t.get("sends", [])
                                if s["index"] < len(return_names) and s["value"] > 0}},
        }
        if is_midi and devices and devices[0].get("type") not in _EFFECT_TYPES:
            entry["instrument"] = _capture_device(devices[0], "instrument")
            devices = devices[1:]
        entry["effects"] = [_capture_device(d, "effect") for d in devices]
        if is_midi and include_notes:
            per_section = {}
            for slot in t.get("clip_slots", []):
                clip = slot.get("clip")
                if slot["index"] in section_by_scene and clip and clip.get("is_midi_clip"):
                    per_section[section_by_scene[slot["index"]]] = {
                        "notes": [{k: n[k] for k in ("pitch", "start_time", "duration", "velocity", "mute")}
                                  for n in clip.get("notes", [])],
                        "length": clip.get("length"),
                    }
            if per_section:
                entry["part"] = {"kind": "notes"}
                entry["sections"] = {s["name"]: per_section.get(s["name"]) for s in spec["sections"]}
        spec["tracks"].append(entry)
    validate_spec(spec)
    return spec
