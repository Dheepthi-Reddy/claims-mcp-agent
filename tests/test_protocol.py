"""Protocol-level tests: what an MCP client actually sees."""

import json
import logging

import pytest
from mcp import Client

from claims_mcp.server import mcp

EXPECTED_ARGS = {
    "get_policyholder_info": ["policy_id"],
    "get_policy_limits": ["plan"],
    "check_claim_eligibility": ["policy_id", "category", "amount", "incident_date", "today"],
    "flag_for_human_review": ["policy_id", "claim_summary", "reason_code"],
}


async def list_tools():
    async with Client(mcp) as client:
        return {t.name: t for t in (await client.list_tools()).tools}


async def test_server_lists_exactly_the_four_tools():
    assert sorted(await list_tools()) == sorted(EXPECTED_ARGS)


@pytest.mark.parametrize("name", EXPECTED_ARGS)
async def test_every_argument_is_required_in_the_schema(name):
    schema = (await list_tools())[name].input_schema
    assert schema["type"] == "object"
    assert list(schema["properties"]) == EXPECTED_ARGS[name]
    assert schema["required"] == EXPECTED_ARGS[name]


async def test_amount_is_a_number_in_the_schema():
    schema = (await list_tools())["check_claim_eligibility"].input_schema
    assert schema["properties"]["amount"]["type"] == "number"


@pytest.mark.parametrize("name", EXPECTED_ARGS)
async def test_every_tool_has_a_description(name):
    assert len((await list_tools())[name].description) > 50


async def test_domain_error_is_data_not_protocol_error():
    async with Client(mcp) as client:
        result = await client.call_tool("get_policyholder_info", {"policy_id": "POL-9999"})
    assert result.is_error is False
    assert json.loads(result.content[0].text)["code"] == "POLICY_NOT_FOUND"


async def test_missing_argument_is_protocol_error():
    async with Client(mcp) as client:
        result = await client.call_tool("get_policyholder_info", {})
    assert result.is_error is True
    assert "policy_id" in result.content[0].text


async def test_wrong_type_is_protocol_error():
    async with Client(mcp) as client:
        result = await client.call_tool(
            "check_claim_eligibility",
            {
                "policy_id": "POL-1002",
                "category": "theft",
                "amount": "a lot",
                "incident_date": "2026-11-10",
                "today": "2026-11-24",
            },
        )
    assert result.is_error is True
    assert "amount" in result.content[0].text


async def test_unknown_tool_is_protocol_error():
    async with Client(mcp) as client:
        result = await client.call_tool("delete_all_claims", {})
    assert result.is_error is True


async def test_tool_calls_are_logged(caplog):
    with caplog.at_level(logging.INFO, logger="claims_mcp.server"):
        async with Client(mcp) as client:
            await client.call_tool("get_policy_limits", {"plan": "basic"})
    assert "tools/call get_policy_limits" in caplog.text