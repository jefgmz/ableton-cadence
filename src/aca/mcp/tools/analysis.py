"""Workflow tools around plans: approve and run, check status, undo."""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP

from aca.mcp.results import Result
from aca.mcp.service import SERVICE


def register(mcp: FastMCP) -> None:
    @mcp.tool()
    def execute_production_plan(operation_id: str, confirm: bool = False) -> Result:
        """Run a plan the producer approved (any change tool returns one with an operation_id). Each plan runs at
        most once; confirm=true is required when it deletes or replaces content. Every step is verified by
        reading Live back; if a critical step fails, everything the plan changed is undone."""
        return SERVICE.run(operation_id, confirm)

    @mcp.tool()
    def get_operation_status(operation_id: str) -> Result:
        """Status of a plan: awaiting approval (with what it will do), executed (with its verified report), or
        found in the local journal from an earlier session."""
        return SERVICE.status(operation_id)

    @mcp.tool()
    def undo_last_operation(confirm: bool = False) -> Result:
        """Undo the last executed plan of this server session: removes what it created and restores what it
        changed (names, tempo, key, notes, automation, Arrangement clips). Refused if the set changed since.
        Needs confirm=true."""
        return SERVICE.undo_last(confirm)
