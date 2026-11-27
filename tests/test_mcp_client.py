import json

from agent.mcp_client import ClaimsMCP
from agent.trace import Tracer, load_events
from claims_mcp.server import mcp as server


async def test_tools_are_converted_to_anthropic_format():
    async with ClaimsMCP(server) as client:
        tools = await client.anthropic_tools()
    assert [t["name"] for t in tools] == [
        "get_policyholder_info",
        "get_policy_limits",
        "check_claim_eligibility",
        "flag_for_human_review",
    ]
    assert all(set(t) == {"name", "description", "input_schema"} for t in tools)
    assert tools[0]["input_schema"]["required"] == ["policy_id"]


async def test_call_returns_the_tool_result_as_json_text():
    async with ClaimsMCP(server) as client:
        text = await client.call("get_policy_limits", {"plan": "basic"})
    assert json.loads(text)["deductible"] == 250


async def test_protocol_error_becomes_error_data():
    async with ClaimsMCP(server) as client:
        text = await client.call("get_policyholder_info", {})
    result = json.loads(text)
    assert result["code"] == "TOOL_ERROR"
    assert "policy_id" in result["error"]


async def test_mcp_round_trip_is_traced(tmp_path):
    tracer = Tracer(run_id="run-1", enabled=True, trace_dir=tmp_path)
    async with ClaimsMCP(server, tracer) as client:
        await client.call("get_policy_limits", {"plan": "basic"})
    events = load_events(tmp_path / "run-1.jsonl")
    assert [e["kind"] for e in events] == ["mcp_request", "mcp_response"]
    assert events[0]["payload"] == {
        "method": "tools/call",
        "name": "get_policy_limits",
        "arguments": {"plan": "basic"},
    }
    assert events[1]["duration_ms"] >= 0