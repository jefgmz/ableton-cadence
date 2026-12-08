"""Cross-platform onboarding: checks that report, and actions that only run with explicit approval.

Each check returns {id, title, status, detail, action?}; status is ok | warning | error | info | todo.
Nothing here assumes a platform: what can't be detected is reported as unknown, never guessed.
"""

from __future__ import annotations

import platform
import shutil
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

Check = Dict[str, Any]
SUPPORTED = {"darwin": "macOS", "win32": "Windows"}


def _check(id: str, title: str, status: str, detail: str, **extra: Any) -> Check:
    return {"id": id, "title": title, "status": status, "detail": detail, **extra}


def check_os() -> Check:
    name = SUPPORTED.get(sys.platform)
    if name:
        return _check("os", "Operating system", "ok", "%s %s (%s)" % (name, platform.release(), platform.machine()),
                      platform=sys.platform)
    return _check("os", "Operating system", "warning",
                  "%s: Ableton Live runs on macOS and Windows only. Templates, ideas and MIDI export work here; "
                  "connecting to Live needs Live on a Mac or PC" % platform.system(), platform=sys.platform)


def check_runtime() -> Check:
    ok = sys.version_info >= (3, 10)
    missing: List[str] = []
    for mod in ("mcp", "pydantic", "starlette", "uvicorn"):
        try:
            __import__(mod)
        except ImportError:
            missing.append(mod)
    uv = shutil.which("uv")
    detail = "Python %s; packages %s" % (platform.python_version(), "ok" if not missing else "missing: " + ", ".join(missing))
    detail += "; uv %s" % ("found" if uv else "not found (only needed to run from source)")
    return _check("runtime", "Runtime", "ok" if ok and not missing else "error", detail, python=platform.python_version())


def ableton_installations() -> List[Dict[str, str]]:
    """Live installations found in the usual places. An empty list means 'not found', not 'not installed'."""
    found: List[Dict[str, str]] = []
    roots: List[Path] = []
    if sys.platform == "darwin":
        roots = [Path("/Applications"), Path.home() / "Applications"]
        for r in roots:
            for app in sorted(r.glob("Ableton Live*.app")) if r.is_dir() else []:
                found.append({"name": app.stem, "path": str(app)})
    elif sys.platform == "win32":
        import os
        for base in (os.environ.get("ProgramData"), os.environ.get("ProgramFiles")):
            if base:
                root = Path(base) / "Ableton"
                for d in sorted(root.glob("Live*")) if root.is_dir() else []:
                    found.append({"name": d.name, "path": str(d)})
    return found


def check_ableton() -> Check:
    from aca.integrations.ableton_remote_script.install import _live_preference_dirs  # pyright: ignore[reportPrivateUsage]
    apps = ableton_installations() if sys.platform in SUPPORTED else []
    prefs = [p.name for p in _live_preference_dirs()] if sys.platform in SUPPORTED else []
    if apps or prefs:
        parts = [a["name"] for a in apps] + (["preferences for %s" % ", ".join(prefs)] if prefs else [])
        return _check("ableton", "Ableton Live", "ok", "Found: %s" % ", ".join(parts), installations=apps, preferences=prefs)
    return _check("ableton", "Ableton Live", "warning",
                  "Not found in the usual folders. If Live is installed elsewhere, continue: the connection check is "
                  "what counts", installations=[], preferences=[])


def check_integrations() -> Check:
    methods = [{"id": "remote_script", "name": "Remote Script (control surface)", "status": "supported",
                "requires": "Live 11 or newer (verified on 11.3); uses the User Library's Remote Scripts folder"},
               {"id": "live_extensions", "name": "Live 12.3 extensions (native device insertion)", "status": "partial",
                "requires": "Live 12.3+; detected automatically once connected"},
               {"id": "sdk_adapter", "name": "Official SDK adapter", "status": "planned", "requires": "not available yet (D19)"}]
    return _check("integrations", "Integration methods", "info", "Remote Script is the supported method", methods=methods)


def install_preview() -> Check:
    """What installing the Remote Script would do, without doing it."""
    from aca.integrations.ableton_remote_script import install
    try:
        src = install.bundled_remote_script_init().read_bytes()
    except FileNotFoundError as e:
        return _check("install", "Remote Script", "error", str(e))
    targets = install.discover_user_library_remote_script_dirs()
    if not targets:
        return _check("install", "Remote Script", "error",
                      "No Ableton User Library found. Open Live once, or create the 'Remote Scripts' folder inside your "
                      "User Library (Live: Settings > Library shows where it is)", plan=[])
    plan: List[Dict[str, Any]] = []
    for root in targets:
        dest = root / install.REMOTE_SCRIPT_FOLDER_NAME / "__init__.py"
        if not dest.exists():
            plan.append({"path": str(dest), "will": "install"})
        elif dest.read_bytes() == src:
            plan.append({"path": str(dest), "will": "nothing (already up to date)"})
        else:
            plan.append({"path": str(dest), "will": "update", "backup": str(dest.with_suffix(".py.bak"))})
    changes = [p for p in plan if p["will"] in ("install", "update")]
    status = "ok" if not changes else "todo"
    detail = ("Installed and up to date" if not changes else
              "%d location(s) to %s; an existing different file is backed up first" % (
                  len(changes), "/".join(sorted({p["will"] for p in changes}))))
    return _check("install", "Remote Script", status, detail, plan=plan,
                  action={"id": "install", "label": "Install Remote Script", "needs_confirm": True} if changes else None)


def run_install(confirm: bool) -> Check:
    if not confirm:
        return _check("install", "Remote Script", "todo", "Nothing was installed: confirm to install")
    from aca.integrations.ableton_remote_script import install
    results = install.install_remote_script()
    bad = [r for r in results if r.get("status") == "error"]
    return _check("install", "Remote Script", "error" if bad else "ok",
                  "; ".join("%s: %s" % (r.get("status"), r.get("detail")) for r in results),
                  results=results, next="Restart Live, then choose AbletonCreativeAssistant in Settings > Link, Tempo & MIDI > "
                                        "Control Surface")


def check_connection(probe: Callable[[], Any]) -> Check:
    try:
        p = probe()
    except Exception as e:  # noqa: BLE001
        return _check("connection", "Connection to Live", "error", "Could not reach Live: %s" % e)
    if not p.connected:
        return _check("connection", "Connection to Live", "error",
                      "Live is not answering (%s). Open Live and select AbletonCreativeAssistant as a Control Surface" % (
                          p.error or "no answer"))
    return _check("connection", "Connection to Live", "ok", "Live %s on %s, bridge %s" % (
        p.daw.version, p.daw.platform, p.daw.bridge), live_version=p.daw.version)


def check_capabilities(caps: Optional[Any]) -> Check:
    if caps is None:
        return _check("capabilities", "Capabilities", "todo", "Connect to Live to detect what this setup supports")
    available = [op for op, e in caps.entries.items() if e.available]
    unverified = [op for op, e in caps.entries.items() if e.available and e.verification != "verified"]
    return _check("capabilities", "Capabilities", "ok" if not unverified else "warning",
                  "%d operations available%s" % (len(available), "; %d not yet verified on this Live version" % len(
                      unverified) if unverified else ""), available=len(available), unverified=unverified)


def check_profile(exists: bool) -> Check:
    return _check("profile", "Producer profile", "ok" if exists else "todo",
                  "Saved" if exists else "Optional: tell the assistant your level and setup (you can skip this)")


__all__ = ["ableton_installations", "check_ableton", "check_capabilities", "check_connection", "check_integrations",
           "check_os", "check_profile", "check_runtime", "install_preview", "run_install"]
