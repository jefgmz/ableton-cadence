"""One result shape for every tool (brief: success, operation id, message, data, warnings,
errors, verification). `success` is true only when the requested thing actually happened;
a plan waiting for approval is `success: false, state: "awaiting_approval"`."""

from __future__ import annotations

from typing import Any, Literal

State = Literal["completed", "completed_with_issues", "awaiting_approval", "rejected", "failed",
                "rolled_back", "recovery_incomplete", "unavailable"]
Result = dict[str, Any]


def result(success: bool, state: State, message: str, data: Any = None, *, operation_id: str | None = None,
           warnings: list[str] | None = None, errors: list[dict[str, Any]] | None = None,
           verification: dict[str, Any] | None = None) -> Result:
    return {"success": success, "state": state, "operation_id": operation_id, "message": message,
            "data": data if data is not None else {}, "warnings": list(warnings or []),
            "errors": list(errors or []), "verification": verification or {"status": "not_applicable"}}


def read_ok(message: str, data: Any, warnings: list[str] | None = None) -> Result:
    return result(True, "completed", message, data, warnings=warnings)


def error(code: str, message: str, *, category: str = "validation", state: State = "rejected",
          detail: dict[str, Any] | None = None, alternatives: list[str] | None = None,
          operation_id: str | None = None, changed_state: str = "none") -> Result:
    return result(False, state, message, operation_id=operation_id, errors=[{
        "code": code, "category": category, "message": message, "detail": detail or {},
        "alternatives": alternatives or [], "changed_state": changed_state}])
