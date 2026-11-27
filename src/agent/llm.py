"""Thin wrapper around the Anthropic Messages API, so tests can swap in a fake."""
import itertools
from types import SimpleNamespace

import anthropic

from agent import config


class AnthropicLLM:
    def __init__(self, model: str = config.MODEL, client=None):
        self.model = model
        self._client = client or anthropic.AsyncAnthropic()  # reads ANTHROPIC_API_KEY

    async def create(self, system: str, messages: list[dict], tools: list[dict]):
        # no tool_choice: this model rejects forced tool calls, the prompt steers instead
        return await self._client.messages.create(
            model=self.model,
            max_tokens=config.MAX_TOKENS,
            system=system,
            messages=messages,
            tools=tools,
            thinking={"type": "adaptive", "display": "summarized"},
        )

    
# --- test double -----------------------------------------------------------
_ids = itertools.count(1)


def text(value: str):
    return SimpleNamespace(type="text", text=value)


def thinking(value: str):
    return SimpleNamespace(type="thinking", thinking=value, signature="fake-signature")


def refusal(category: str = "general_harms"):
    """Put this in a scripted turn to make FakeLLM answer with stop_reason "refusal"."""
    return SimpleNamespace(type="refusal_marker", category=category)


def tool_use(name: str, **arguments):
    return SimpleNamespace(type="tool_use", id=f"toolu_{next(_ids)}", name=name, input=arguments)


class FakeLLM:
    """Plays back scripted turns in order and records every request it receives."""

    model = "fake-llm"

    def __init__(self, *turns: list):
        self._turns = list(turns)
        self.calls = []

    async def create(self, system: str, messages: list[dict], tools: list[dict]):
        self.calls.append({"system": system, "messages": list(messages), "tools": tools})
        if not self._turns:
            raise AssertionError("FakeLLM ran out of scripted turns")
        turn = self._turns.pop(0)
        content = [b for b in turn if b.type != "refusal_marker"]
        marker = next((b for b in turn if b.type == "refusal_marker"), None)
        if marker is not None:
            details = SimpleNamespace(type="refusal", category=marker.category)
            return SimpleNamespace(stop_reason="refusal", stop_details=details, content=content)
        stop = "tool_use" if any(b.type == "tool_use" for b in content) else "end_turn"
        return SimpleNamespace(stop_reason=stop, stop_details=None, content=content)