import json

import pytest

from agent.trace import Tracer, load_events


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