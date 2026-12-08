"""Capability registry (docs/architecture/CAPABILITY_MODEL.md).

answer = static definitions (what is documented) + adapter probe (what this
Live exposes now) + verification log (what was run and read back on this
Live version and OS). Never decides availability from version numbers alone.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from aca.contracts.daw import AdapterCapabilities, CapabilityEntry, ProbeResult

DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "capabilities"


def _load(name: str) -> dict[str, Any]:
    return json.loads((DATA_DIR / name).read_text(encoding="utf-8"))


def _version_tuple(version: str | None) -> tuple[int, ...]:
    if not version:
        return ()
    parts: list[int] = []
    for piece in version.split("."):
        digits = "".join(ch for ch in piece if ch.isdigit())
        if not digits:
            break
        parts.append(int(digits))
    return tuple(parts)


def _matches(rule: str, version: tuple[int, ...]) -> bool:
    """Tiny comparator for rules like '<12' or '>=11.0'."""
    if not version:
        return False
    for op in ("<=", ">=", "<", ">", "=="):
        if rule.startswith(op):
            target = _version_tuple(rule[len(op):])
            current = version[: len(target)]
            return {"<=": current <= target, ">=": current >= target, "<": current < target,
                    ">": current > target, "==": current == target}[op]
    return False


def build(probe: ProbeResult, supported: set[str]) -> AdapterCapabilities:
    # One integration today; the SDK adapter will add its own definitions file (D19).
    static = _load("remote_script.json")
    verified_log = _load("verified.json")
    target = probe.daw.target_key
    verified_ops = set(verified_log.get(target, {}).get("operations", []))
    version = _version_tuple(probe.daw.version)
    platform = {"darwin": "macos", "win32": "windows"}.get(probe.daw.platform or "", None)

    entries: dict[str, CapabilityEntry] = {}
    for op, spec in static["operations"].items():
        limitations: list[str] = list(spec.get("limitations", []))
        by_version: dict[str, list[str]] = spec.get("limitations_by_version") or {}
        for rule, notes in by_version.items():
            if _matches(rule, version):
                limitations.extend(notes)
        present = probe.connected and op in supported
        min_version = str(spec.get("daw_versions") or "")
        too_old = bool(version) and min_version.startswith(">=") and not _matches(min_version, version)
        reason = None
        if not probe.connected:
            reason = "Not connected to Live"
        elif too_old:
            reason = "Requires Live %s; this is Live %s" % (min_version[2:], probe.daw.version)
        elif not present:
            reason = "The installed Remote Script does not provide this operation"
        present = present and not too_old
        entries[op] = CapabilityEntry(
            op=op,
            available=present,
            integration="remote_script",
            daw_versions=spec.get("daw_versions"),
            requires=list(spec.get("requires", [])),
            limitations=limitations,
            verification="verified" if op in verified_ops else spec.get("verification", "unverified"),
            verified_on=[target] if op in verified_ops else [],
            reason=reason,
        )
    for op, why in static.get("not_available", {}).items():
        entries[op] = CapabilityEntry(op=op, available=False, integration="none", reason=why)
    if platform is None and probe.connected:
        for entry in entries.values():
            entry.limitations.append("Platform '%s' is not a supported target" % probe.daw.platform)
    return AdapterCapabilities(adapter=probe.adapter, daw=probe.daw, entries=entries)


def summary(caps: AdapterCapabilities) -> dict[str, Any]:
    """Brief §5 view: version, integration, operations by area, optional features."""
    static = _load("remote_script.json")["operations"]
    areas: dict[str, dict[str, list[str]]] = {}
    for op, entry in caps.entries.items():
        area = static.get(op, {}).get("area", "not_available")
        bucket = areas.setdefault(area, {"available": [], "unavailable": []})
        bucket["available" if entry.available else "unavailable"].append(op)
    return {
        "daw": caps.daw.model_dump(),
        "integration": caps.adapter,
        "verified_target": caps.daw.target_key,
        "areas": areas,
        "device_access": {"native_and_presets_via_browser": caps.available("browser.search"),
                          "plugin_internal_libraries": False},
        "midi_editing": {"session_clips": caps.available("clip.create_with_notes"),
                         "arrangement_clips": False},
        "limitations": {op: e.limitations for op, e in caps.entries.items() if e.limitations},
        "unverified_on_this_setup": sorted(op for op, e in caps.entries.items()
                                           if e.available and e.verification != "verified"),
    }
