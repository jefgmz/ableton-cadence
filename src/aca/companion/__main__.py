"""Start the companion: `cadence-companion` (or `python -m aca.companion`).

Opens the interface in your browser, or in a native window with --window when pywebview is installed.
"""

from __future__ import annotations

import argparse
import os
import socket
import sys
import threading
import webbrowser


def _free_port(preferred: int) -> int:
    for port in (preferred, 0):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
            except OSError:
                continue
            return int(s.getsockname()[1])
    raise RuntimeError("no free port")


def _apply_connection_settings() -> None:
    """Saved connection settings apply to this process unless ACA_LIVE_* is already set."""
    from aca.companion.settings import load_settings
    s, _, _ = load_settings()
    os.environ.setdefault("ACA_LIVE_HOST", s.connection.host)
    os.environ.setdefault("ACA_LIVE_PORT", str(s.connection.port))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="cadence-companion", description="Cadence companion app")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true", help="don't open a browser")
    parser.add_argument("--window", action="store_true", help="open in a native window (needs pywebview)")
    parser.add_argument("--token", help="use this access key instead of a random one (for previews and tests)")
    parser.add_argument("--data-dir", help="use this folder for profile, settings and templates (ACA_DATA_DIR)")
    args = parser.parse_args(argv)
    if args.data_dir:
        os.environ["ACA_DATA_DIR"] = args.data_dir
    _apply_connection_settings()
    import uvicorn

    from aca.companion.app import Companion
    port = _free_port(args.port)
    token = args.token or os.environ.get("ACA_COMPANION_TOKEN") or None
    companion = Companion(token=token, port=port)
    url = "http://127.0.0.1:%d/#token=%s" % (port, companion.token)
    config = uvicorn.Config(companion.app(), host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    print("Cadence companion: %s" % url, flush=True)
    if args.window:
        try:
            import webview  # pyright: ignore[reportMissingImports]
        except ImportError:
            print("pywebview is not installed; opening the browser instead", file=sys.stderr)
        else:
            threading.Thread(target=server.run, daemon=True).start()
            webview.create_window("Creative Assistant", url, width=1200, height=800, min_size=(360, 560))  # pyright: ignore
            webview.start()  # pyright: ignore
            return 0
    if not args.no_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    server.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
