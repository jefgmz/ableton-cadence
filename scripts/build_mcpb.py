"""Build the one-click Claude Desktop bundle: dist/cadence-<version>.mcpb.

    uv run python scripts/build_mcpb.py

An MCP Bundle (MCPB) is a zip with a manifest.json at its root. This one uses the "uv" server type: the bundle
carries the project (pyproject.toml, uv.lock, src/) and Claude Desktop provides Python and installs the
dependencies with uv, so nothing compiled is bundled and one file works on macOS and Windows.
Format: https://github.com/modelcontextprotocol/mcpb (MANIFEST.md, server type "uv", manifest_version 0.4).
"""

from __future__ import annotations

import json
import sys
import tomllib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

REPO = "https://github.com/jefgmz/ableton-cadence"
INCLUDE_FILES = ["pyproject.toml", "uv.lock", "README.md", "LICENSE"]
SKIP_PARTS = {"__pycache__", ".pytest_cache", ".DS_Store"}

LONG_DESCRIPTION = """Describe what you want in plain words, in English or Spanish. Cadence plans it (style, tempo, key,
harmony, form, parts and sounds), shows you the plan, and builds it in Ableton Live after you approve. Every step is
read back from Live, and every change can be undone.

**After installing:** ask Claude *"Set up Cadence in Live"*. Cadence installs its Remote Script into Live's User
Library (it shows what it will do first). Then restart Live and choose **AbletonCreativeAssistant** under
Settings → Link, Tempo & MIDI → Control Surface.

Verified on Ableton Live 11.3.22 Suite, macOS. Guides in English and Spanish: """ + REPO


def tools() -> list[dict[str, str]]:
    import aca.mcp.server as server
    out: list[dict[str, str]] = []
    for name, tool in sorted(server.mcp._tool_manager._tools.items()):  # pyright: ignore[reportPrivateUsage]
        first = " ".join((tool.description or "").split())
        sentence = first.split(". ")[0].rstrip(".") + "."
        out.append({"name": name, "description": sentence[:200]})
    return out


def manifest(version: str) -> dict[str, object]:
    return {
        "manifest_version": "0.4",
        "name": "cadence",
        "display_name": "Cadence for Ableton Live",
        "version": version,
        "description": "Describe a track in words; get a verified, undoable Ableton Live session with voice-led parts.",
        "long_description": LONG_DESCRIPTION,
        "author": {"name": "Jeferson Gomez", "url": "https://github.com/jefgmz"},
        "repository": {"type": "git", "url": REPO},
        "homepage": REPO,
        "documentation": REPO + "/tree/main/docs/guide",
        "support": REPO + "/issues",
        "icon": "icon.png",
        "server": {
            "type": "uv",
            "entry_point": "src/aca/mcp/server.py",
            "mcp_config": {
                "command": "uv",
                "args": ["run", "--directory", "${__dirname}", "--frozen", "cadence",
                         "--profile", "${user_config.tool_profile}"],
            },
        },
        "user_config": {
            "tool_profile": {
                "type": "string",
                "title": "Tool set",
                "description": "How many tools Claude sees: essentials (19), standard (34, recommended) or full (50).",
                "default": "standard",
                "required": False,
            },
        },
        "tools": tools(),
        "tools_generated": False,
        "keywords": ["ableton", "ableton-live", "music-production", "midi", "daw", "music-theory"],
        "license": "MIT",
        "compatibility": {"platforms": ["darwin", "win32"], "runtimes": {"python": ">=3.10"}},
    }


def build() -> Path:
    version = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    out = ROOT / "dist" / ("cadence-%s.mcpb" % version)
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        z.writestr("manifest.json", json.dumps(manifest(version), indent=2, ensure_ascii=False) + "\n")
        z.write(ROOT / "assets" / "cadence-icon.png", "icon.png")
        for name in INCLUDE_FILES:
            z.write(ROOT / name, name)
        for path in sorted((ROOT / "src" / "aca").rglob("*")):
            if path.is_file() and not SKIP_PARTS & set(path.parts) and path.suffix != ".pyc":
                z.write(path, str(path.relative_to(ROOT)))
    return out


if __name__ == "__main__":
    bundle = build()
    with zipfile.ZipFile(bundle) as z:
        names = z.namelist()
    print("%s  %d files  %.0f KB" % (bundle.relative_to(ROOT), len(names), bundle.stat().st_size / 1024))
