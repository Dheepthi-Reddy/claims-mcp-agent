"""Thin wrapper around the Anthropic Messages API, so tests can swap in a fake."""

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