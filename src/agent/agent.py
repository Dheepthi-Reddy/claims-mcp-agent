"""Simple agent: one hardcoded request, one LLM call, one tool call through MCP. No loop yet."""

import asyncio
import json
import time

from agent.llm import AnthropicLLM
from agent.mcp_client import ClaimsMCP
from agent.trace import Tracer

SYSTEM = (
    "You are an insurance claims assistant with tools for a claims system. "
    "Before calling a tool, write one short sentence starting with 'Thought:' "
    "that says why you are calling it."
)
REQUEST = "Policy POL-1002 here. Which plan am I on, and which categories does it cover?"


async def run_once(request: str, llm, mcp: ClaimsMCP, tracer: Tracer | None = None) -> dict:
    tracer = tracer or Tracer(enabled=False)
    tools = await mcp.anthropic_tools()
    messages = [{"role": "user", "content": request}]

    tracer.event("llm_request", "Agent", "LLM",
                 {"model": llm.model, "tools": [t["name"] for t in tools]})
    start = time.perf_counter()
    response = await llm.create(SYSTEM, messages, tools)
    tracer.event("llm_response", "LLM", "Agent", {"stop_reason": response.stop_reason},
                 (time.perf_counter() - start) * 1000)

    text = " ".join(b.text.strip() for b in response.content if b.type == "text")
    thought = text.removeprefix("Thought:").strip()  # the console adds its own label
    if thought:
        tracer.event("thought", "Agent", "Agent", thought)

    tool_use = next((b for b in response.content if b.type == "tool_use"), None)
    if tool_use is None:
        return {"tool": None, "input": None, "observation": None, "text": text}

    tracer.event("tool_call", "Agent", "MCPClient",
                 {"name": tool_use.name, "input": tool_use.input})
    observation = await mcp.call(tool_use.name, tool_use.input)
    tracer.event("observation", "MCPClient", "Agent", observation)
    return {"tool": tool_use.name, "input": tool_use.input, "observation": json.loads(observation)}


async def main() -> None:
    tracer = Tracer()
    async with ClaimsMCP(tracer=tracer) as mcp:
        result = await run_once(REQUEST, AnthropicLLM(), mcp, tracer)
    print(json.dumps(result, indent=2))
    if tracer.enabled:
        print(f"trace: {tracer.path}")


if __name__ == "__main__":
    asyncio.run(main())