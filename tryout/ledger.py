"""Durable memory of every tryout on an Archil disk.

Each run appends rows to attempts.csv and stores its full report, so over time
you learn which strategy and model actually win on your codebase."""
from __future__ import annotations

import csv
import io
import json
from collections import defaultdict
from dataclasses import dataclass

import archil

LEDGER_DISK = "tryout-ledger"
HEADER = ["run_id", "task", "name", "strategy", "model", "passed", "diff_lines", "rounds", "seconds", "winner",
          "tokens_in", "tokens_out", "cost_usd"]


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


def _attempt_rows(disk: "archil.Disk") -> csv.DictReader:
    rows = csv.DictReader(io.StringIO(_read(disk, "attempts.csv"), newline=""))
    if rows.fieldnames == HEADER[:-3]:
        # A legacy header may precede both short historical rows and newly extended rows.
        rows.fieldnames = HEADER
    return rows


def record(run_id: str, task: str, attempts: list, winner: str | None, report_md: str) -> str:
    disk = _disk()
    buf = io.StringIO(newline="")
    writer = csv.DictWriter(buf, fieldnames=HEADER)
    writer.writeheader()
    writer.writerows(_attempt_rows(disk))
    for a in attempts:
        writer.writerow({"run_id": run_id, "task": task, "name": a.name, "strategy": a.strategy,
                         "model": a.model, "passed": a.passed, "diff_lines": a.diff_lines,
                         "rounds": a.rounds, "seconds": a.seconds, "winner": a.name == winner,
                         "tokens_in": a.tokens_in, "tokens_out": a.tokens_out, "cost_usd": a.cost_usd})
    disk.put_object("attempts.csv", buf.getvalue())
    disk.put_object(f"runs/{run_id}/report.md", report_md)
    disk.put_object(f"runs/{run_id}/attempts.json", json.dumps([a.__dict__ for a in attempts], indent=2))
    return disk.id


@dataclass
class _ModelCosts:
    total: float | None = 0.0
    attempts: int = 0
    wins: int = 0


def leaderboard() -> list[dict]:
    """Win counts per strategy and model, with costs pooled across each model's strategies."""
    stats: dict[tuple, dict] = {}
    models: dict[str, _ModelCosts] = defaultdict(_ModelCosts)
    for row in _attempt_rows(_disk()):
        key = (row["strategy"], row["model"])
        s = stats.setdefault(key, {"strategy": key[0], "model": key[1], "runs": 0, "wins": 0, "passed": 0})
        s["runs"] += 1
        won = row["winner"] == "True"
        s["wins"] += won
        s["passed"] += row["passed"] == "True"
        costs = models[row["model"]]
        costs.attempts += 1
        costs.wins += won
        if costs.total is not None:
            costs.total = costs.total + float(row["cost_usd"]) if row["cost_usd"] else None
    for s in stats.values():
        costs = models[s["model"]]
        s["avg_cost"] = costs.total / costs.attempts if costs.total is not None else None
        s["cost_per_win"] = costs.total / costs.wins if costs.total is not None and costs.wins else None
    return sorted(stats.values(), key=lambda s: (-s["wins"], -s["passed"]))
