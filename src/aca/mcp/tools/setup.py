"""First-run setup from inside the MCP client: install or update the Remote Script in Live's User Library.

People who install Cadence with one click (the Claude Desktop bundle) have no terminal for `cadence-install`.
This tool does the same work, after showing what it would change: without confirm it only reports where the
script would go and what is there now; with confirm=true it copies the script (backing up a different one),
writes the bridge token, and says the two steps only the producer can do in Live.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, List

from mcp.server.fastmcp import FastMCP

from aca.integrations.ableton_remote_script import install
from aca.mcp.results import Result, error, read_ok, result

NEXT_STEPS = [
    "Quit Live completely and open it again (Live loads a new Remote Script only when it starts)",
    "In Live: Settings → Link, Tempo & MIDI → Control Surface: choose AbletonCreativeAssistant (Input and Output: None)",
    "Ask: \"What do I have open in Live?\" to check the connection",
]
_VERSION = re.compile(r'^SCRIPT_VERSION\s*=\s*"([^"]+)"', re.MULTILINE)


def _installed_version(folder: Path) -> str | None:
    try:
        match = _VERSION.search((folder / install.REMOTE_SCRIPT_FOLDER_NAME / "__init__.py").read_text(encoding="utf-8"))
    except OSError:
        return None
    return match.group(1) if match else None


def register(mcp: FastMCP) -> None:
    @mcp.tool()
    def install_remote_script(confirm: bool = False) -> Result:
        """Install or update Cadence's Remote Script in Live's User Library, the part that runs inside Live.
        Without confirm it changes nothing and reports where the script goes and which version is there now;
        with confirm=true it copies the script (an existing different copy is backed up as __init__.py.bak) and
        writes the shared bridge token. Afterwards Live must be restarted and AbletonCreativeAssistant chosen as
        a Control Surface: the result lists those steps."""
        targets = install.discover_user_library_remote_script_dirs()
        expected = install.EXPECTED_REMOTE_SCRIPT_VERSION
        found: List[Dict[str, Any]] = [{"folder": str(t), "installed_version": _installed_version(t)} for t in targets]
        if not targets:
            return error("setup.no_user_library",
                         "Live's User Library was not found. Open Live once (it creates the User Library), or create "
                         "the 'Remote Scripts' folder in your User Library and try again.", category="validation",
                         state="failed", alternatives=["Run `cadence-install --target <Remote Scripts folder>` "
                                                       "from a terminal"])
        if not confirm:
            current = [f for f in found if f["installed_version"] == expected]
            summary = ("The Remote Script %s is already installed; nothing to do unless Live runs an older one."
                       % expected if len(current) == len(found) else
                       "Ready to install Remote Script %s into %s. Nothing was changed: call again with confirm=true."
                       % (expected, ", ".join(f["folder"] for f in found)))
            return read_ok(summary, {"version": expected, "targets": found, "next_steps": NEXT_STEPS})
        results = install.install_remote_script()
        failed = [r for r in results if r.get("status") == "error"]
        data = {"version": expected, "results": results, "next_steps": NEXT_STEPS}
        if failed:
            return error("setup.install_failed", "The Remote Script could not be installed: %s" % "; ".join(
                str(r.get("detail")) for r in failed), category="internal", state="failed", detail=data)
        changed = [r for r in results if r.get("status") in ("installed", "updated")]
        message = ("Remote Script %s installed. Now restart Live and choose AbletonCreativeAssistant as a Control "
                   "Surface." % expected if changed else
                   "Remote Script %s was already up to date; if Live doesn't connect, restart it." % expected)
        return result(True, "completed", message, data)
