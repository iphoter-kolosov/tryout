"""Durable memory of every tryout on an Archil disk.

Each run appends rows to attempts.csv and stores its full report, so over time
you learn which strategy and model actually win on your codebase."""
from __future__ import annotations

import csv
import io
import json

import archil

LEDGER_DISK = "tryout-ledger"
HEADER = ["run_id", "task", "name", "strategy", "model", "passed", "diff_lines", "rounds", "seconds", "winner"]


def _disk() -> "archil.Disk":
    found = archil.list_disks(name=LEDGER_DISK)
    if found:
        return found[0]
    return archil.create_disk(name=LEDGER_DISK).disk


def _read(disk: "archil.Disk", key: str) -> str:
    try:
        return disk.get_object(key).decode()
    except archil.ArchilError as err:
        if "404" in str(err) or "NoSuchKey" in str(err) or "not found" in str(err).lower():
            return ""
        raise


def record(run_id: str, task: str, attempts: list, winner: str | None, report_md: str) -> str:
    disk = _disk()
    existing = _read(disk, "attempts.csv")
    buf = io.StringIO()
    writer = csv.writer(buf)
    if not existing:
        writer.writerow(HEADER)
    for a in attempts:
        writer.writerow([run_id, task, a.name, a.strategy, a.model, a.passed, a.diff_lines, a.rounds, a.seconds, a.name == winner])
    disk.put_object("attempts.csv", existing + buf.getvalue())
    disk.put_object(f"runs/{run_id}/report.md", report_md)
    disk.put_object(f"runs/{run_id}/attempts.json", json.dumps([a.__dict__ for a in attempts], indent=2))
    return disk.id


def leaderboard() -> list[dict]:
    """Win rate per strategy+model across all recorded runs."""
    text = _read(_disk(), "attempts.csv")
    stats: dict[tuple, dict] = {}
    for row in csv.DictReader(io.StringIO(text)):
        key = (row["strategy"], row["model"])
        s = stats.setdefault(key, {"strategy": key[0], "model": key[1], "runs": 0, "wins": 0, "passed": 0})
        s["runs"] += 1
        s["wins"] += row["winner"] == "True"
        s["passed"] += row["passed"] == "True"
    return sorted(stats.values(), key=lambda s: (-s["wins"], -s["passed"]))
