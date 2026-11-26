"""
Integration tests for the MCP server.
"""
import json

from mcp import Client

from claims_mcp.server import mcp


# Verify that the MCP server can retrieve policyholder records correctly.
async def test_get_policyholder_info_over_mcp():
    
    # establishing mcp client connection
    async with Client(mcp) as client:
        result = await client.call_tool("get_policyholder_info", {"policy_id": "POL-1002"})
    assert result.is_error is False
    assert json.loads(result.content[0].text)["plan"] == "standard"
    
async def test_get_policy_limits_over_mcp():
    async with Client(mcp) as client:
        result = await client.call_tool("get_policy_limits", {"plan": "basic"})
    assert json.loads(result.content[0].text)["deductible"] == 250