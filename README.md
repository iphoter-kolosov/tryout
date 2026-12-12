# Tryout: fork the world, let agents compete, keep only the winner

Built for the **#ArchilHolidayHack** on [Archil](https://archil.com).

A coding agent gets a task right only some of the time. Trying several agents at once is normally either
**unsafe**, because they all edit the same checkout, or **slow**, because every copy needs its own clone and
dependency install. Tryout uses Archil's sandbox fork to avoid both:

1. **Boot once.** One Archil sandbox gets your project and its dependencies, and a frozen copy of the starting
   tree is saved.
2. **Fork N times.** Each contender gets an identical copy of that state, already set up, in about a second.
3. **Compete.** Each contender pairs a strategy with a model, for example `surgeon` with your cheap model and
   `rewriter` with your strong one. It edits its own copy until your test command passes.
4. **Judge by the tests, not by vibes.** The winner is the contender that passes. Ties go to the smaller diff,
   then to fewer rounds, then to speed.
5. **Keep only the winner.** The losing copies are deleted. Your original project and the starting copy are
   never touched. You get `winner.patch` and a report.
6. **Remember.** Every attempt is appended to `attempts.csv` on a durable Archil disk (`tryout-ledger`).
   `tryout board` shows which strategy and model actually win on *your* code over time.

## How Archil is used

| Archil feature | What Tryout does with it |
|---|---|
| Sandboxes (`archil.create_sandbox`, `python:3.12-slim`) | One isolated microVM per contender, so agents can't break each other or your machine |
| Sandbox fork (`sandbox.fork()`) | Copies the base world after setup: N copies for the cost of one install |
| `sandbox.exec` / `files.upload_file` | Uploads the project, runs tests, reads and writes files, makes the diff |
| Disks (`archil.create_disk`, `put_object` / `get_object`) | A durable shared ledger of every attempt and report across runs and machines |

The models are called from your machine. Model keys never enter a sandbox; only code runs there.

## Run it

```bash
pip install archil==0.26.2
export ARCHIL_API_KEY=key-...            # console.archil.com → API keys
export ARCHIL_REGION=aws-us-east-1
export TRYOUT_API_KEY=sk-...             # any OpenAI-compatible endpoint
export TRYOUT_MODEL=gpt-6.1-terra        # default model for contenders
# export TRYOUT_BASE_URL=https://openrouter.ai/api/v1   # optional

python -m tryout run examples/invoice-bug \
  --task "Fix the invoice module so every test passes" \
  --setup "pip install -q -r requirements.txt" \
  --test "python -m pytest -q" \
  --agents surgeon:gpt-6-luna,reader,rewriter:gpt-6.2-astra

python -m tryout board
```

Output: the live progress of each contender, a ranked table, `tryout-runs/<run>/report.md`, `winner.patch`, and the
same report stored on the Archil ledger disk.

**Cost tracking.** The report shows input/output tokens and estimated USD per attempt. On the board, each model’s
total spend across all strategies, including losing attempts, is divided by its wins for `cost_per_win` and by
its attempts for `avg_cost`. Missing usage or prices make the affected costs `n/a`. To add or override rates
in USD per million tokens, point `TRYOUT_PRICES` to a JSON file such as
`{"my-model": {"input": 1, "cached_input": 0.1, "output": 5}}`.

## The demo task

`examples/invoice-bug` is a small billing module with three real money bugs:

- an invoice split whose parts don't add up to the total;
- a discount that isn't clamped and truncates cents, so it can produce negative or wrong prices;
- VAT that truncates instead of rounding half-up.

9 of its 16 tests fail at the start. A sample result is in [docs/sample-report.md](docs/sample-report.md): three contenders, all green in ~10 s, the cheapest model won with a 12-line patch. This is the kind of bug where "almost right" costs real money, so the tests are
the judge.

## Why this matters beyond the hackathon

Best-of-N with isolated state is how you make cheap models reliable. Run three cheap contenders in parallel instead
of one expensive one, and keep only the result that proves itself. The ledger turns that into data: after a week
you know which strategy and model to send to which kind of task. Tryout works with any repository that has a test
command, in any language the sandbox image supports.

## License

MIT
