"""Rename migration (A15): user directories, env fallbacks, Remote Script folder."""

import sys

import pytest

from aca import paths
from aca.integrations.ableton_remote_script import install


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(paths.Path, "home", classmethod(lambda cls: tmp_path))
    monkeypatch.setattr(paths, "LEGACY_DIR", tmp_path / ".ableton-mcp")
    for var in ("ACA_DATA_DIR", "ACA_TEMPLATES_DIR", "ABLETON_MCP_TEMPLATES_DIR"):
        monkeypatch.delenv(var, raising=False)
    return tmp_path


def test_env_prefers_new_name_then_legacy(monkeypatch):
    monkeypatch.delenv("ACA_LIVE_PORT", raising=False)
    monkeypatch.setenv("ABLETON_PORT", "9999")
    assert paths.env("ACA_LIVE_PORT", legacy="ABLETON_PORT", default="9877") == "9999"
    monkeypatch.setenv("ACA_LIVE_PORT", "9000")
    assert paths.env("ACA_LIVE_PORT", legacy="ABLETON_PORT", default="9877") == "9000"
    monkeypatch.setenv("ACA_LIVE_PORT", "")
    monkeypatch.delenv("ABLETON_PORT")
    assert paths.env("ACA_LIVE_PORT", legacy="ABLETON_PORT", default="9877") == "9877"


def test_user_data_dir_per_platform(home, monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    assert paths.user_data_dir() == home / "Library" / "Application Support" / "AbletonCreativeAssistant"
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("APPDATA", str(home / "Roaming"))
    assert paths.user_data_dir() == home / "Roaming" / "AbletonCreativeAssistant"


def test_legacy_templates_are_copied_once_without_overwriting(home, monkeypatch):
    monkeypatch.setenv("ACA_DATA_DIR", str(home / "data"))
    legacy = home / ".ableton-mcp" / "templates"
    legacy.mkdir(parents=True)
    (legacy / "mine.json").write_text('{"name": "mine", "v": 1}')
    (legacy / "both.json").write_text('{"name": "both", "v": "legacy"}')
    target = home / "data" / "templates"
    target.mkdir(parents=True)
    (target / "both.json").write_text('{"name": "both", "v": "new"}')

    assert paths.user_templates_dir() == target
    assert (target / "mine.json").read_text() == '{"name": "mine", "v": 1}'
    assert (target / "both.json").read_text() == '{"name": "both", "v": "new"}'
    assert (legacy / "mine.json").exists()  # legacy files are left in place


def test_legacy_template_env_var_still_works(home, monkeypatch):
    monkeypatch.setenv("ABLETON_MCP_TEMPLATES_DIR", str(home / "custom"))
    assert paths.user_templates_dir() == home / "custom"


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def test_install_moves_our_old_folder_out_and_installs_new(home, monkeypatch):
    monkeypatch.setenv("ACA_DATA_DIR", str(home / "data"))
    remote_scripts = home / "Remote Scripts"
    _write(remote_scripts / "AbletonMCP" / "__init__.py", "class AbletonMCP(ControlSurface):\n    pass\n")

    results = install.install_remote_script(target_root=remote_scripts, force=True)

    statuses = {r["status"] for r in results}
    assert {"migrated", "installed"} <= statuses
    assert not (remote_scripts / "AbletonMCP").exists()
    backups = list((home / "data" / "backups").glob("AbletonMCP-*"))
    assert len(backups) == 1 and (backups[0] / "__init__.py").exists()
    new = remote_scripts / "AbletonCreativeAssistant" / "__init__.py"
    assert new.read_bytes() == install.bundled_remote_script_init().read_bytes()


def test_install_leaves_someone_elses_folder_alone(home, monkeypatch):
    monkeypatch.setenv("ACA_DATA_DIR", str(home / "data"))
    remote_scripts = home / "Remote Scripts"
    _write(remote_scripts / "AbletonMCP" / "__init__.py", "# a different project's script\n")

    results = install.install_remote_script(target_root=remote_scripts, force=True)

    assert "migrated" not in {r["status"] for r in results}
    assert (remote_scripts / "AbletonMCP" / "__init__.py").read_text() == "# a different project's script\n"


# ── bridge token (D17) ────────────────────────────────────────────────────

import json
import stat

from aca.integrations.ableton_remote_script import token as bridge_token


def test_install_writes_the_same_private_token_for_server_and_script(home, monkeypatch):
    monkeypatch.setenv("ACA_DATA_DIR", str(home / "data"))
    monkeypatch.delenv("ACA_BRIDGE_TOKEN", raising=False)
    remote_scripts = home / "Remote Scripts"
    install.install_remote_script(target_root=remote_scripts, force=True)

    server_file = home / "data" / "bridge_token"
    script_file = remote_scripts / "AbletonCreativeAssistant" / "bridge_token"
    token = server_file.read_text().strip()
    assert len(token) == 64 and script_file.read_text().strip() == token
    if sys.platform != "win32":                      # Windows has no POSIX modes; %APPDATA% is per-user by ACL
        for f in (server_file, script_file):
            assert stat.S_IMODE(f.stat().st_mode) == 0o600
    assert bridge_token.read_bridge_token() == token

    install.install_remote_script(target_root=remote_scripts, force=True)
    assert server_file.read_text().strip() == token          # reinstall keeps it
    install.install_remote_script(target_root=remote_scripts, force=True, rotate_token=True)
    rotated = server_file.read_text().strip()
    assert rotated != token and script_file.read_text().strip() == rotated


def test_server_sends_the_token_with_every_command(monkeypatch):
    import aca.integrations.ableton_remote_script.connection as server
    monkeypatch.setenv("ACA_BRIDGE_TOKEN", "tok-xyz")
    sent = []

    class FakeSock:
        def sendall(self, data):
            sent.append(json.loads(data.decode()))
        def settimeout(self, t):
            pass
        def recv(self, n):
            return json.dumps({"status": "success", "result": {"ok": True}}).encode()

    conn = server.AbletonConnection(host="127.0.0.1", port=1)
    conn.sock = FakeSock()
    assert conn.send_command("get_session_info") == {"ok": True}
    assert sent[0]["token"] == "tok-xyz" and sent[0]["type"] == "get_session_info"


def test_auth_failure_message_reaches_the_caller(monkeypatch):
    import aca.integrations.ableton_remote_script.connection as server
    monkeypatch.setenv("ACA_BRIDGE_TOKEN", "wrong")

    class FakeSock:
        def sendall(self, data):
            pass
        def settimeout(self, t):
            pass
        def recv(self, n):
            return json.dumps({"status": "error", "code": "bridge.auth_failed",
                               "message": "Bridge token missing or wrong."}).encode()

    conn = server.AbletonConnection(host="127.0.0.1", port=1)
    conn.sock = FakeSock()
    with pytest.raises(Exception, match="token"):
        conn.send_command("get_session_info")


def test_version_advice_says_which_side_to_restart():
    from aca.integrations.ableton_remote_script.install import EXPECTED_REMOTE_SCRIPT_VERSION, version_advice
    assert version_advice(EXPECTED_REMOTE_SCRIPT_VERSION) is None and version_advice(None) is None
    assert "restart Live" in version_advice("1.0.0")
    assert "restart your MCP client" in version_advice("99.0.0")
