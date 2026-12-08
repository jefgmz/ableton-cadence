"""Shared service behind every MCP tool: connection, mode policy, plan/execute, status, undo.

Every change to Live goes through here, so permissions are enforced by the server:
- the effective mode comes from the producer profile's ceiling (aca.profile.effective_mode);
- changes are planned, previewed and approved per mode; destructive ones need confirm;
- execution is verified by read-back; results are reported as they really are.
"""

from __future__ import annotations

import threading
from typing import Any, Callable

from aca import capabilities, profile
from aca.contracts.daw import AdapterCapabilities, ExecutionPlan, ExecutionReport, Operation, Substitution
from aca.devices import DeviceRegistry
from aca.integrations.ableton_remote_script.adapter import RemoteScriptAdapter
from aca.integrations.ableton_remote_script.connection import get_ableton_connection
from aca.integrations.port import DawAdapter
from aca.mcp.results import Result, error, result
from aca.operations import STORE, _compensations, execute  # pyright: ignore[reportPrivateUsage]
from aca.operations.requests import finalize_plan, plan_requests

AdapterFactory = Callable[[], DawAdapter]


def _default_adapter() -> DawAdapter:
    def send(command: str, params: dict[str, Any]) -> dict[str, Any]:
        return get_ableton_connection().send_command(command, params)
    return RemoteScriptAdapter(send)


class Service:
    def __init__(self, adapter_factory: AdapterFactory = _default_adapter):
        self.adapter_factory = adapter_factory
        self._lock = threading.Lock()
        self.reports: dict[str, ExecutionReport] = {}
        self.contexts: dict[str, dict[str, Any]] = {}
        self.last: dict[str, Any] | None = None     # last completed plan, for undo

    # ── connection ───────────────────────────────────────────────────────
    def adapter(self) -> DawAdapter:
        return self.adapter_factory()

    def connected(self) -> tuple[DawAdapter, AdapterCapabilities] | Result:
        adapter = self.adapter()
        try:
            probe = adapter.probe()
        except Exception as e:  # noqa: BLE001
            return error("bridge.unreachable", "Could not reach Ableton Live: %s" % e, category="connection",
                         state="failed", alternatives=["Open Live and select AbletonCreativeAssistant as a Control Surface"])
        if not probe.connected:
            return error("bridge.unreachable", "Ableton Live is not reachable: %s" % (probe.error or "no answer"),
                         category="connection", state="failed",
                         alternatives=["Open Live", "Settings → Link, Tempo & MIDI → Control Surface: AbletonCreativeAssistant"])
        return adapter, capabilities.build(probe, adapter.supported_operations())

    def mode(self, requested: str | None) -> tuple[Any, list[str], profile.ProducerProfile]:
        prof, problems = profile.load()
        mode, notes = profile.effective_mode(requested, prof)
        return mode, problems + notes, prof

    # ── planning ─────────────────────────────────────────────────────────
    def change(self, requests: list[dict[str, Any]], mode: str | None = None, title: str = "changes",
               context: dict[str, Any] | None = None) -> Result:
        """Explicit operations (validated against the schema and this Live's capabilities)."""
        live = self.connected()
        if isinstance(live, dict):
            return live
        adapter, caps = live
        run_mode, warnings, _ = self.mode(mode)
        registry = DeviceRegistry(lambda q, cats: adapter.browse(q, cats))
        plan = plan_requests(requests, adapter.session(), caps, registry, adapter.name, run_mode)
        if isinstance(plan, list):
            unavailable = [p for p in plan if "not available here" in p]
            return error("capability.unavailable" if unavailable and len(unavailable) == len(plan) else "input.invalid",
                         "The request was not accepted: " + "; ".join(plan),
                         category="capability" if unavailable else "validation", detail={"problems": plan})
        plan = plan.model_copy(update={"title": title})
        return self.submit(plan, adapter, warnings, context)

    def submit_ops(self, title: str, ops: list[Operation], preview: list[str], mode: str | None,
                   subs: list[Substitution] | None = None, unmet: list[str] | None = None,
                   context: dict[str, Any] | None = None, allow_substitutions: bool = False) -> Result:
        """Operations built by a tool itself (already validated by that tool)."""
        live = self.connected()
        if isinstance(live, dict):
            return live
        adapter, caps = live
        missing = [o.op for o in ops if not caps.available(o.op)]
        if missing:
            reasons = {op: caps.entries[op].reason if op in caps.entries else "unknown operation" for op in set(missing)}
            return error("capability.unavailable", "Not available on this setup: %s" % reasons, category="capability",
                         detail={"unavailable": reasons})
        run_mode, warnings, prof = self.mode(None if context is None else context.get("mode"))
        allow = allow_substitutions or (run_mode == "autopilot" and prof.allow_substitutions_in_autopilot)
        plan = finalize_plan(title, ops, preview, list(subs or []), list(unmet or []), adapter.session(), adapter.name,
                             run_mode, allow_substitutions=allow)
        return self.submit(plan, adapter, warnings, context)

    def build(self, title: str, steps_for: Callable[[dict[str, Any]], list[dict[str, Any]]], mode: str | None,
              context: dict[str, Any] | None = None, preview_only: bool = False,
              allow_substitutions: bool = False) -> Result:
        """Template-engine build steps (genre sessions, templates, song structures) -> verified plan."""
        from aca.operations import plan_operations
        live = self.connected()
        if isinstance(live, dict):
            return live
        adapter, _ = live
        run_mode, warnings, prof = self.mode(mode)
        session = adapter.session()
        state = {"track_count": len(session.track_names), "return_count": len(session.return_names),
                 "return_names": list(session.return_names), "track_names": list(session.track_names),
                 "tempo": session.tempo,
                 "scenes": [{"name": sc.name, "has_clips": sc.has_clips} for sc in session.scenes]}
        allow = allow_substitutions or (run_mode == "autopilot" and prof.allow_substitutions_in_autopilot)
        plan = plan_operations(title, steps_for(state), session, DeviceRegistry(lambda q, c: adapter.browse(q, c)),
                               adapter.name, mode=run_mode, allow_substitutions=allow)
        if preview_only:
            STORE.put(plan, context or {})
            with self._lock:
                self.contexts[plan.plan_id] = dict(context or {})
            return self.pending(plan, warnings)
        return self.submit(plan, adapter, warnings, context)

    def submit(self, plan: ExecutionPlan, adapter: DawAdapter, warnings: list[str],
               context: dict[str, Any] | None) -> Result:
        STORE.put(plan, context or {})
        with self._lock:
            self.contexts[plan.plan_id] = dict(context or {})
        if plan.requires_approval:
            return self.pending(plan, warnings)
        return self.run(plan.plan_id, confirm=False, warnings=warnings)

    @staticmethod
    def pending(plan: ExecutionPlan, warnings: list[str] | None = None) -> Result:
        return result(False, "awaiting_approval",
                      "Nothing has changed yet. Review the plan and call execute_production_plan with this operation_id"
                      + (" and confirm=true (it deletes or replaces content)." if plan.requires_confirm else "."),
                      {"title": plan.title, "will_do": plan.preview, "approval_reasons": plan.approval_reasons,
                       "requires_confirm": plan.requires_confirm, "expires_at": plan.expires_at.isoformat(),
                       "substitutions": [s.model_dump() for s in plan.substitutions if s.cls != "exact"],
                       "cannot_do_here": plan.unmet, "operations": len(plan.operations)},
                      operation_id=plan.plan_id, warnings=warnings)

    # ── execution ────────────────────────────────────────────────────────
    def run(self, plan_id: str, confirm: bool, warnings: list[str] | None = None) -> Result:
        pending = STORE.peek(plan_id)
        if pending is not None and pending.requires_confirm and not confirm:
            return error("confirm.required", "This plan deletes or replaces content; nothing was changed. "
                         "Call again with confirm=true once the producer agrees.", category="approval",
                         operation_id=plan_id,
                         detail={"destructive": [o.label for o in pending.operations if o.impact == "destructive"]})
        taken = STORE.take(plan_id)
        if not isinstance(taken, tuple):
            status = self.reports.get(plan_id)
            msg = "This plan already ran (status %s); it cannot run twice." % status.status if status else taken.message
            return error("approval.required" if status is None else "operation.already_ran", msg, category="approval",
                         operation_id=plan_id)
        plan, _ = taken
        live = self.connected()
        if isinstance(live, dict):
            return live
        adapter = live[0]
        before = adapter.session()          # what undo restores (names, tempo, key)
        report = execute(plan, adapter)
        with self._lock:
            self.reports[plan_id] = report
            if report.status in ("completed", "completed_with_issues"):
                done = [(op, res) for op, res in zip(plan.operations, report.results) if res.status == "succeeded"]
                self.last = {"plan": plan, "done": done, "session_before": before,
                             "after": adapter.session().fingerprint, "context": self.contexts.get(plan_id, {})}
        return self.report_result(report, warnings)

    @staticmethod
    def report_result(report: ExecutionReport, warnings: list[str] | None = None) -> Result:
        ok = report.status in ("completed", "completed_with_issues")
        verification = {"status": "verified" if ok and report.unverified_count == 0 else
                        ("partial" if ok else "not_applicable"),
                        "verified_operations": report.verified_count,
                        "unverified_operations": report.unverified_count}
        messages = {"completed": "Done and verified in Live.", "completed_with_issues": "Done, with issues listed in warnings.",
                    "rolled_back": "A step failed; everything this plan changed was undone.",
                    "recovery_incomplete": "A step failed and some changes could not be undone (see data.left_behind).",
                    "refused": "Not executed."}
        errors: list[dict[str, Any]] = [report.error.model_dump()] if report.error else []
        return result(ok, report.status if report.status != "refused" else "rejected",  # type: ignore[arg-type]
                      messages.get(report.status, report.status),
                      {"rolled_back": report.rolled_back, "left_behind": report.left_behind,
                       "operations": [{"op": r.op, "status": r.status, "verified": r.verified,
                                       **({"mismatches": r.mismatches} if r.mismatches else {})} for r in report.results]},
                      operation_id=report.plan_id, warnings=list(warnings or []) + report.issues, errors=errors,
                      verification=verification)

    def status(self, operation_id: str) -> Result:
        plan = STORE.peek(operation_id)
        if plan is not None:
            return self.pending(plan)
        report = self.reports.get(operation_id)
        if report is not None:
            return self.report_result(report)
        from aca.operations import journal
        entries = journal.read(operation_id)
        if entries:
            end = [e for e in entries if e.get("event") == "end"]
            return result(True, "completed", "Found in the local journal (from an earlier server session).",
                          {"journal": entries[-50:], "final": end[-1] if end else None}, operation_id=operation_id)
        return error("operation.unknown", "No plan or execution with this id.", operation_id=operation_id)

    # ── undo ─────────────────────────────────────────────────────────────
    def undo_last(self, confirm: bool) -> Result:
        with self._lock:
            last = self.last
        if last is None:
            return error("undo.nothing", "Nothing to undo in this server session.", state="rejected")
        live = self.connected()
        if isinstance(live, dict):
            return live
        adapter = live[0]
        if adapter.session().fingerprint != last["after"]:
            return error("session.changed", "The set changed after that operation; undoing it now could remove "
                         "your own work. Undo it in Live (Cmd/Ctrl+Z) or by hand.", category="conflict")
        plan: ExecutionPlan = last["plan"]
        undo_ops = _compensations(plan, last["done"], last["session_before"])
        restores: list[dict[str, Any]] = last["context"].get("restore_notes", [])
        for r in restores:
            undo_ops.append(Operation(op_id="restore%d" % len(undo_ops), op="notes.replace",
                                      args={"track_index": r["track_index"], "clip_index": r["clip_index"],
                                            "notes": r["notes"]}, label="restore previous notes", impact="modify"))
        if not undo_ops:
            return error("undo.nothing", "That operation has nothing this server can undo.", state="rejected")
        if not confirm:
            return result(False, "awaiting_approval", "Undo removes what operation %s created and restores what it "
                          "changed. Call again with confirm=true." % plan.plan_id,
                          {"will_do": [o.label for o in undo_ops]}, operation_id=plan.plan_id)
        done: list[str] = []
        failed: list[str] = []
        from aca.operations import journal
        for op in undo_ops:
            res = adapter.execute(op)
            journal.record(plan.plan_id, "undo", op=op.op, status=res.status, args=op.args)
            (done if res.status == "succeeded" else failed).append(
                op.label if res.status == "succeeded" else "%s: %s" % (op.label, res.error.message if res.error else "failed"))
        with self._lock:
            self.last = None
        return result(not failed, "completed" if not failed else "recovery_incomplete",
                      "Undone." if not failed else "Partly undone.", {"undone": done, "failed": failed},
                      operation_id=plan.plan_id, warnings=failed)


SERVICE = Service()
