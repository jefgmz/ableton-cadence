"""Manual live check: force a failure mid-build in the open Live set and compare state.

Run with Live open and the AbletonCreativeAssistant control surface selected:
    uv run python tests/live/rollback_check.py
Exit code 0 only if the set is identical before and after.
"""
import sys

from aca.contracts.daw import ErrorInfo, OperationResult
import json
from pathlib import Path
from aca.devices import DeviceRegistry
from aca.integrations.ableton_remote_script.connection import get_ableton_connection
from aca.mcp.service import _default_adapter
from aca.operations import execute, plan_operations
from aca.templates import engine

real = _default_adapter()
conn = get_ableton_connection()


class FailOnThirdTrack:
    name = real.name

    def __init__(self):
        self.n = 0

    def __getattr__(self, attr):
        return getattr(real, attr)

    def execute(self, op):
        if op.op == "track.create_midi":
            self.n += 1
            if self.n == 3:
                return OperationResult(op_id=op.op_id, op=op.op, status="failed",
                                       error=ErrorInfo(code="daw.rejected", category="daw",
                                                       message="forced failure for rollback test"))
        return real.execute(op)


def snapshot():
    s = conn.send_command("get_session_snapshot", {"include_notes": False, "include_params": False})
    key = conn.send_command("lom_get", {"queries": [{"path": [], "props": ["root_note", "scale_name"]}]})
    return {"tempo": s["session"]["tempo"], "key": key["results"][0]["values"],
            "tracks": [(t["name"], [d["name"] for d in t["devices"]],
                        [sl["index"] for sl in t["clip_slots"] if sl["has_clip"]]) for t in s["tracks"]],
            "returns": [r["name"] for r in s["return_tracks"]],
            "scenes": [x["name"] for x in s["scenes"]],
            "cues": [c["time"] for c in s["cue_points"]]}


before = snapshot()
session = real.session()
resolved = {"spec": json.loads((Path(__file__).resolve().parents[1] / "fixtures" / "build_specs" /
                               "house_four_tracks.json").read_text())}
state = {"track_count": len(session.track_names), "return_count": len(session.return_names),
         "return_names": session.return_names, "scenes": [{"name": x.name, "has_clips": x.has_clips} for x in session.scenes]}
steps = engine.plan_build(resolved["spec"], state)["steps"]
plan = plan_operations("rollback check", steps, session, DeviceRegistry(lambda q, c: real.browse(q, c)), real.name)
report = execute(plan, FailOnThirdTrack())
print("status:", report.status)
print("rolled back:", report.rolled_back)
print("left behind:", report.left_behind)
print("issues:", report.issues)
after = snapshot()
same = after == before
print("SET IDENTICAL TO BEFORE:", same)
for k in before:
    if before[k] != after[k]:
        print(" DIFF", k, "\n  before:", before[k], "\n  after: ", after[k])
sys.exit(0 if same else 1)
