"""Tool catalogue: groups, profiles and annotations.

Profiles keep the surface small for clients that work better with fewer tools:
- essentials (19): set up, start, create, listen, arrange, get help, approve and undo;
- standard (34): essentials plus editing, devices, automation and explanations;
- full: everything.
Choose with ACA_TOOL_PROFILE or "tool_profile" in the producer profile; the default is full. Every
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

READ_ONLY = {
    *GROUPS[0][2], "get_available_devices", "get_device_parameters", "list_styles", "get_style", "interpret_idea",
    "plan_from_idea", "list_templates", "get_template_details", "preview_template", "diagnose_project", "ask_coach",
    "get_lesson", "explain_pattern", "analyze_audio", "get_operation_status",
}
DESTRUCTIVE = {"delete_track", "modify_midi_notes", "vary_clip", "undo_last_operation", "execute_production_plan"}
# Changes Live only after approval, or not at all; never deletes: annotated as non-destructive writes.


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
        name = (prof.tool_profile or "full").lower()
    return name if name in PROFILES else "full"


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
    return {"profile": name, "tools": len(tools), "removed": removed}


def describe(active: Dict[str, object] | None = None) -> Dict[str, object]:
    return {"profiles": {k: (len(v) if v is not None else "all") for k, v in PROFILES.items()},
            "active": active or {}, "groups": [{"id": gid, "title": title, "tools": tools} for gid, title, tools in GROUPS]}


__all__ = ["DESTRUCTIVE", "ESSENTIALS", "GROUPS", "PROFILES", "READ_ONLY", "STANDARD", "apply", "describe",
           "group_of", "selected_profile", "tool_annotations"]
