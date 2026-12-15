"""Thin wrapper around the Claude API so every agent talks to it the same way."""
from __future__ import annotations

import json
import os
import re
from typing import Any

DEFAULT_MODEL = "claude-sonnet-5-5"


def extract_json(text: str) -> Any:
    """Pull the first JSON object or array out of a model reply."""
    text = text.strip()
    fenced = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
    if fenced:
        text = fenced.group(1).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    decoder = json.JSONDecoder()
    for i, ch in enumerate(text):
        if ch in "[{":
            try:
                value, _ = decoder.raw_decode(text[i:])
                return value
            except json.JSONDecodeError:
                continue
    raise ValueError("No JSON found in the model reply")


class LLM:
    """Small Claude client. Pass `client` in tests to avoid real API calls."""

    def __init__(self, model: str | None = None, client: Any = None):
        self.model = model or os.environ.get("CLAUDE_MODEL") or DEFAULT_MODEL
        if client is None:
            import anthropic  # imported here so tests do not need the package

            client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY
        self.client = client

    def ask(self, prompt: str, system: str = "", max_tokens: int = 2000) -> str:
        kwargs: dict[str, Any] = {
            "model": self.model,
            "max_tokens": max_tokens,
            "messages": [{"role": "user", "content": prompt}],
        }
        if system:
            kwargs["system"] = system
        reply = self.client.messages.create(**kwargs)
        return "".join(b.text for b in reply.content if getattr(b, "type", "") == "text")

    def ask_json(self, prompt: str, system: str = "", max_tokens: int = 2000) -> Any:
        system = (system + "\n\n" if system else "") + "Reply with valid JSON only, no other text."
        return extract_json(self.ask(prompt, system=system, max_tokens=max_tokens))
