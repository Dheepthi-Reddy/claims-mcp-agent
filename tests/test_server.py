import json

from mcp import Client

from claims_mcp.server import mcp


async def test_get_policyholder_info_over_mcp():
    async with Client(mcp) as client:
        result = await client.call_tool("get_policyholder_info", {"policy_id": "POL-1002"})
    assert result.is_error is False
    assert json.loads(result.content[0].text)["plan"] == "standard"
    

