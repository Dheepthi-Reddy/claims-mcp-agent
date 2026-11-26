"""
Integration tests for the MCP server.
"""
import json

from mcp import Client

from claims_mcp import data_store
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

async def test_check_claim_eligibility_over_mcp():
    async with Client(mcp) as client:
        result = await client.call_tool(
            "check_claim_eligibility",
            {
                "policy_id": "POL-1002",
                "category": "theft",
                "amount": 1200,
                "incident_date": "2026-11-10",
                "today": "2026-11-24",
            },
        )
    assert json.loads(result.content[0].text)["est_payout"] == 700

async def test_flag_for_human_review_over_mcp(tmp_path, monkeypatch):
    queue = tmp_path / "escalations.json"
    monkeypatch.setattr(data_store, "ESCALATIONS_PATH", queue)
    async with Client(mcp) as client:
        result = await client.call_tool(
            "flag_for_human_review",
            {"policy_id": "POL-1003", "claim_summary": "Laptop theft", "reason_code": "HIGH_VALUE"},
        )
    assert json.loads(result.content[0].text) == {"ticket_id": "ESC-0001", "status": "queued"}
    assert queue.exists()