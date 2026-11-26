import asyncio
import json
import sys

from mcp import Client, StdioServerParameters


async def main(tool: str, args: dict) -> None:
    params = StdioServerParameters(command=sys.executable, args=["-m", "claims_mcp.server"])
    async with Client(params) as client:
        tools = await client.list_tools()
        print("Tools on server:", [t.name for t in tools.tools])
        result = await client.call_tool(tool, args)
        print(f"\n{tool}({args}) ->")
        print(result.content[0].text)

if __name__ == "__main__":
    asyncio.run(main(sys.argv[1], json.loads(sys.argv[2]) if len(sys.argv) > 2 else {}))
    