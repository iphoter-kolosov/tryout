"""tryout — fork the world, let agents compete, keep only the winner.

    tryout run ./my-project --task "make the tests pass" --test "python -m pytest -q" \
        --setup "pip install -q -r requirements.txt" --agents surgeon,reader,rewriter
    tryout board
"""
from __future__ import annotations

import argparse
import concurrent.futures
import datetime as dt
import json
import sys
from pathlib import Path

import os

import archil

from . import ledger
from .agent import STRATEGIES, Attempt, compete
from .llm import ModelConfig
from .world import create_world

DEFAULT_ROUNDS = 3


def _parse_agents(spec: str, default_model: str) -> list[Attempt]:
    attempts = []
    for i, item in enumerate(spec.split(",")):
        strategy, _, model = item.strip().partition(":")
        if strategy not in STRATEGIES:
            raise SystemExit(f"unknown strategy {strategy!r}; choose from {', '.join(STRATEGIES)}")
        attempts.append(Attempt(name=f"{i + 1}-{strategy}", strategy=strategy, model=model or default_model))
    return attempts


def _money(amount: float | None) -> str:
    return "n/a" if amount is None else f"${amount:.4f}"


def _report(run_id: str, task: str, base_tests: int, attempts: list[Attempt], winner: Attempt | None) -> str:
    lines = [f"# Tryout {run_id}", "", f"**Task:** {task}", "",
             f"Baseline tests exit code: {base_tests} (the untouched world).", "",
             "| contender | model | passed | diff lines | rounds | seconds | tokens (in/out) | cost $ | note |",
             "|---|---|---|---|---|---|---|---|---|"]
    total: float | None = 0.0
    for a in sorted(attempts, key=Attempt.score):
        mark = "🏆 " if winner and a.name == winner.name else ""
        note = a.error or (a.plans[-1] if a.plans else "")
        lines.append(f"| {mark}{a.name} | {a.model} | {'yes' if a.passed else 'no'} | {a.diff_lines} | "
                     f"{a.rounds} | {a.seconds} | {a.tokens_in}/{a.tokens_out} | {_money(a.cost_usd)} | {note[:90]} |")
        if total is not None:
            total = total + a.cost_usd if a.cost_usd is not None else None
    lines += ["", f"Total for this run: {_money(total)} across {len(attempts)} attempts; "
                  f"winner cost {_money(winner.cost_usd if winner else None)}"]
    if winner:
        lines += ["", f"## Winning patch ({winner.name})", "", "```diff", winner.diff.strip(), "```"]
    else:
        lines += ["", "No contender passed. The original world is untouched."]
    return "\n".join(lines) + "\n"


def cmd_run(args: argparse.Namespace) -> int:
    cfg = ModelConfig.from_env(args.model)
    attempts = _parse_agents(args.agents, cfg.model)
    run_id = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d-%H%M%S")
    out_dir = Path(args.out) / run_id
    out_dir.mkdir(parents=True, exist_ok=True)

    print(f"[tryout {run_id}] booting base world on Archil…", flush=True)
    base = create_world(Path(args.project), args.setup, name=f"tryout-{run_id}-base")
    base_tests = base.run(args.test).exit_code
    print(f"[tryout] base world {base.id}: tests exit {base_tests}; forking {len(attempts)} copies…", flush=True)
    worlds = [base.fork(name=f"tryout-{run_id}-{a.name}") for a in attempts]

    with concurrent.futures.ThreadPoolExecutor(max_workers=len(attempts)) as pool:
        futures = [
            pool.submit(compete, a, w, ModelConfig(a.model, cfg.base_url, cfg.api_key), args.task, args.test, args.rounds)
            for a, w in zip(attempts, worlds)
        ]
        for fut in concurrent.futures.as_completed(futures):
            a = fut.result()
            print(f"[tryout] {a.name}: passed={a.passed} diff={a.diff_lines} rounds={a.rounds} {a.seconds}s {a.error}", flush=True)

    ranked = sorted(attempts, key=Attempt.score)
    winner = ranked[0] if ranked and ranked[0].passed else None
    report = _report(run_id, args.task, base_tests, attempts, winner)
    (out_dir / "report.md").write_text(report)
    (out_dir / "attempts.json").write_text(json.dumps([a.__dict__ for a in attempts], indent=2))
    if winner:
        (out_dir / "winner.patch").write_text(winner.diff)

    # Losers vanish; the winner's world stays alive so you can inspect or promote it.
    for a, w in zip(attempts, worlds):
        if not (winner and a.name == winner.name) and not args.keep:
            w.delete()
    # Archil keeps a fork's disk as a child of its parent, so the base world can only go once no fork survives.
    if not args.keep and not winner:
        base.delete()
    disk_id = ledger.record(run_id, args.task, attempts, winner.name if winner else None, report)

    print(report)
    print(f"[tryout] report: {out_dir}/report.md · ledger disk {disk_id}"
          + (f" · winner world {winner.world_id}" if winner else ""), flush=True)
    return 0 if winner else 1


def cmd_board(_: argparse.Namespace) -> int:
    rows = ledger.leaderboard()
    print("| strategy | model | runs | wins | passed | cost_per_win | avg_cost |\n|---|---|---|---|---|---|---|")
    for r in rows:
        print(f"| {r['strategy']} | {r['model']} | {r['runs']} | {r['wins']} | {r['passed']} | "
              f"{_money(r['cost_per_win'])} | {_money(r['avg_cost'])} |")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="tryout", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="race agents on forked copies of a project")
    r.add_argument("project")
    r.add_argument("--task", required=True)
    r.add_argument("--test", required=True, help="command whose exit code 0 means success")
    r.add_argument("--setup", help="command to install dependencies once, before forking")
    r.add_argument("--agents", default="surgeon,reader,rewriter", help="strategy[:model],… ")
    r.add_argument("--model", help="default model for contenders (or TRYOUT_MODEL)")
    r.add_argument("--rounds", type=int, default=DEFAULT_ROUNDS)
    r.add_argument("--out", default="tryout-runs")
    r.add_argument("--keep", action="store_true", help="keep every world for inspection")
    r.set_defaults(func=cmd_run)
    b = sub.add_parser("board", help="win rates per strategy and model across all runs")
    b.set_defaults(func=cmd_board)
    args = p.parse_args(argv)
    archil.configure(api_key=os.environ.get("ARCHIL_API_KEY"), region=os.environ.get("ARCHIL_REGION", "aws-us-east-1"))
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
