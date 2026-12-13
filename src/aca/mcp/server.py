"""Ableton Creative Assistant MCP server (stdio).

Tools, resources and prompts are registered from aca.mcp.tools.* / resources / prompts.
Every tool returns the same result shape (aca.mcp.results); every change to Live goes
through aca.mcp.service (mode policy, plan, approval, verified execution, undo).
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import Any, AsyncGenerator, Dict

from mcp.server.fastmcp import FastMCP

from aca.integrations.ableton_remote_script.connection import disconnect, get_ableton_connection

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger("aca")

INSTRUCTIONS = (
    "Ableton Creative Assistant: plan before changing anything. Tools that change the set return a plan "
    "(state awaiting_approval, operation_id) unless the producer's profile allows autopilot; show it to the "
    "producer and call execute_production_plan(operation_id) after they agree (confirm=true for deletions). "
    "success=true means Live was changed and read back; check warnings and verification.")


@asynccontextmanager
async def server_lifespan(server: FastMCP) -> AsyncGenerator[Dict[str, Any], None]:
    logger.info("Ableton Creative Assistant starting up")
    try:
        try:
            get_ableton_connection()
        except Exception as e:  # noqa: BLE001 - Live may simply be closed
            logger.warning("Live not reachable at startup (%s); tools will report it", e)
        yield {}
    finally:
        disconnect()
        logger.info("Ableton Creative Assistant shut down")


mcp = FastMCP("cadence", instructions=INSTRUCTIONS, lifespan=server_lifespan)

from aca.mcp import prompts, resources  # noqa: E402
from aca.mcp.tools import analysis, coach, compose, creative, edit, perform, session, setup, templates  # noqa: E402

for module in (session, setup, edit, creative, templates, compose, analysis, coach, perform):
    module.register(mcp)
resources.register(mcp)
prompts.register(mcp)

from aca.mcp import catalog  # noqa: E402

_active: dict[str, object] = dict(catalog.apply(mcp, "full"))   # annotate every tool; the profile applies at start


@mcp.resource("server://tools", mime_type="application/json")
def server_tools() -> str:
    """Tool groups, the available profiles (essentials, standard, full) and the active one."""
    import json
    return json.dumps(catalog.describe(_active), indent=2)


def _check() -> int:
    """Installation check: versions, tool profile, data and whether Live answers. Changes nothing."""
    import sys

    from aca.analysis import audio
    from aca.integrations.ableton_remote_script.install import (
        EXPECTED_REMOTE_SCRIPT_VERSION, discover_user_library_remote_script_dirs, version_advice)
    from aca.paths import user_data_dir
    from aca.templates.library import TemplateLibrary
    lines = ["Cadence %s (Python %s, %s)" % (_version(),
                                                             sys.version.split()[0], sys.platform),
             "Tool profile: %s (%s tools)" % (_active["profile"], _active["tools"]),
             "Templates: %d; data folder: %s" % (len(TemplateLibrary().entries), user_data_dir()),
             "Audio analyzers: %s" % (", ".join(audio.analyzers()) or "none (optional: aca-audio)"),
             "Remote Script %s; User Library Remote Scripts: %s" % (
                 EXPECTED_REMOTE_SCRIPT_VERSION, ", ".join(str(p) for p in discover_user_library_remote_script_dirs()) or "not found")]
    from aca.mcp.service import SERVICE
    live = SERVICE.connected()
    if isinstance(live, dict):
        lines.append("Live: %s" % live["message"])
    else:
        bridge = str(live[1].daw.bridge or "")
        running = bridge.rsplit(" ", 1)[-1] if bridge else "unknown"
        lines.append("Live: connected, Live %s; running Remote Script %s" % (live[1].daw.version, running))
        advice = version_advice(running)
        if advice:
            lines.append("  " + advice)
    print("\n".join(lines))
    return 0


def _version() -> str:
    import importlib.metadata as md
    for dist in ("ableton-cadence", "ableton-creative-assistant"):     # the distribution was renamed in 0.1
        try:
            return md.version(dist)
        except md.PackageNotFoundError:
            continue
    return "unknown"


def main() -> None:
    import argparse
    import sys
    parser = argparse.ArgumentParser(prog="cadence",
                                     description="Cadence: MCP server for Ableton Live (stdio). Run it without options from your MCP "
                                                 "client; use --check to test the installation.")
    parser.add_argument("--version", action="store_true", help="print the version and exit")
    parser.add_argument("--check", action="store_true", help="check the installation and the connection to Live, then exit")
    parser.add_argument("--profile", choices=sorted(catalog.PROFILES), help="tool profile (else ACA_TOOL_PROFILE or the producer profile)")
    args = parser.parse_args()
    if args.version:
        print(_version())
        return
    _active.clear()
    _active.update(catalog.apply(mcp, args.profile))
    if args.check:
        sys.exit(_check())         # ACA_TOOL_PROFILE or the producer profile's tool_profile
    logging.getLogger("aca").info("Tool profile %s: %s tools", _active["profile"], _active["tools"])
    mcp.run()


if __name__ == "__main__":
    main()
