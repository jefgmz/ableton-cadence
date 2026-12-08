"""Gates that need no external tools: the Remote Script must stay Python 3.7 syntax."""

import ast
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "bridges" / "remote_script" / "AbletonCreativeAssistant" / "__init__.py"


def test_remote_script_parses_as_python_3_7():
    # Live 11.3 embeds Python 3.7 (LIVE_API_NOTES); 3.8+ syntax would stop the script loading.
    ast.parse(SCRIPT.read_text(encoding="utf-8"), feature_version=(3, 7))


def test_remote_script_has_no_third_party_imports():
    allowed = {"__future__", "_Framework", "hmac", "os", "socket", "sys", "json", "threading", "time",
               "traceback", "Queue", "queue", "Live"}
    tree = ast.parse(SCRIPT.read_text(encoding="utf-8"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    assert imported <= allowed, imported - allowed
