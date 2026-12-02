"""The agent's side of MCP: start the claims server, list its tools, call them."""

import json
import sys
import time

from mcp import Client, StdioServerParameters

from agent.trace import Tracer

SERVER = StdioServerParameters(command=sys.executable, args=["-m", "claims_mcp.server"])


class ClaimsMCP:
    def __init__(self, target=None, tracer: Tracer | None = None):
        # target: stdio params in real runs, the in-memory server object in tests
        self._client = Client(target or SERVER)
        self._tracer = tracer or Tracer(enabled=False)

    # Start the server and connect to it.
    async def __aenter__(self):
        await self._client.__aenter__()
        return self

    async def __aexit__(self, *exc_info):
        return await self._client.__aexit__(*exc_info)

    # Translate the server's tool list into the format Claude expects
    async def anthropic_tools(self) -> list[dict]:
        tools = (await self._client.list_tools()).tools
        return [
            {"name": t.name, "description": t.description, "input_schema": t.input_schema}
            for t in tools
        ]

    # Call a tool and hand back the result as text.
    async def call(self, name: str, arguments: dict) -> str:
        self._tracer.event("mcp_request", "MCPClient", "Server",
                           {"method": "tools/call", "name": name, "arguments": arguments})
        start = time.perf_counter()
        result = await self._client.call_tool(name, arguments)
        ms = (time.perf_counter() - start) * 1000
        text = result.content[0].text if result.content else ""
        if result.is_error:
            # protocol errors (bad args, unknown tool) become data the LLM can read
            text = json.dumps({"error": text, "code": "TOOL_ERROR"})
        self._tracer.event("mcp_response", "Server", "MCPClient", text, ms)
        return text