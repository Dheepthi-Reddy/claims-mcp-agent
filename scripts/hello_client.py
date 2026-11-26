import asyncio
import sys
from pathlib import Path

from mcp import Client, StdioServerParameters

SERVER = Path(__file__).with_name("hello_server.py")

async def main() -> None:
    params = StdioServerParameters(command=sys.executable, args=[str(SERVER)])
    async with Client(params) as client:
        print("Connected to:", client.server_info.name)
        result = await client.list_tools()
        for tool in result.tools:
            print(f"- {tool.name}: {tool.description.splitlines()[0]}")
            print(f"  inputSchema: {tool.input_schema}")
        reply = await client.call_tool("ping", {"name": "lab"})
        print("ping ->", reply.content[0].text)

if __name__ == "__main__":
    asyncio.run(main())