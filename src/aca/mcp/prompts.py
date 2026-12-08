"""Reusable prompts: workflows the client can offer to the producer."""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP

FLOW = ("Plan before changing anything: preview first, show the producer the plan (what will be created, sound "
        "substitutions, what this Live cannot do) and execute only after they agree. Report what Live actually shows.")


def register(mcp: FastMCP) -> None:
    @mcp.prompt()
    def start_new_song(genre: str, idea: str = "") -> str:
        """Start a new song in a genre."""
        return ("The producer wants to start a %s track. %s\nCall get_session_context. Either plan_from_idea with their "
                "words, or list_templates(genre='%s') and preview_template for a ready setup. Present the plan briefly "
                "with its reasons, let them choose, then build_from_idea or build_template. Offer audition before "
                "they approve more. %s" % (genre, idea, genre, FLOW))

    @mcp.prompt()
    def create_production_template(genre: str = "", from_current_set: bool = False) -> str:
        """Create a reusable production template."""
        if from_current_set:
            return "Save the open set as a personal template with save_template(name, from_session=true). Ask for a name first."
        return ("Help the producer design a %s template: start from get_template_details of the closest built-in, ask "
                "what to change, then save_template(name, base=..., changes=...). Nothing in Live changes." % (genre or "genre"))

    @mcp.prompt()
    def generate_drum_groove(genre: str = "", target_track: str = "") -> str:
        """Generate a drum groove and optionally write it to a clip."""
        return ("Call generate_part(role='drums', tag='%s') to list patterns, pick one with the producer, render it, and "
                "only write it (write_to an empty slot%s or a new track) if they want. %s" %
                (genre, " on " + target_track if target_track else "", FLOW))

    @mcp.prompt()
    def create_bassline(key: str = "", progression: str = "") -> str:
        """Create a bass line that fits the project."""
        return ("Call diagnose_project(areas=['musical']) for the key and chords already in the set. Then "
                "generate_part(role='bass') to list patterns, render two that fit key '%s' and progression '%s' (use the "
                "detected ones if these are empty), audition, and write the chosen one to an empty slot. %s"
                % (key, progression, FLOW))

    @mcp.prompt()
    def generate_chord_progression(key: str = "", mood: str = "") -> str:
        """Find a chord progression for a key and mood."""
        return ("Suggest two progressions in '%s' that fit the mood '%s', explain each with explain_progression, then "
                "render the chosen one with generate_part(role='chords'). %s" % (key, mood, FLOW))

    @mcp.prompt()
    def develop_arrangement(genre: str = "") -> str:
        """Turn loops into a song structure."""
        return ("Call diagnose_project(areas=['arrangement']). Propose sections (names, bars, what plays) for %s, use "
                "create_song_structure for scenes, add_transition_automation for builds, then arrange_scenes to lay them "
                "out in the Arrangement. %s" % (genre or "the track", FLOW))

    @mcp.prompt()
    def analyze_project() -> str:
        """Review the open project."""
        return ("Call diagnose_project. Summarize findings by priority, separating facts, observations and suggestions; "
                "say plainly that sound itself is not analysed; offer concrete fixes as separate approved changes.")

    @mcp.prompt()
    def improve_track(track_name: str) -> str:
        """Improve one track."""
        return ("Read '%s' with get_track_details (or the selected track). Suggest up to three improvements (sound, part, "
                "mix) with reasons; try part changes with vary_clip(target='preview') and audition before applying any "
                "the producer approves. %s" % (track_name, FLOW))

    @mcp.prompt()
    def learn_live_feature(feature: str) -> str:
        """Learn an Ableton Live feature by doing."""
        return ("Explain '%s' with get_lesson, then offer create_exercise for a small hands-on task in the open set "
                "(planned and approved like any change), and check what the producer sees in Live." % feature)
