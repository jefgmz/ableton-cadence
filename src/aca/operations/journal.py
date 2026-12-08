"""Append-only local journal of executed operations (OPERATION_MODEL §4, 30-day retention)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from aca.paths import user_data_dir

RETENTION_DAYS = 30


def journal_dir() -> Path:
    return user_data_dir() / "journal"


def _summarize(args: dict[str, Any]) -> dict[str, Any]:
    """Keep the journal small and free of note data."""
    out: dict[str, Any] = {}
    for key, value in args.items():
        if key == "notes" and isinstance(value, list):
            out["note_count"] = len(value)  # pyright: ignore[reportUnknownArgumentType]
        elif isinstance(value, (str, int, float, bool)) or value is None:
            out[key] = value
        else:
            out[key] = "<%s>" % type(value).__name__
    return out


def record(plan_id: str, event: str, **fields: Any) -> None:
    try:
        directory = journal_dir()
        directory.mkdir(parents=True, exist_ok=True)
        now = datetime.now(timezone.utc)
        if "args" in fields and isinstance(fields["args"], dict):
            fields["args"] = _summarize(fields["args"])  # pyright: ignore[reportUnknownArgumentType]
        line = {"ts": now.isoformat(), "plan_id": plan_id, "event": event, **fields}
        with open(directory / ("%s.jsonl" % now.strftime("%Y-%m-%d")), "a", encoding="utf-8") as f:
            f.write(json.dumps(line, default=str) + "\n")
        _prune(directory, now)
    except OSError:
        pass  # the journal must never break a build


def _prune(directory: Path, now: datetime) -> None:
    cutoff = (now - timedelta(days=RETENTION_DAYS)).timestamp()
    for path in directory.glob("*.jsonl"):
        try:
            if path.stat().st_mtime < cutoff:
                path.unlink()
        except OSError:
            continue


def read(plan_id: str | None = None) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for path in sorted(journal_dir().glob("*.jsonl")):
        for raw in path.read_text(encoding="utf-8").splitlines():
            try:
                entry = json.loads(raw)
            except ValueError:
                continue
            if plan_id is None or entry.get("plan_id") == plan_id:
                entries.append(entry)
    return entries

