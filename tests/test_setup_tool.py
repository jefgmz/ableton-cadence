"""install_remote_script: the first-run setup a one-click (bundle) user runs from Claude, with no terminal."""

import aca.mcp.server as server
from aca.integrations.ableton_remote_script import install


def tool(name, **kw):
    return server.mcp._tool_manager._tools[name].fn(**kw)


def test_without_confirm_nothing_is_written_and_the_steps_are_shown(monkeypatch, tmp_path):
    monkeypatch.setenv("ACA_DATA_DIR", str(tmp_path / "data"))
    target = tmp_path / "Remote Scripts"
    monkeypatch.setattr(install, "discover_user_library_remote_script_dirs", lambda: [target])
    out = tool("install_remote_script")
    assert out["success"] and "confirm=true" in out["message"]
    assert out["data"]["targets"] == [{"folder": str(target), "installed_version": None}]
    assert not target.exists() and not (tmp_path / "data" / "bridge_token").exists()
    assert any("Control Surface" in s for s in out["data"]["next_steps"])


def test_confirm_installs_the_script_and_the_token_and_is_idempotent(monkeypatch, tmp_path):
    monkeypatch.setenv("ACA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.delenv("ACA_SKIP_SCRIPT_INSTALL", raising=False)
    target = tmp_path / "Remote Scripts"
    monkeypatch.setattr(install, "discover_user_library_remote_script_dirs", lambda: [target])
    out = tool("install_remote_script", confirm=True)
    assert out["success"] and "installed" in out["message"]
    script = target / "AbletonCreativeAssistant" / "__init__.py"
    assert script.read_bytes() == install.bundled_remote_script_init().read_bytes()
    assert (target / "AbletonCreativeAssistant" / "bridge_token").read_text().strip()
    again = tool("install_remote_script")
    assert again["data"]["targets"][0]["installed_version"] == install.EXPECTED_REMOTE_SCRIPT_VERSION
    assert "already installed" in again["message"]


def test_no_user_library_is_a_clear_error(monkeypatch):
    monkeypatch.setattr(install, "discover_user_library_remote_script_dirs", lambda: [])
    out = tool("install_remote_script", confirm=True)
    assert not out["success"] and out["errors"][0]["code"] == "setup.no_user_library"


def test_setup_is_offered_in_every_profile():
    from aca.mcp import catalog
    assert "install_remote_script" in catalog.ESSENTIALS and "install_remote_script" in catalog.STANDARD
    assert not catalog.tool_annotations("install_remote_script").readOnlyHint
