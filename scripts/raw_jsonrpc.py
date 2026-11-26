"""Speak raw JSON-RPC to the claims server over stdio, no SDK client.

Shows exactly what travels on the wire: one JSON object per line on stdin/stdout.
Run: uv run python scripts/raw_jsonrpc.py
"""

import json
import subprocess
import sys

from mcp.types import LATEST_PROTOCOL_VERSION

MESSAGES = [
    {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": LATEST_PROTOCOL_VERSION,
            "capabilities": {},
            "clientInfo": {"name": "raw-client", "version": "0.1"},
        },
    },
    {"jsonrpc": "2.0", "method": "notifications/initialized"},
    {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
    {
        "jsonrpc": "2.0",
        "id": 3,
        "method": "tools/call",
        "params": {"name": "get_policy_limits", "arguments": {"plan": "basic"}},
    },
]


def main() -> None:
    server = subprocess.Popen(
        [sys.executable, "-m", "claims_mcp.server"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    for message in MESSAGES:
        line = json.dumps(message)
        print(f"\n>>> client to server\n{line}")
        server.stdin.write(line + "\n")
        server.stdin.flush()
        if "id" in message:  # requests get exactly one response line back
            print(f"<<< server to client\n{server.stdout.readline().strip()[:400]}")
    server.stdin.close()
    server.wait(timeout=5)


if __name__ == "__main__":
    main()