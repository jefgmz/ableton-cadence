"""Companion app: API behaviour against the fake adapter, security, onboarding, no-overwrite rules,
and the frontend's pure logic (run with node when available)."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from aca.companion import onboarding, settings
from aca.companion.app import Companion
from aca.integrations.fake import FakeAdapter
from aca.mcp.service import Service

TOKEN = "test-token"
STATIC = Path(__file__).resolve().parents[1] / "src" / "aca" / "companion" / "static"


@pytest.fixture
def env(monkeypatch, tmp_path):
    monkeypatch.setenv("ACA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ACA_TEMPLATES_DIR", str(tmp_path / "templates"))
    fake = FakeAdapter()
    service = Service(adapter_factory=lambda: fake)
    client = TestClient(Companion(service=service, token=TOKEN).app(), base_url="http://127.0.0.1")
    client.headers.update({"X-ACA-Token": TOKEN})
    return client, fake, tmp_path


@pytest.fixture
def offline(monkeypatch, tmp_path):
    monkeypatch.setenv("ACA_DATA_DIR", str(tmp_path))
    fake = FakeAdapter()

    class Down(FakeAdapter):
        def probe(self):
            p = super().probe()
            return p.model_copy(update={"connected": False, "error": "connection refused"})
    down = Down()
    client = TestClient(Companion(service=Service(adapter_factory=lambda: down), token=TOKEN).app(), base_url="http://127.0.0.1")
    client.headers.update({"X-ACA-Token": TOKEN})
    return client, fake


# ── security ─────────────────────────────────────────────────────────────

def test_api_needs_the_token_and_a_local_host(env):
    client, _, _ = env
    bare = TestClient(client.app, base_url="http://127.0.0.1")
    assert bare.get("/api/status").status_code == 401
    assert bare.get("/api/status", headers={"X-ACA-Token": "wrong"}).status_code == 401
    evil = TestClient(client.app, base_url="http://evil.example")
    assert evil.get("/api/status", headers={"X-ACA-Token": TOKEN}).status_code == 403
    assert bare.get("/").status_code == 200                                     # the page itself is static
    assert "Creative Assistant" in bare.get("/").text


def test_static_assets_are_served(env):
    client, _, _ = env
    for path in ("/static/css/tokens.css", "/static/css/app.css", "/static/js/app.js", "/static/js/logic.js",
                 "/static/js/views/templates.js"):
        assert client.get(path).status_code == 200, path


# ── home ─────────────────────────────────────────────────────────────────

def test_status_reports_connection_project_capabilities(env):
    client, _, _ = env
    d = client.get("/api/status").json()["data"]
    assert d["connected"] and d["daw"]["version"] == "11.3.22"
    assert d["project"]["tracks"] == 4 and d["project"]["tempo"] == 120.0
    assert d["capabilities"] and d["mode"] in ("guided", "copilot", "autopilot")


def test_status_when_live_is_down_explains_what_to_do(offline):
    client, _ = offline
    r = client.get("/api/status").json()
    assert r["success"] and r["data"]["connected"] is False
    assert "connection refused" in r["data"]["reason"] and r["data"]["alternatives"]


def test_history_groups_journal_events(env):
    client, fake, _ = env
    plan = client.post("/api/templates/house/build", json={"options": {"level": "beginner"}}).json()
    assert plan["state"] == "awaiting_approval", plan
    done = client.post("/api/plans/%s/execute" % plan["operation_id"], json={}).json()
    assert done["success"], done
    ops = client.get("/api/history").json()["data"]["operations"]
    assert ops[0]["plan_id"] == plan["operation_id"] and ops[0]["status"] == "completed" and ops[0]["operations"] > 0
    undo = client.post("/api/undo", json={"confirm": True}).json()
    assert undo["success"]
    assert client.get("/api/history").json()["data"]["operations"][0]["undone"] is True


# ── create ───────────────────────────────────────────────────────────────

def test_idea_plan_and_build(env):
    client, fake, _ = env
    styles = client.get("/api/styles").json()["data"]
    assert len(styles["styles"]) >= 18 and "dark" in styles["moods"]
    plan = client.post("/api/ideas/plan", json={"genre": "house", "moods": ["dark"], "tempo_bpm": 122, "level": "beginner"}).json()
    assert plan["success"] and plan["data"]["tempo_bpm"] == 122 and plan["data"]["style"].startswith("house")
    before = len(fake.tracks)
    build = client.post("/api/ideas/build", json={"genre": "house", "tempo_bpm": 122}).json()
    assert build["state"] == "awaiting_approval" and len(fake.tracks) == before         # nothing built yet
    assert client.post("/api/plans/%s/execute" % build["operation_id"], json={}).json()["success"]
    assert len(fake.tracks) > before


def test_idea_errors_are_readable(env):
    client, _, _ = env
    r = client.post("/api/ideas/plan", json={"genre": "polka-step", "tempo_bpm": 5000})
    assert r.status_code == 400 and r.json()["errors"][0]["message"]


# ── templates ────────────────────────────────────────────────────────────

def test_template_list_search_filters(env):
    client, _, _ = env
    rows = client.get("/api/templates").json()["data"]["templates"]
    assert len(rows) >= 16
    wf = client.get("/api/templates?category=workflow").json()["data"]["templates"]
    assert wf and all(r["category"] == "workflow" for r in wf)
    found = client.get("/api/templates?q=reggae").json()["data"]["templates"]
    assert any(r["id"] == "reggae_fusion" for r in found)


def test_template_preview_shows_dependencies_and_structure(env):
    client, _, _ = env
    d = client.post("/api/templates/pop/preview", json={"options": {"level": "advanced"}}).json()["data"]
    assert d["device_check"] == "live" and d["structure"] and d["sections"] and d["required_capabilities"]
    assert "blocking" in d["missing_dependencies"] and d["document"]["format"] == "aca.template"
    beginner = client.post("/api/templates/pop/preview", json={"options": {"level": "beginner"}}).json()["data"]
    assert beginner["track_count"] < d["track_count"]
    bad = client.post("/api/templates/pop/preview", json={"options": {"level": "wizard"}})
    assert bad.status_code == 400


def test_template_new_target_refuses_a_set_with_work(env):
    client, fake, _ = env
    fake.tracks[0].name = "My Song"
    r = client.post("/api/templates/pop/build", json={"target": "new"}).json()
    assert not r["success"] and r["errors"][0]["code"] == "dependency.missing"


def test_template_import_export_duplicate(env):
    client, _, tmp = env
    exported = client.get("/api/templates/songwriting/export")
    assert exported.status_code == 200 and "attachment" in exported.headers["content-disposition"]
    doc = exported.json()
    r = client.post("/api/templates/import", json={"document": doc, "rename": "Shared Songs"}).json()
    assert r["success"] and r["data"]["id"] == "shared_songs"
    again = client.post("/api/templates/import", json={"document": doc, "rename": "Shared Songs"})
    assert again.status_code == 400                                              # no silent overwrite
    bad = client.post("/api/templates/import", json={"document": {"format": "aca.template", "id": "x"}})
    assert bad.status_code == 400 and bad.json()["errors"][0]["message"]
    dup = client.post("/api/templates/house/duplicate", json={"name": "My House"}).json()
    assert dup["success"] and (tmp / "templates" / "my_house.json").exists()


# ── studio and settings: never overwrite blindly ─────────────────────────

def test_profile_revision_protects_other_changes(env):
    client, _, tmp = env
    first = client.get("/api/profile").json()["data"]
    assert first["exists"] is False
    saved = client.put("/api/profile", json={"profile": {"level": "intermediate", "plugins": ["Any Synth"]},
                                             "revision": None}).json()
    assert saved["success"]
    rev = saved["data"]["revision"]
    (tmp / "profile.json").write_text(json.dumps({"level": "advanced", "favourite_genres": ["techno"]}))   # edited elsewhere
    stale = client.put("/api/profile", json={"profile": {"level": "beginner"}, "revision": rev})
    assert stale.status_code == 409 and stale.json()["errors"][0]["code"] == "conflict.changed"
    assert json.loads((tmp / "profile.json").read_text())["level"] == "advanced"           # untouched
    blind = client.put("/api/profile", json={"profile": {"level": "beginner"}})
    assert blind.status_code == 409 and blind.json()["errors"][0]["code"] == "conflict.exists"


def test_profile_keeps_unknown_fields_and_any_gear(env):
    client, _, tmp = env
    (tmp / "profile.json").write_text(json.dumps({"level": "beginner", "future_field": 42}))
    rev = client.get("/api/profile").json()["data"]["revision"]
    r = client.put("/api/profile", json={"profile": {"level": "beginner", "equipment": ["midi: any controller", "audio: built-in"]},
                                         "revision": rev}).json()
    assert r["success"]
    on_disk = json.loads((tmp / "profile.json").read_text())
    assert on_disk["future_field"] == 42 and on_disk["equipment"] == ["midi: any controller", "audio: built-in"]


def test_raising_the_mode_ceiling_needs_confirmation(env):
    client, _, _ = env
    r = client.put("/api/profile", json={"profile": {"max_mode": "autopilot"}, "revision": None})
    assert r.status_code == 400 and r.json()["errors"][0]["code"] == "confirm.required"
    ok = client.put("/api/profile", json={"profile": {"max_mode": "autopilot"}, "revision": None, "confirm_ceiling": True})
    assert ok.json()["success"]


def test_settings_validate_and_never_store_keys(env):
    client, _, tmp = env
    s = client.get("/api/settings").json()["data"]
    assert s["revision"] is None and s["storage"]["data"] == str(tmp)
    body = dict(s["settings"], ai={"provider": "anthropic", "model": "any", "api_key_env": "ANTHROPIC_API_KEY"})
    assert client.put("/api/settings", json={"settings": body, "revision": None}).json()["success"]
    bad = dict(body, ai={"provider": "anthropic", "model": "", "api_key_env": "sk-live-1234"})
    rev = client.get("/api/settings").json()["data"]["revision"]
    assert client.put("/api/settings", json={"settings": bad, "revision": rev}).status_code == 400
    locked = dict(body, confirmations={"preview_before_build": False, "confirm_destructive": False})
    assert client.put("/api/settings", json={"settings": locked, "revision": rev}).status_code == 400
    assert "sk-" not in (tmp / "companion.json").read_text()


# ── onboarding ───────────────────────────────────────────────────────────

def test_onboarding_checks_report_every_step(env):
    client, _, _ = env
    checks = {c["id"]: c for c in client.get("/api/onboarding").json()["data"]["checks"]}
    assert list(checks) == ["os", "runtime", "ableton", "integrations", "install", "connection", "capabilities", "profile", "test"]
    assert checks["connection"]["status"] == "ok" and checks["runtime"]["status"] == "ok"
    assert checks["profile"]["status"] == "todo"


def test_onboarding_install_needs_confirmation(env, monkeypatch, tmp_path):
    client, _, _ = env
    called = []
    monkeypatch.setattr("aca.integrations.ableton_remote_script.install.install_remote_script", lambda **k: called.append(k) or [])
    r = client.post("/api/onboarding/install", json={}).json()
    assert r["data"]["status"] == "todo" and called == []
    client.post("/api/onboarding/install", json={"confirm": True})
    assert called


def test_install_preview_reports_backup_and_never_writes(monkeypatch, tmp_path):
    from aca.integrations.ableton_remote_script import install
    root = tmp_path / "Remote Scripts"
    (root / install.REMOTE_SCRIPT_FOLDER_NAME).mkdir(parents=True)
    existing = root / install.REMOTE_SCRIPT_FOLDER_NAME / "__init__.py"
    existing.write_text("# my own edit\n")
    monkeypatch.setattr(install, "discover_user_library_remote_script_dirs", lambda: [root])
    c = onboarding.install_preview()
    assert c["plan"][0]["will"] == "update" and c["plan"][0]["backup"].endswith(".py.bak")
    assert existing.read_text() == "# my own edit\n" and c["action"]["needs_confirm"]


def test_safe_test_reads_then_writes_only_with_confirm_and_restores(env):
    client, fake, _ = env
    names = [t.name for t in fake.tracks]
    read = client.post("/api/onboarding/test", json={}).json()
    assert read["success"] and read["data"]["changed"] is False and fake.calls == []
    refused = client.post("/api/onboarding/test", json={"write": True})
    assert refused.status_code == 400 and fake.calls == []
    done = client.post("/api/onboarding/test", json={"write": True, "confirm": True}).json()
    assert done["success"] and [s["status"] for s in done["data"]["steps"]] == ["ok", "ok", "ok", "ok"], done
    assert [t.name for t in fake.tracks] == names


def test_os_check_is_honest_about_unsupported_platforms(monkeypatch):
    monkeypatch.setattr(onboarding.sys, "platform", "linux")
    c = onboarding.check_os()
    assert c["status"] == "warning" and "macOS and Windows" in c["detail"]


def test_bad_settings_file_is_reported_not_replaced(monkeypatch, tmp_path):
    monkeypatch.setenv("ACA_DATA_DIR", str(tmp_path))
    (tmp_path / "companion.json").write_text("{broken")
    s, rev, problems = settings.load_settings()
    assert problems and rev and (tmp_path / "companion.json").read_text() == "{broken"


def test_internal_errors_become_readable_results(env, monkeypatch):
    client, _, _ = env
    def broken():
        raise RuntimeError("disk full")
    monkeypatch.setattr("aca.operations.journal.read", lambda plan_id=None: broken())
    r = client.get("/api/history")
    assert r.status_code == 500 and "disk full" in r.json()["message"]


# ── frontend logic and markup ────────────────────────────────────────────

def test_frontend_markup_is_accessible():
    html = (STATIC / "index.html").read_text()
    assert 'lang="en"' in html and 'class="skip"' in html and 'aria-label="Sections"' in html
    assert 'aria-live="polite"' in html and 'name="viewport"' in html
    css = (STATIC / "css" / "app.css").read_text()
    assert ":focus-visible" in css and "prefers-reduced-motion" in css and "max-width: 640px" in css
    tokens = (STATIC / "css" / "tokens.css").read_text()
    assert 'data-theme="light"' in tokens


def _luminance(hex_color):
    c = [int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def _contrast(a, b):
    la, lb = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def test_design_tokens_meet_contrast():
    import re
    tokens = (STATIC / "css" / "tokens.css").read_text()
    dark, light = tokens.split(':root[data-theme="light"]')
    for block in (dark, light):
        val = {k: v for k, v in re.findall(r"--([a-z-0-9]+):\s*(#[0-9a-fA-F]{6})", block)}
        assert _contrast(val["text"], val["desk"]) >= 7
        assert _contrast(val["muted"], val["desk"]) >= 4.5
        assert _contrast(val["muted"], val["panel"]) >= 4.5
        assert _contrast(val["signal-ink"], val["signal"]) >= 4.5


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_frontend_logic_with_node():
    tests = Path(__file__).resolve().parent / "companion_js"
    out = subprocess.run(["node", "--test", str(tests / "logic.test.mjs")], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stdout + out.stderr
