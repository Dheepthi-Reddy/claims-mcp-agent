from mcp.server import MCPServer

mcp = MCPServer("Hello claims")

@mcp.tool()
def ping(name: str = "world") -> str:
    """Health check. Returns a greeting so a client can prove the connection works.

    Use only to test connectivity; it touches no claims data.
    """
    return f"pong, {name}"

if __name__ == "__main__":
    mcp.run()