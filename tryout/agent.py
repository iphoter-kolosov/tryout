"""One contender: a strategy + a model working inside its own forked world."""
from __future__ import annotations

import time
from dataclasses import dataclass, field

from .llm import ChatResponseError, ModelConfig, Usage, chat_json
from .prices import cost_usd
from .world import World

MAX_CONTEXT_FILES = 40
MAX_TEST_OUTPUT = 6000

STRATEGIES: dict[str, str] = {
    "surgeon": "Make the smallest possible change that makes every test pass. Touch as few lines as you can.",
    "reader": "First read the tests as the specification and list every rule they imply, then implement all rules cleanly.",
    "rewriter": "Rewrite the failing functions from scratch so they are obviously correct, readable and typed.",
}

SYSTEM = """You are a software engineer competing with other engineers on the same task.
Each of you works in an isolated copy of the project. The test command decides who wins;
ties go to the smaller diff. Never edit tests. Reply with JSON only:
{"plan": "<one sentence>", "files": [{"path": "relative/path.py", "content": "<full new file content>"}]}"""


@dataclass
class Attempt:
    name: str
    strategy: str
    model: str
    world_id: str = ""
    rounds: int = 0
    passed: bool = False
    exit_code: int = -1
    diff: str = ""
    diff_lines: int = 0
    seconds: float = 0.0
    plans: list[str] = field(default_factory=list)
    error: str = ""
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: float | None = 0.0

    def record_usage(self, usage: Usage) -> None:
        self.tokens_in += usage.prompt_tokens
        self.tokens_out += usage.completion_tokens
        if self.cost_usd is not None:
            subtotal = self.cost_usd
            self.cost_usd = None
            charge = cost_usd(self.model, usage)
            if charge is not None:
                self.cost_usd = subtotal + charge

    def score(self) -> tuple:
        # Passing beats failing; then smaller diff; then fewer rounds; then speed.
        return (not self.passed, self.diff_lines, self.rounds, self.seconds)


def _snapshot(world: World, test_output: str) -> str:
    files = [f for f in world.list_files() if not f.endswith((".png", ".jpg", ".lock"))][:MAX_CONTEXT_FILES]
    parts = [f"### {path}\n```\n{world.read(path)}\n```" for path in files]
    return "\n\n".join(parts) + f"\n\n### Test output\n```\n{test_output[-MAX_TEST_OUTPUT:]}\n```"


def compete(attempt: Attempt, world: World, cfg: ModelConfig, task: str, test_cmd: str, max_rounds: int) -> Attempt:
    started = time.monotonic()
    attempt.world_id = world.id
    try:
        result = world.run(test_cmd)
        for round_no in range(1, max_rounds + 1):
            attempt.rounds = round_no
            prompt = (
                f"Task: {task}\nYour strategy: {STRATEGIES[attempt.strategy]}\n"
                f"Test command: {test_cmd} (exit {result.exit_code})\n\n{_snapshot(world, result.output)}"
            )
            try:
                reply = chat_json(cfg, SYSTEM, prompt)
            except ChatResponseError as err:
                attempt.record_usage(err.usage)
                raise
            except Exception:
                attempt.cost_usd = None
                raise
            attempt.record_usage(reply.usage)
            attempt.plans.append(str(reply.data.get("plan", "")))
            for f in reply.data.get("files", []):
                if "/tests/" in f"/{f['path']}" or f["path"].startswith("test"):
                    continue  # editing tests would be cheating
                world.write(f["path"], f["content"])
            result = world.run(test_cmd)
            if result.exit_code == 0:
                break
        attempt.exit_code = result.exit_code
        attempt.passed = result.exit_code == 0
        attempt.diff = world.diff()
        attempt.diff_lines = sum(
            1 for line in attempt.diff.splitlines()
            if line[:1] in "+-" and not line.startswith(("+++", "---"))
        )
    except Exception as err:  # one contender failing must not stop the others; recorded in the report
        attempt.error = f"{type(err).__name__}: {err}"
    attempt.seconds = round(time.monotonic() - started, 1)
    return attempt
