"""Model token prices in USD per million tokens."""
from __future__ import annotations

import json
import os
from typing import TypedDict

from .llm import Usage


class Price(TypedDict):
    input: float
    cached_input: float
    output: float


# TRYOUT_PRICES can point to a JSON file of model overrides with this same shape.
DEFAULT_PRICES: dict[str, Price] = {
    "gpt-6-luna": {"input": 0.25, "cached_input": 0.025, "output": 2},
    "gpt-6.1-terra": {"input": 1, "cached_input": 0.1, "output": 5},
    "gpt-6.2-astra": {"input": 10, "cached_input": 1, "output": 50},
    "gpt-6.2-sol": {"input": 2, "cached_input": 0.2, "output": 10},
}


def cost_usd(model: str, usage: Usage) -> float | None:
    if not usage.reported:
        return None
    prices = DEFAULT_PRICES
    if path := os.environ.get("TRYOUT_PRICES"):
        with open(path, encoding="utf-8") as file:
            prices = {**DEFAULT_PRICES, **json.load(file)}
    price = prices.get(model)
    if price is None:
        return None
    uncached = usage.prompt_tokens - usage.cached_tokens
    return (uncached * price["input"] + usage.cached_tokens * price["cached_input"]
            + usage.completion_tokens * price["output"]) / 1_000_000
