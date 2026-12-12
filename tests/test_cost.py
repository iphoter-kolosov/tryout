import csv
import io
import json
from unittest.mock import Mock

import pytest

from tryout import cli, ledger, llm
from tryout.agent import Attempt, compete
from tryout.llm import ChatResult, ModelConfig, Usage
from tryout.prices import cost_usd
from tryout.world import RunResult


MODEL = "gpt-6.1-terra"
CFG = ModelConfig(MODEL, "https://provider.invalid/v1", "")


@pytest.fixture(autouse=True)
def default_prices(monkeypatch):
    monkeypatch.delenv("TRYOUT_PRICES", raising=False)


@pytest.mark.parametrize(("model", "expected"), [
    ("gpt-6-luna", 2.275), (MODEL, 6.1), ("gpt-6.2-astra", 61), ("gpt-6.2-sol", 12.2),
    ("unpriced", None),
])
def test_cost_usd(model, expected):
    assert cost_usd(model, Usage(2_000_000, 1_000_000, 1_000_000)) == expected


def test_price_override(tmp_path, monkeypatch):
    path = tmp_path / "prices.json"
    path.write_text(json.dumps({MODEL: {"input": 3, "cached_input": 0.5, "output": 7}}))
    monkeypatch.setenv("TRYOUT_PRICES", str(path))
    assert cost_usd(MODEL, Usage(2_000_000, 1_000_000, 1_000_000)) == 10.5
    assert cost_usd("gpt-6-luna", Usage(1_000_000, 0)) == 0.25
    assert cost_usd(MODEL, Usage(0, 0, reported=False)) is None


def response(usage=None, content='{"files": []}'):
    payload = {"choices": [{"message": {"content": content}}]}
    if usage is not None:
        payload["usage"] = usage
    return io.BytesIO(json.dumps(payload).encode())


@pytest.mark.parametrize(("counts", "expected"), [
    ({"prompt_tokens": 15, "completion_tokens": 2, "prompt_tokens_details": {"cached_tokens": 10}},
     Usage(15, 2, 10)),
    ({"prompt_tokens": 0, "completion_tokens": 0}, Usage(0, 0)),
    (None, Usage(0, 0, reported=False)),
])
def test_chat_result(monkeypatch, counts, expected):
    monkeypatch.setattr(llm.urllib.request, "urlopen", Mock(return_value=response(counts)))
    assert llm.chat_json(CFG, "", "") == ChatResult({"files": []}, expected)


@pytest.mark.parametrize(("first", "tokens_in", "tokens_out", "cost"), [
    ({"prompt_tokens": 10, "completion_tokens": 3}, 15, 4, 30.5e-6),
    (None, 5, 1, None),
])
def test_round_totals(monkeypatch, first, tokens_in, tokens_out, cost):
    second = {"prompt_tokens": 5, "completion_tokens": 1, "prompt_tokens_details": {"cached_tokens": 5}}
    monkeypatch.setattr(llm.urllib.request, "urlopen", Mock(side_effect=[response(first), response(second)]))
    world = Mock()
    world.list_files.return_value = []
    world.diff.return_value = ""
    world.run.side_effect = [RunResult(1, ""), RunResult(1, ""), RunResult(0, "")]
    attempt = compete(Attempt("a", "reader", MODEL), world, CFG, "task", "test", 2)
    assert attempt.passed and attempt.rounds == 2
    assert (attempt.tokens_in, attempt.tokens_out) == (tokens_in, tokens_out)
    if cost is None:
        assert attempt.cost_usd is None
    else:
        assert attempt.cost_usd == pytest.approx(cost)


def test_cost_of_invalid_reply(monkeypatch):
    reply = response({"prompt_tokens": 100, "completion_tokens": 10}, content="broken")
    monkeypatch.setattr(llm.urllib.request, "urlopen", Mock(return_value=reply))
    world = Mock()
    world.list_files.return_value = []
    world.run.return_value = RunResult(1, "")
    attempt = compete(Attempt("a", "reader", MODEL), world, CFG, "task", "test", 1)
    assert attempt.error and not attempt.passed
    assert (attempt.tokens_in, attempt.tokens_out, attempt.cost_usd) == (100, 10, 0.00015)


@pytest.mark.parametrize("header", [ledger.HEADER[:-3], ledger.HEADER])
def test_mixed_ledger_and_board(monkeypatch, capsys, header):
    history = io.StringIO()
    csv.writer(history).writerows([
        header,
        ["r1", "task", "a", "reader", "legacy", True, 1, 1, 1, True],
        ["r2", "task", "b", "reader", "legacy", False, 1, 1, 1, False, 2, 3, 0.5],
        ["r2", "task", "c", "reader", MODEL, True, 1, 1, 1, True, 2, 3, 0.1],
        ["r2", "task", "d", "surgeon", MODEL, False, 1, 1, 1, False, 2, 3, 0.4],
        ["r2", "task", "e", "reader", "no-wins", True, 1, 1, 1, False, 0, 0, 0.0],
        ["r3", "task", "f", "reader", "unpriced", True, 1, 1, 1, True, 2, 3, None],
    ])
    monkeypatch.setattr(ledger, "_disk", lambda: None)
    monkeypatch.setattr(ledger, "_read", lambda disk, key: history.getvalue())
    rows = ledger.leaderboard()
    assert len(rows) == 5
    for row in rows:
        if row["model"] == MODEL:
            assert (row["cost_per_win"], row["avg_cost"]) == (0.5, 0.25)
        elif row["model"] == "no-wins":
            assert (row["cost_per_win"], row["avg_cost"]) == (None, 0.0)
        else:
            assert (row["cost_per_win"], row["avg_cost"]) == (None, None)
    cli.cmd_board(None)
    board = capsys.readouterr().out
    assert "cost_per_win | avg_cost" in board
    assert f"| surgeon | {MODEL} | 1 | 0 | 0 | $0.5000 | $0.2500 |" in board


def test_record_upgrades_existing_csv(monkeypatch, tmp_path):
    history = tmp_path / "attempts.csv"
    with history.open("w", newline="") as file:
        csv.writer(file).writerows([ledger.HEADER[:-3], ["old", "line 1,\nline 2", "a", "reader", MODEL,
                                                         True, 1, 1, 1, True]])

    def put_object(key, value):
        path = tmp_path / key
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value)

    disk = Mock()
    disk.get_object.side_effect = lambda key: (tmp_path / key).read_bytes()
    disk.put_object.side_effect = put_object
    monkeypatch.setattr(ledger, "_disk", lambda: disk)
    winner = Attempt("b", "surgeon", MODEL, passed=True, tokens_in=150, tokens_out=15, cost_usd=0.1)
    other = Attempt("c", "reader", "unpriced", cost_usd=None)
    report = cli._report("new", "task", 1, [winner, other], winner)
    ledger.record("new", "task", [winner, other], winner.name, report)
    with history.open(newline="") as file:
        rows = csv.DictReader(file)
        assert rows.fieldnames == ledger.HEADER
        old, new, unknown = rows
    assert old["task"] == "line 1,\nline 2" and old["cost_usd"] == ""
    assert [new[key] for key in ("tokens_in", "tokens_out", "cost_usd")] == ["150", "15", "0.1"]
    assert unknown["cost_usd"] == ""
    assert (tmp_path / "runs/new/report.md").read_text() == report
    assert "| 150/15 | $0.1000 |" in report
    assert "Total for this run: n/a across 2 attempts; winner cost $0.1000" in report
    other.cost_usd = 0.05
    report = cli._report("new", "task", 1, [winner, other], winner)
    assert "Total for this run: $0.1500 across 2 attempts; winner cost $0.1000" in report
