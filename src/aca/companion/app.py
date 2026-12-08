"""Companion API: a local HTTP API over the shared backend (no MCP transport involved).

Security: binds to 127.0.0.1 only; every /api call needs the per-launch token (header X-ACA-Token) and a
Host header naming this machine, which blocks other web pages and DNS-rebinding from driving it.
Changes to Live go through the same Service as the MCP server: planned, previewed, approved per mode,
verified and undoable. Analysis and previews never change the set.
"""

from __future__ import annotations

import json
import secrets
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, List, Optional

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from aca import profile as profile_mod
from aca.companion import onboarding, settings
from aca.mcp.results import Result, error, read_ok
from aca.mcp.service import SERVICE, Service

STATIC = Path(__file__).resolve().parent / "static"
Handler = Callable[[Request], Awaitable[Response]]


def _json(result: Result, status: int = 200) -> JSONResponse:
    if not result.get("success") and status == 200 and result.get("state") not in ("awaiting_approval",):
        errs: List[Dict[str, Any]] = list(result.get("errors") or [{}])
        code = str(errs[0].get("code", "")) if errs else ""
        status = 409 if str(code).startswith("conflict") else 503 if code == "bridge.unreachable" else 400
    return JSONResponse(result, status_code=status)


async def _body(request: Request) -> Dict[str, Any]:
    try:
        data = await request.json()
    except ValueError:
        return {}
    return dict(data) if isinstance(data, dict) else {}  # pyright: ignore[reportUnknownArgumentType]


class Companion:
    def __init__(self, service: Service = SERVICE, token: Optional[str] = None, port: int = 0):
        self.service = service
        self.token = token or secrets.token_urlsafe(24)
        self.port = port

    # ── helpers ──────────────────────────────────────────────────────────
    def _live(self) -> Any:
        return self.service.connected()

    def _styles(self) -> Any:
        from aca.paths import user_data_dir
        from aca.styles import StyleLibrary
        return StyleLibrary(extra_dirs=[user_data_dir() / "styles"])

    # ── home ─────────────────────────────────────────────────────────────
    async def status(self, request: Request) -> Response:
        from aca import capabilities as caps_mod
        mode, notes, prof = self.service.mode(None)
        s, _, _ = settings.load_settings()
        base: Dict[str, Any] = {"mode": mode, "mode_notes": notes, "level": s.interface_level or prof.level or "beginner",
                                "profile_level": prof.level, "onboarding_done": s.onboarding_done}
        live = self._live()
        if isinstance(live, dict):
            down: Result = live  # pyright: ignore[reportUnknownVariableType]
            errs: List[Dict[str, Any]] = list(down.get("errors") or [{}])
            first: Dict[str, Any] = dict(errs[0]) if errs else {}
            return _json(read_ok("Live is not connected.", dict(base, connected=False, reason=down.get("message"),
                                                               alternatives=list(first.get("alternatives") or []))))
        adapter, caps = live
        try:
            o = adapter.overview()
        except Exception as e:  # noqa: BLE001
            return _json(read_ok("Connected, but the set could not be read.", dict(base, connected=True, project_error=str(e))))
        summary = caps_mod.summary(caps)
        areas = {a: {"available": len(v["available"]), "unavailable": len(v["unavailable"])} for a, v in summary["areas"].items()}
        project = {"name": o.get("set_name"), "saved": o.get("saved"), "tempo": o.get("tempo"),
                   "time_signature": o.get("time_signature"), "tracks": len(o.get("tracks", [])),
                   "returns": len(o.get("returns", [])), "scenes": o.get("scene_count"),
                   "clips": sum(len(t.get("clips", [])) for t in o.get("tracks", [])), "is_playing": o.get("is_playing")}
        return _json(read_ok("Connected to Live %s." % caps.daw.version, dict(
            base, connected=True, daw=caps.daw.model_dump(), project=project, capabilities=areas,
            unverified=summary["unverified_on_this_setup"])))

    async def history(self, request: Request) -> Response:
        from aca.operations import journal
        plans: Dict[str, Dict[str, Any]] = {}
        for e in journal.read():
            p = plans.setdefault(e["plan_id"], {"plan_id": e["plan_id"], "operations": 0, "status": "running", "undone": False})
            if e["event"] == "start":
                p.update(title=e.get("title"), started=e["ts"], planned=e.get("operations"))
            elif e["event"] == "op":
                p["operations"] += 1
            elif e["event"] == "end":
                p.update(status=e.get("status"), verified=e.get("verified"), ended=e["ts"])
            elif e["event"] == "undo":
                p["undone"] = True
        rows = sorted(plans.values(), key=lambda p: str(p.get("started", "")), reverse=True)
        limit = int(request.query_params.get("limit", "20") or 20)
        return _json(read_ok("%d operations." % len(rows), {"operations": rows[:limit]}))

    # ── onboarding ───────────────────────────────────────────────────────
    async def onboarding_checks(self, request: Request) -> Response:
        checks: List[Dict[str, Any]] = [onboarding.check_os(), onboarding.check_runtime(), onboarding.check_ableton(),
                                        onboarding.check_integrations(), onboarding.install_preview()]
        adapter = self.service.adapter()
        conn = onboarding.check_connection(adapter.probe)
        checks.append(conn)
        caps = None
        if conn["status"] == "ok":
            live = self._live()
            caps = None if isinstance(live, dict) else live[1]
        checks.append(onboarding.check_capabilities(caps))
        checks.append(onboarding.check_profile(profile_mod.path().exists()))
        checks.append({"id": "test", "title": "Safe test", "status": "todo" if conn["status"] == "ok" else "blocked",
                       "detail": "Read the set, then optionally create a test track and undo it"})
        return _json(read_ok("Onboarding checks.", {"checks": checks}))

    async def onboarding_install(self, request: Request) -> Response:
        body = await _body(request)
        return _json(read_ok("Install.", onboarding.run_install(bool(body.get("confirm")))))

    async def onboarding_test(self, request: Request) -> Response:
        """Safe test: always a read; with confirm, also create a test track and undo it, verifying the set is unchanged."""
        body = await _body(request)
        live = self._live()
        if isinstance(live, dict):
            return _json(live)  # pyright: ignore[reportUnknownArgumentType]
        adapter = live[0]
        before = adapter.session()
        steps: List[Dict[str, Any]] = [{"step": "read", "status": "ok",
                                        "detail": "Read %d tracks at %s BPM" % (len(before.track_names), before.tempo)}]
        if not body.get("write"):
            return _json(read_ok("Read test passed; nothing was changed.", {"steps": steps, "changed": False}))
        if not body.get("confirm"):
            return _json(error("confirm.required", "The write test creates a track and removes it again; confirm to run it",
                               category="approval"))
        planned = self.service.change([{"op": "track.create_midi", "args": {}},
                                       {"op": "track.set_properties",
                                        "args": {"track_index": len(before.track_names), "name": "ACA Connection Test"}}],
                                      None, title="connection test")
        if planned.get("state") == "awaiting_approval":
            planned = self.service.run(str(planned["operation_id"]), confirm=False)
        steps.append({"step": "write", "status": "ok" if planned.get("success") else "error", "detail": planned.get("message")})
        if not planned.get("success"):
            return _json(read_ok("Write test failed; see the steps.", {"steps": steps, "changed": False, "result": planned}))
        undo = self.service.undo_last(confirm=True)
        steps.append({"step": "undo", "status": "ok" if undo.get("success") else "error", "detail": undo.get("message")})
        same = adapter.session().fingerprint == before.fingerprint
        steps.append({"step": "verify", "status": "ok" if same else "error",
                      "detail": "The set is back as it was" if same else "The set differs from before the test"})
        return _json(read_ok("Write test %s." % ("passed" if same else "failed"), {"steps": steps, "changed": not same}))

    # ── profile and settings ─────────────────────────────────────────────
    async def get_profile(self, request: Request) -> Response:
        data, rev, problems = settings.load_profile()
        return _json(read_ok("Profile.", {"profile": data, "revision": rev, "exists": rev is not None}, warnings=problems))

    async def put_profile(self, request: Request) -> Response:
        body = await _body(request)
        try:
            data, rev = settings.save_profile(dict(body.get("profile") or {}), body.get("revision"),
                                              bool(body.get("overwrite")), bool(body.get("confirm_ceiling")))
        except settings.SettingsError as e:
            current, crev, _ = settings.load_profile()
            return _json(error(e.code, str(e), detail={"current": current, "revision": crev}))
        return _json(read_ok("Profile saved.", {"profile": data, "revision": rev}))

    async def get_settings(self, request: Request) -> Response:
        s, rev, problems = settings.load_settings()
        return _json(read_ok("Settings.", {"settings": s.model_dump(), "revision": rev, "storage": settings.storage(),
                                           "effective": {"live_host": _env("ACA_LIVE_HOST", "127.0.0.1"),
                                                         "live_port": _env("ACA_LIVE_PORT", "9877")}},
                             warnings=problems))

    async def put_settings(self, request: Request) -> Response:
        body = await _body(request)
        try:
            s, rev = settings.save_settings(dict(body.get("settings") or {}), body.get("revision"), bool(body.get("overwrite")))
        except settings.SettingsError as e:
            current, crev, _ = settings.load_settings()
            return _json(error(e.code, str(e), detail={"current": current.model_dump(), "revision": crev}))
        return _json(read_ok("Settings saved. Connection changes apply the next time the companion starts.",
                             {"settings": s.model_dump(), "revision": rev}))

    # ── templates ────────────────────────────────────────────────────────
    async def templates(self, request: Request) -> Response:
        from aca.templates.library import TemplateLibrary
        lib = TemplateLibrary()
        q = request.query_params
        rows = lib.list(q.get("category") or None, q.get("genre") or None, q.get("level") or None)
        text = (q.get("q") or "").strip().lower()
        if text:
            rows = [r for r in rows if text in " ".join(str(v) for v in (r["name"], r["description"], r["genre"],
                                                                          r["subgenre"], " ".join(r["mood"]))).lower()]
        return _json(read_ok("%d templates." % len(rows), {"templates": rows, "errors": lib.errors,
                                                           "presets": [p.model_dump() for p in lib.presets()]}))

    async def template_preview(self, request: Request) -> Response:
        from aca.devices.resolver import Environment, browser_inventory
        from aca.templates import builder
        from aca.templates import library as tl
        body = await _body(request)
        name = str(request.path_params["id"])
        target = "new" if body.get("target") == "new" else "add"
        try:
            lib = tl.TemplateLibrary()
            entry = lib.entry(name)
            concrete = builder.customize(entry.doc, tl.merge_options(body.get("options") or {}))
        except (tl.LibraryError, builder.BuildError, ValueError) as e:
            return _json(error("input.invalid", str(e)))
        prof, _ = profile_mod.load()
        env = Environment(user_choices={k: list(v) for k, v in prof.sound_map.items()})
        state = None
        live = self._live()
        if not isinstance(live, dict) and body.get("live", True):
            adapter, caps = live
            s = adapter.session()
            state = {"track_count": len(s.track_names), "return_count": len(s.return_names), "return_names": list(s.return_names),
                     "track_names": list(s.track_names), "tempo": s.tempo,
                     "scenes": [{"name": x.name, "has_clips": x.has_clips} for x in s.scenes]}
            env = Environment(live_version=caps.daw.version, user_choices=env.user_choices,
                              capabilities={op for op, e in caps.entries.items() if e.available},
                              inventory=browser_inventory(lambda q, c: adapter.browse(q, c)))
        pv = builder.preview(concrete, env, state, target)
        data = dict(pv.data, document=tl.export(entry.doc), source=entry.source)
        return _json(read_ok("Preview (nothing changed).", data))

    async def template_build(self, request: Request) -> Response:
        from aca.devices.resolver import Environment, browser_inventory
        from aca.templates import builder
        from aca.templates import library as tl
        body = await _body(request)
        target: builder.Target = "new" if body.get("target") == "new" else "add"
        try:
            concrete = builder.customize(tl.TemplateLibrary().get(str(request.path_params["id"])),
                                         tl.merge_options(body.get("options") or {}))
        except (tl.LibraryError, builder.BuildError, ValueError) as e:
            return _json(error("input.invalid", str(e)))
        live = self._live()
        if isinstance(live, dict):
            return _json(live)  # pyright: ignore[reportUnknownArgumentType]
        adapter, caps = live
        prof, _ = profile_mod.load()
        env = Environment(live_version=caps.daw.version, user_choices={k: list(v) for k, v in prof.sound_map.items()},
                          capabilities={op for op, e in caps.entries.items() if e.available},
                          inventory=browser_inventory(lambda q, c: adapter.browse(q, c)))
        s = adapter.session()
        state = {"track_count": len(s.track_names), "return_count": len(s.return_names), "return_names": list(s.return_names),
                 "track_names": list(s.track_names), "tempo": s.tempo,
                 "scenes": [{"name": x.name, "has_clips": x.has_clips} for x in s.scenes]}
        pv = builder.preview(concrete, env, state, target)
        if pv.blocking:
            return _json(error("dependency.missing", "Cannot build here: " + "; ".join(pv.blocking),
                               detail=pv.data["missing_dependencies"]))
        try:
            res = self.service.build("template %s" % concrete.doc.id,
                                     lambda st: builder.build_steps(concrete, env, st, target, body.get("apply_song_settings")),
                                     body.get("mode"), context={"template": concrete.doc.id}, preview_only=True)
        except builder.BuildError as e:
            return _json(error("input.invalid", str(e)))
        res["data"] = dict(res.get("data") or {}, manual_steps=pv.data["manual_steps"], left_out=pv.data["left_out"])
        return _json(res)

    async def template_import(self, request: Request) -> Response:
        from aca.templates import library as tl
        body = await _body(request)
        try:
            doc = tl.TemplateLibrary().import_template(json.dumps(body.get("document") or {}),
                                                       overwrite=bool(body.get("overwrite")), rename=body.get("rename") or None)
        except (tl.LibraryError, ValueError) as e:
            return _json(error("input.invalid", str(e)))
        return _json(read_ok("Imported %s." % doc.name, {"id": doc.id}))

    async def template_export(self, request: Request) -> Response:
        from aca.templates import library as tl
        try:
            doc = tl.TemplateLibrary().get(str(request.path_params["id"]))
        except tl.LibraryError as e:
            return _json(error("input.invalid", str(e)))
        return JSONResponse(tl.export(doc), headers={"Content-Disposition": 'attachment; filename="%s.json"' % doc.id})

    async def template_duplicate(self, request: Request) -> Response:
        from aca.templates import library as tl
        body = await _body(request)
        try:
            doc = tl.TemplateLibrary().duplicate(str(request.path_params["id"]), str(body.get("name") or ""))
        except (tl.LibraryError, ValueError) as e:
            return _json(error("input.invalid", str(e)))
        return _json(read_ok("Duplicated as %s." % doc.name, {"id": doc.id}))

    # ── create ───────────────────────────────────────────────────────────
    async def styles(self, request: Request) -> Response:
        lib = self._styles()
        fams = [{"id": fid, "name": p["name"], "tempo": p["tempo"], "subgenres": sorted(p["subgenres"]),
                 "user_defined": fid in lib.user_ids} for fid, p in sorted(lib.families.items())]
        from aca.intent import MOODS
        return _json(read_ok("%d styles." % len(fams), {"styles": fams, "moods": sorted(MOODS)}))

    def _idea(self, body: Dict[str, Any]) -> Any:
        from aca.planner import plan_from_text
        parts = [str(body.get("text") or "").strip()]
        if body.get("genre"):
            parts.append(str(body["genre"]).replace("_", " "))
        if body.get("subgenre"):
            parts.append(str(body["subgenre"]).replace("_", " "))
        moods: List[Any] = list(body.get("moods") or [])
        parts += [str(m) for m in moods]
        text = " ".join(p for p in parts if p) or "a song"
        overrides = {k: body[k] for k in ("tempo_bpm", "level", "output", "bars") if body.get(k) is not None}
        if body.get("key"):
            overrides["key"] = body["key"]
        return plan_from_text(text, self._styles(), seed=body.get("seed"), overrides=overrides or None)

    async def idea_plan(self, request: Request) -> Response:
        from aca.planner import summary
        body = await _body(request)
        try:
            plan, _, _ = self._idea(body)
        except (KeyError, ValueError) as e:
            return _json(error("input.invalid", str(e).strip('"')))
        return _json(read_ok("Plan for '%s' (nothing built)." % plan.title, summary(plan)))

    async def idea_build(self, request: Request) -> Response:
        from aca.planner import summary, to_build_spec
        from aca.templates import engine
        body = await _body(request)
        try:
            plan, _, _ = self._idea(body)
            spec = to_build_spec(plan)
            engine.validate_spec(spec)
        except (KeyError, ValueError, engine.TemplateError) as e:
            return _json(error("input.invalid", str(e).strip('"')))
        res = self.service.build("idea: %s" % plan.title, lambda st: engine.plan_build(spec, st)["steps"], body.get("mode"),
                                 context={"idea": plan.title}, preview_only=True)
        if res.get("data") is not None:
            res["data"]["plan"] = summary(plan)
        return _json(res)

    # ── plans ────────────────────────────────────────────────────────────
    async def plan_execute(self, request: Request) -> Response:
        body = await _body(request)
        return _json(self.service.run(str(request.path_params["id"]), bool(body.get("confirm"))))

    async def plan_status(self, request: Request) -> Response:
        return _json(self.service.status(str(request.path_params["id"])))

    async def undo(self, request: Request) -> Response:
        body = await _body(request)
        return _json(self.service.undo_last(bool(body.get("confirm"))))

    # ── app ──────────────────────────────────────────────────────────────
    async def index(self, request: Request) -> Response:
        return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-store"})

    def guard(self, handler: Handler) -> Handler:
        async def wrapped(request: Request) -> Response:
            host = (request.headers.get("host") or "").split(":")[0]
            if host not in ("127.0.0.1", "localhost"):       # a rebound DNS name never passes
                return JSONResponse({"success": False, "message": "forbidden host"}, status_code=403)
            if not secrets.compare_digest(request.headers.get("x-aca-token", ""), self.token):
                return JSONResponse({"success": False, "message": "missing or wrong token"}, status_code=401)
            try:
                return await handler(request)
            except Exception as e:  # noqa: BLE001 - every failure reaches the screen as a readable error
                return JSONResponse(error("internal", "Something went wrong: %s" % e, state="failed"), status_code=500)
        return wrapped

    def app(self) -> Starlette:
        g = self.guard
        routes = [
            Route("/", self.index),
            Route("/api/status", g(self.status)),
            Route("/api/history", g(self.history)),
            Route("/api/onboarding", g(self.onboarding_checks)),
            Route("/api/onboarding/install", g(self.onboarding_install), methods=["POST"]),
            Route("/api/onboarding/test", g(self.onboarding_test), methods=["POST"]),
            Route("/api/profile", g(self.get_profile)),
            Route("/api/profile", g(self.put_profile), methods=["PUT"]),
            Route("/api/settings", g(self.get_settings)),
            Route("/api/settings", g(self.put_settings), methods=["PUT"]),
            Route("/api/templates", g(self.templates)),
            Route("/api/templates/import", g(self.template_import), methods=["POST"]),
            Route("/api/templates/{id}/preview", g(self.template_preview), methods=["POST"]),
            Route("/api/templates/{id}/build", g(self.template_build), methods=["POST"]),
            Route("/api/templates/{id}/export", g(self.template_export)),
            Route("/api/templates/{id}/duplicate", g(self.template_duplicate), methods=["POST"]),
            Route("/api/styles", g(self.styles)),
            Route("/api/ideas/plan", g(self.idea_plan), methods=["POST"]),
            Route("/api/ideas/build", g(self.idea_build), methods=["POST"]),
            Route("/api/plans/{id}/execute", g(self.plan_execute), methods=["POST"]),
            Route("/api/plans/{id}", g(self.plan_status)),
            Route("/api/undo", g(self.undo), methods=["POST"]),
            Mount("/static", StaticFiles(directory=str(STATIC)), name="static"),
        ]
        return Starlette(routes=routes)


def _env(name: str, default: str) -> str:
    from aca.paths import env
    return env(name) or default


__all__ = ["Companion"]
