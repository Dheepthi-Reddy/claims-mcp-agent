import json
import subprocess
import sys
from pathlib import Path

import pytest

from agent.trace import Tracer, load_events, to_mermaid

ROOT = Path(__file__).resolve().parents[1]


def make(tmp_path, enabled=True):
    return Tracer(run_id="run-1", enabled=enabled, trace_dir=tmp_path)


# --- writing events --------------------------------------------------------
def test_disabled_tracer_writes_nothing(tmp_path):
    make(tmp_path, enabled=False).event("thought", "Agent", "Agent", "hmm")
    assert list(tmp_path.iterdir()) == []


def test_event_is_one_json_line_with_all_fields(tmp_path):
    tracer = make(tmp_path)
    tracer.event("tool_call", "Agent", "MCPClient", {"name": "get_policy_limits"}, 12.5)
    [line] = (tmp_path / "run-1.jsonl").read_text(encoding="utf-8").splitlines()
    event = json.loads(line)
    assert set(event) == {"ts", "run_id", "step", "kind", "actor", "target", "payload",
                          "duration_ms"}
    assert event["run_id"] == "run-1"
    assert event["kind"] == "tool_call"
    assert event["payload"] == {"name": "get_policy_limits"}
    assert event["duration_ms"] == 12.5


def test_events_append_and_step_increments(tmp_path):
    tracer = make(tmp_path)
    tracer.event("thought", "Agent", "Agent", "first")
    tracer.next_step()
    tracer.event("thought", "Agent", "Agent", "second")
    events = load_events(tmp_path / "run-1.jsonl")
    assert [e["step"] for e in events] == [0, 1]


def test_trace_env_var_enables_tracing(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACE", "1")
    Tracer(run_id="run-1", trace_dir=tmp_path).event("final", "Agent", "User", "APPROVE")
    assert (tmp_path / "run-1.jsonl").exists()


def test_tracing_is_off_by_default(tmp_path, monkeypatch):
    monkeypatch.delenv("TRACE", raising=False)
    assert Tracer(trace_dir=tmp_path).enabled is False


def test_run_id_is_generated_when_missing(tmp_path):
    assert Tracer(trace_dir=tmp_path).run_id


def test_unknown_kind_is_a_programming_error(tmp_path):
    with pytest.raises(ValueError, match="unknown trace kind"):
        make(tmp_path).event("vibes", "Agent", "Agent")


# --- console view ----------------------------------------------------------
def test_console_shows_react_labels(tmp_path, capsys):
    tracer = make(tmp_path)
    tracer.event("thought", "Agent", "Agent", "Need the plan first")
    tracer.event("tool_call", "Agent", "MCPClient", {"name": "get_policy_limits"})
    tracer.event("final", "Agent", "User", "APPROVE")
    out = capsys.readouterr().out
    assert "Thought: Need the plan first" in out
    assert 'Action: {"name": "get_policy_limits"}' in out
    assert "Final Answer: APPROVE" in out


def test_console_skips_plumbing_events(tmp_path, capsys):
    make(tmp_path).event("mcp_request", "MCPClient", "Server", {"method": "tools/call"})
    assert capsys.readouterr().out == ""


# --- mermaid ---------------------------------------------------------------
EVENTS = [
    {"kind": "llm_request", "actor": "Agent", "target": "LLM", "payload": "messages"},
    {"kind": "tool_call", "actor": "Agent", "target": "Server", "payload": {"plan": "basic"}},
    {"kind": "thought", "actor": "Agent", "target": "Agent", "payload": "line one\nline two"},
]


def test_mermaid_declares_participants_in_order_of_appearance():
    lines = to_mermaid(EVENTS).splitlines()
    assert lines[:4] == [
        "sequenceDiagram",
        "    participant Agent",
        "    participant LLM",
        "    participant Server",
    ]


def test_mermaid_draws_arrows_and_notes():
    diagram = to_mermaid(EVENTS)
    assert "    Agent->>LLM: llm_request messages" in diagram
    assert '    Agent->>Server: tool_call {"plan": "basic"}' in diagram
    assert "    Note over Agent: thought line one line two" in diagram


def test_mermaid_escapes_characters_that_break_diagrams():
    diagram = to_mermaid(
        [{"kind": "observation", "actor": "Server", "target": "Agent", "payload": "a;b#c"}]
    )
    assert "a,b c" in diagram


def test_mermaid_truncates_long_payloads():
    event = {"kind": "observation", "actor": "A", "target": "B", "payload": "x" * 500}
    diagram = to_mermaid([event])
    assert "x" * 80 + "..." in diagram
    assert "x" * 81 not in diagram


def test_trace_to_mermaid_script_end_to_end(tmp_path):
    tracer = make(tmp_path)
    tracer.event("tool_call", "Agent", "Server", {"plan": "basic"})
    out = tmp_path / "flow.md"
    subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "trace_to_mermaid.py"),
         str(tmp_path / "run-1.jsonl"), str(out)],
        check=True,
    )
    text = out.read_text(encoding="utf-8")
    assert text.startswith("```mermaid\nsequenceDiagram")
    assert text.endswith("```\n")