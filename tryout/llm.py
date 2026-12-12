"""Minimal OpenAI-compatible chat client (stdlib only).

Agents think on the caller's machine; only code runs inside Archil sandboxes,
so model credentials never enter a sandbox.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass

DEFAULT_BASE_URL = "https://api.openai.com/v1"
REQUEST_TIMEOUT_S = 180


@dataclass(frozen=True)
class ModelConfig:
    model: str
    base_url: str
    api_key: str

    @classmethod
    def from_env(cls, model: str | None = None) -> "ModelConfig":
        key = os.environ.get("TRYOUT_API_KEY") or os.environ.get("OPENAI_API_KEY")
        if not key:
            raise RuntimeError("Set TRYOUT_API_KEY (or OPENAI_API_KEY) for the agents' model")
        chosen = model or os.environ.get("TRYOUT_MODEL")
        if not chosen:
            raise RuntimeError("Set TRYOUT_MODEL or pass --model")
        return cls(model=chosen, base_url=os.environ.get("TRYOUT_BASE_URL", DEFAULT_BASE_URL).rstrip("/"), api_key=key)


@dataclass(frozen=True)
class Usage:
    prompt_tokens: int
    completion_tokens: int
    cached_tokens: int = 0
    reported: bool = True


@dataclass(frozen=True)
class ChatResult:
    data: dict
    usage: Usage


class ChatResponseError(RuntimeError):
    """A model response can be billable even when its message is unusable."""

    def __init__(self, message: str, usage: Usage) -> None:
        super().__init__(message)
        self.usage = usage


def chat_json(cfg: ModelConfig, system: str, user: str) -> ChatResult:
    """One chat completion that must return a JSON object."""
    body = {
        "model": cfg.model,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "response_format": {"type": "json_object"},
    }
    req = urllib.request.Request(
        f"{cfg.base_url}/chat/completions",
        data=json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {cfg.api_key}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT_S) as resp:
            payload = json.load(resp)
    except urllib.error.HTTPError as err:
        raise RuntimeError(f"model call failed: HTTP {err.code}: {err.read()[:400]!r}") from err
    counts = payload.get("usage") or {}
    prompt = counts.get("prompt_tokens")
    completion = counts.get("completion_tokens")
    total = counts.get("total_tokens")
    # Some providers (Gemini) leave hidden reasoning out of completion_tokens but bill it as output; total minus prompt catches it.
    if prompt is not None and completion is not None and total is not None and total - prompt > completion:
        completion = total - prompt
    details = counts.get("prompt_tokens_details") or {}
    usage = Usage(prompt or 0, completion or 0, details.get("cached_tokens") or 0,
                  reported=prompt is not None and completion is not None)
    try:
        content = payload["choices"][0]["message"]["content"]
        data = json.loads(content)
    except (KeyError, IndexError, TypeError, json.JSONDecodeError) as err:
        raise ChatResponseError(f"invalid model message: {err}", usage) from err
    if not isinstance(data, dict):
        raise ChatResponseError("model message must be a JSON object", usage)
    return ChatResult(data, usage)
