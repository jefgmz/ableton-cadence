"""Tool catalogue: groups, profiles and annotations.

Profiles keep the surface small for clients that work better with fewer tools:
- essentials (19): set up, start, create, listen, arrange, get help, approve and undo;
- standard (34): essentials plus editing, devices, automation and explanations;
- full: everything.
Choose with ACA_TOOL_PROFILE or "tool_profile" in the producer profile; the default is standard. Every
profile keeps the workflow tools (execute_production_plan, undo_last_operation), so nothing a profile
offers is left without a way to approve or undo it.
"""

from __future__ import annotations

from typing import Dict, List, Tuple

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

GROUPS: List[Tuple[str, str, List[str]]] = [
    ("session", "Session and status", ["get_session_status", "get_session_context", "get_track_details",
                                       "get_selected_clip"]),
    ("setup", "Setup", ["install_remote_script"]),
    ("edit", "Tracks and clips", ["create_track", "rename_track", "delete_track", "duplicate_track", "create_midi_clip",
                                  "add_midi_notes", "modify_midi_notes", "duplicate_clip", "vary_clip"]),
    ("song", "Song, scenes and Arrangement", ["set_song", "create_song_structure", "add_arrangement_marker",
                                              "arrange_scenes"]),
    ("playback", "Listening and automation", ["audition", "stop_audition", "add_transition_automation"]),
    ("devices", "Devices", ["get_available_devices", "get_device_parameters", "insert_device", "set_device_parameter"]),
    ("ideas", "Ideas and styles", ["generate_part", "list_styles", "get_style", "interpret_idea", "plan_from_idea",
                                   "build_from_idea", "export_idea_midi"]),
    ("templates", "Templates", ["list_templates", "get_template_details", "preview_template", "build_template",
                                "save_template", "import_template", "export_template"]),
    ("coach", "Coach and Project Doctor", ["diagnose_project", "ask_coach", "get_lesson", "explain_pattern",
                                           "explain_progression", "teach_transition", "create_exercise", "analyze_audio"]),
    ("plans", "Plans, approval and undo", ["execute_production_plan", "get_operation_status", "undo_last_operation"]),
]

ESSENTIALS = [
    "get_session_context", "get_session_status", "install_remote_script", "plan_from_idea", "build_from_idea", "list_templates",
    "preview_template", "build_template", "generate_part", "vary_clip", "audition", "stop_audition", "arrange_scenes",
    "diagnose_project", "ask_coach", "get_lesson", "execute_production_plan", "get_operation_status",
    "undo_last_operation",
]
STANDARD = ESSENTIALS + [
    "get_track_details", "get_selected_clip", "create_track", "rename_track", "create_midi_clip", "add_midi_notes",
    "modify_midi_notes", "set_song", "create_song_structure", "insert_device", "set_device_parameter",
    "add_transition_automation", "list_styles", "explain_pattern", "explain_progression",
]
PROFILES: Dict[str, List[str] | None] = {"essentials": ESSENTIALS, "standard": STANDARD, "full": None}
DEFAULT_PROFILE = "standard"   # D31: what install docs, the registry entry and the bundle already recommended

READ_ONLY = {
    *GROUPS[0][2], "get_available_devices", "get_device_parameters", "list_styles", "get_style", "interpret_idea",
    "plan_from_idea", "list_templates", "get_template_details", "preview_template", "diagnose_project", "ask_coach",
    "get_lesson", "explain_pattern", "analyze_audio", "get_operation_status",
}
DESTRUCTIVE = {"delete_track", "modify_midi_notes", "vary_clip", "undo_last_operation", "execute_production_plan"}
# Changes Live only after approval, or not at all; never deletes: annotated as non-destructive writes.


# Parameter descriptions shown to the model in each tool's input schema. Shared names first, then the ones
# whose meaning depends on the tool. A description written in the tool's own signature always wins.
PARAM_DOCS: Dict[str, str] = {
    "mode": "guided (always ask), copilot or autopilot (run without asking); capped by the producer profile. "
            "Omit to use the profile's mode.",
    "track_index": "0-based track position as listed by get_session_context.",
    "clip_index": "0-based clip slot (scene row) on that track.",
    "scene_index": "0-based scene row.",
    "device_index": "0-based device position on the track, as listed by get_track_details.",
    "track_kind": "track (default), return or master.",
    "expected_name": "The track's current name; the call is refused if it differs, so a moved track is never hit.",
    "level": "beginner, intermediate or advanced; omit to use the producer profile's level.",
    "idea": "The idea in plain words, English or Spanish, e.g. \"loop de cumbia en La menor a 96 bpm\".",
    "overrides": "CreativeIntent fields that win over the words, e.g. {\"tempo_bpm\": 100, \"output\": \"song\"}.",
    "seed": "Integer for a different take; the same inputs and seed always give the same music.",
    "key": "Root note, e.g. C, F#, Bb.",
    "scale": "Scale name, e.g. major, minor, dorian.",
    "confirm": "true to run a step that deletes or replaces something; required for destructive plans.",
    "operation_id": "The operation_id returned by the tool that prepared the plan.",
    "create_in_live": "true to also prepare an example in Live (a plan to approve); false only explains.",
    "overwrite": "true to replace an existing file or template with the same name.",
    "filename": "File name without extension; defaults to the template or idea name.",
    "name": "Name as shown in Live or in the library (matched ignoring case).",
}
TOOL_PARAM_DOCS: Dict[Tuple[str, str], str] = {
    ("diagnose_project", "areas"): "Any of organization, arrangement, musical, technical; omit for all four.",
    ("get_lesson", "topic"): "A topic or Live concept, e.g. groove, sidechain, scenes; omit to list the topics.",
    ("get_style", "style"): "Style family or subgenre from list_styles, e.g. reggae, latin, cumbia.",
    ("get_style", "subgenre"): "Subgenre of that family, e.g. steppers; omit for the family's own conventions.",
    ("get_style", "blend_with"): "A second style for a hybrid, e.g. vallenato; omit for one style.",
    ("get_style", "blend_weight"): "0-1: how much blend_with colors the first style (0.35 colors, 0.5 is even).",
    ("add_arrangement_marker", "name"): "Locator name (Live 11 numbers locators and ignores it).",
    ("add_arrangement_marker", "bar"): "1-based bar, in the song's time signature. Give bar or beat, not both.",
    ("add_arrangement_marker", "beat"): "Position in beats (quarter notes) from the start. Give bar or beat, not both.",
    ("rename_track", "name"): "The new name.",
    ("export_template", "name"): "Template name or id from list_templates.",
    ("get_template_details", "name"): "Template name or id from list_templates.",
    ("import_template", "source"): "JSON text of an aca.template v2 document, or a path to a .json file.",
    ("import_template", "rename"): "Store the template under this name instead of the one in the file.",
    ("explain_pattern", "pattern"): "A library pattern as role/name, e.g. drums/one_drop; or give a clip instead.",
    ("explain_progression", "progression"): "Roman numerals or chord names, e.g. \"ii V I\" or \"Am F C G\".",
    ("teach_transition", "kind"): "build, fill, breakdown, drop, riser or filter_sweep.",
    ("create_exercise", "focus"): "drums, groove, harmony or arrangement; omit to pick from the project.",
    ("ask_coach", "question"): "The producer's question in their own words.",
}


def describe_parameters(tool_name: str, schema: Dict[str, object]) -> None:
    """Fill in missing parameter descriptions of one tool's input schema, in place."""
    props = schema.get("properties")
    if not isinstance(props, dict):
        return
    for param, spec in props.items():  # pyright: ignore[reportUnknownVariableType]
        if isinstance(spec, dict) and "description" not in spec:
            text = TOOL_PARAM_DOCS.get((tool_name, str(param))) or PARAM_DOCS.get(str(param))  # pyright: ignore[reportUnknownArgumentType]
            if text:
                spec["description"] = text


def group_of(tool: str) -> str | None:
    return next((gid for gid, _, tools in GROUPS if tool in tools), None)


def tool_annotations(tool: str) -> ToolAnnotations:
    title = next((t for _, t, tools in GROUPS if tool in tools), None)
    return ToolAnnotations(title=title, readOnlyHint=tool in READ_ONLY, destructiveHint=tool in DESTRUCTIVE,
                           idempotentHint=tool in READ_ONLY, openWorldHint=False)


def selected_profile() -> str:
    from aca import profile as profile_mod
    from aca.paths import env
    name = (env("ACA_TOOL_PROFILE") or "").strip().lower()
    if not name:
        prof, _ = profile_mod.load()
        name = (prof.tool_profile or DEFAULT_PROFILE).lower()
    return name if name in PROFILES else DEFAULT_PROFILE


def apply(mcp: FastMCP, profile: str | None = None) -> Dict[str, object]:
    """Annotate every tool and keep only the selected profile's tools. Returns what was applied."""
    name = profile or selected_profile()
    tools = mcp._tool_manager._tools  # pyright: ignore[reportPrivateUsage]
    keep = PROFILES[name]
    removed: List[str] = []
    for tool_name in list(tools):
        if keep is not None and tool_name not in keep:
            tools.pop(tool_name)
            removed.append(tool_name)
            continue
        tools[tool_name].annotations = tool_annotations(tool_name)
        describe_parameters(tool_name, tools[tool_name].parameters)
    return {"profile": name, "tools": len(tools), "removed": removed}


def describe(active: Dict[str, object] | None = None) -> Dict[str, object]:
    return {"profiles": {k: (len(v) if v is not None else "all") for k, v in PROFILES.items()},
            "active": active or {}, "groups": [{"id": gid, "title": title, "tools": tools} for gid, title, tools in GROUPS]}


__all__ = ["DEFAULT_PROFILE", "DESTRUCTIVE", "ESSENTIALS", "GROUPS", "PROFILES", "READ_ONLY", "STANDARD", "apply", "describe", "describe_parameters",
           "group_of", "selected_profile", "tool_annotations"]
