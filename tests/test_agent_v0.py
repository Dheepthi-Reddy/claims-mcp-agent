import json
from types import SimpleNamespace

from agent.agent_v0 import SYSTEM, run_once
from agent.llm import AnthropicLLM
from agent.mcp_client import ClaimsMCP
from agent.trace import Tracer, load_events
from claims_mcp.server import mcp as server


def text_block(text):
    return SimpleNamespace(type="text", text=text)


def tool_block(name, tool_input):
    return SimpleNamespace(type="tool_use", id="toolu_1", name=name, input=tool_input)


class FakeLLM:
    """Plays back a canned response and records what the agent sent."""

    model = "fake-model"

    def __init__(self, *content):
        self.response = SimpleNamespace(stop_reason="tool_use", content=list(content))
        self.calls = []

    async def create(self, system, messages, tools):
        self.calls.append({"system": system, "messages": messages, "tools": tools})
        return self.response


async def test_agent_calls_the_tool_the_llm_chose():
    llm = FakeLLM(
        text_block("Thought: I need the policyholder record first."),
        tool_block("get_policyholder_info", {"policy_id": "POL-1002"}),
    )
    async with ClaimsMCP(server) as mcp:
        result = await run_once("What plan is POL-1002 on?", llm, mcp)
    assert result["tool"] == "get_policyholder_info"
    assert result["input"] == {"policy_id": "POL-1002"}
    assert result["observation"]["plan"] == "standard"


async def test_llm_receives_request_system_prompt_and_all_tools():
    llm = FakeLLM(tool_block("get_policy_limits", {"plan": "basic"}))
    async with ClaimsMCP(server) as mcp:
        await run_once("What does basic cover?", llm, mcp)
    [call] = llm.calls
    assert call["system"] == SYSTEM
    assert call["messages"] == [{"role": "user", "content": "What does basic cover?"}]
    assert len(call["tools"]) == 4


async def test_no_tool_call_returns_the_text():
    llm = FakeLLM(text_block("I can answer without tools."))
    async with ClaimsMCP(server) as mcp:
        result = await run_once("Hello?", llm, mcp)
    assert result == {"tool": None, "input": None, "observation": None,
                      "text": "I can answer without tools."}


async def test_trace_shows_llm_then_tool_use_then_mcp_then_result(tmp_path):
    tracer = Tracer(run_id="run-1", enabled=True, trace_dir=tmp_path)
    llm = FakeLLM(
        text_block("Thought: look up the plan."),
        tool_block("get_policy_limits", {"plan": "basic"}),
    )
    async with ClaimsMCP(server, tracer) as mcp:
        await run_once("What does basic cover?", llm, mcp, tracer)
    kinds = [e["kind"] for e in load_events(tmp_path / "run-1.jsonl")]
    assert kinds == [
        "llm_request",
        "llm_response",
        "thought",
        "tool_call",
        "mcp_request",
        "mcp_response",
        "observation",
    ]


async def test_thought_label_is_not_doubled(tmp_path, capsys):
    tracer = Tracer(run_id="run-1", enabled=True, trace_dir=tmp_path)
    llm = FakeLLM(text_block("Thought: look up the plan."))
    async with ClaimsMCP(server, tracer) as mcp:
        await run_once("What does basic cover?", llm, mcp, tracer)
    assert "Thought: look up the plan." in capsys.readouterr().out
    assert "Thought: Thought:" not in (tmp_path / "run-1.jsonl").read_text(encoding="utf-8")


async def test_anthropic_llm_sends_a_valid_request():
    sent = {}

    async def create(**kwargs):
        sent.update(kwargs)
        return "response"

    fake_client = SimpleNamespace(messages=SimpleNamespace(create=create))
    llm = AnthropicLLM(model="claude-sonnet-5-5", client=fake_client)
    assert await llm.create("sys", [{"role": "user", "content": "hi"}], []) == "response"
    assert sent["model"] == "claude-sonnet-5-5"
    assert sent["system"] == "sys"
    # forced tool_choice and custom temperature are rejected by this model
    assert "tool_choice" not in sent
    assert "temperature" not in sent
    assert sent["thinking"] == {"type": "adaptive", "display": "summarized"}
    json.dumps(sent)  # the request must be plain JSON-serialisable data