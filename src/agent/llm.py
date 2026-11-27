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
        )

    
# --- test double -----------------------------------------------------------
_ids = itertools.count(1)


def text(value: str):
    return SimpleNamespace(type="text", text=value)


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
        content = self._turns.pop(0)
        stop = "tool_use" if any(b.type == "tool_use" for b in content) else "end_turn"
        return SimpleNamespace(stop_reason=stop, content=content)