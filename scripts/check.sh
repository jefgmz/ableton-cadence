#!/usr/bin/env bash
# Every gate in one command: tests, types (pyrightconfig.json), layer rules (pyproject).
set -euo pipefail
cd "$(dirname "$0")/.."
uv run --with pytest --with numpy pytest -q
uvx pyright
uv run --with import-linter lint-imports
