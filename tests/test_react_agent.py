import json

import pytest

from agent.llm import FakeLLM, refusal, text, thinking, tool_use
from agent.mcp_client import ClaimsMCP
from agent.react_agent import SUBMIT_DECISION, run
from agent.trace import Tracer, load_events
from claims_mcp import data_store
from claims_mcp.server import mcp as server

TODAY = "2026-11-24"


@pytest.fixture(autouse=True)
def queue(tmp_path, monkeypatch):
    # every test gets an empty escalation queue; the real escalations.json is never touched
    path = tmp_path / "escalations.json"
    monkeypatch.setattr(data_store, "ESCALATIONS_PATH", path)
    return path


async def run_agent(llm, tracer=None, request="claim", max_steps=10, reviewer=None):
    async with ClaimsMCP(server, tracer) as mcp:
        return await run(request, llm, mcp, tracer, today=TODAY, max_steps=max_steps,
                         reviewer=reviewer)


def lookup(policy_id):
    return [text("Thought: look up the policy."),
            tool_use("get_policyholder_info", policy_id=policy_id)]


def eligibility(policy_id, category, amount, incident_date):
    return [text("Thought: apply the policy rules."),
            tool_use("check_claim_eligibility", policy_id=policy_id, category=category,
                     amount=amount, incident_date=incident_date, today=TODAY)]


def submit(decision, **fields):
    return [tool_use("submit_decision", decision=decision, response="Dear claimant ...", **fields)]


# --- the three paths -------------------------------------------------------
async def test_clear_claim_is_approved():
    llm = FakeLLM(
        lookup("POL-1002"),
        eligibility("POL-1002", "theft", 1200, "2026-11-10"),
        submit("APPROVE"),
    )
    final = await run_agent(llm)
    assert final["decision"] == "APPROVE"
    assert final["steps"] == 3
    assert final["guardrail_retries"] == 0


async def test_lapsed_policy_is_denied_with_the_rule():
    llm = FakeLLM(
        lookup("POL-1005"),
        eligibility("POL-1005", "fire", 1000, "2026-10-15"),
        submit("DENY", failed_rule="POLICY_INACTIVE"),
    )
    final = await run_agent(llm)
    assert final["decision"] == "DENY"
    assert final["failed_rule"] == "POLICY_INACTIVE"


async def test_high_value_claim_is_escalated_with_a_ticket(queue):
    llm = FakeLLM(
        lookup("POL-1003"),
        eligibility("POL-1003", "theft", 4500, "2026-11-10"),
        [tool_use("flag_for_human_review", policy_id="POL-1003",
                  claim_summary="Theft, $4,500", reason_code="HIGH_VALUE")],
        submit("ESCALATE", reason_code="HIGH_VALUE"),
    )
    final = await run_agent(llm)
    assert final["decision"] == "ESCALATE"
    assert final["reason_code"] == "HIGH_VALUE"
    assert final["ticket_id"] == "ESC-0001"
    [record] = json.loads(queue.read_text(encoding="utf-8"))
    assert record["reason_code"] == "HIGH_VALUE"


async def test_unknown_policy_is_escalated_as_data_missing():
    llm = FakeLLM(
        lookup("POL-9999"),  # returns POLICY_NOT_FOUND as data
        [tool_use("flag_for_human_review", policy_id="POL-9999",
                  claim_summary="Policy not found", reason_code="DATA_MISSING")],
        submit("ESCALATE", reason_code="DATA_MISSING"),
    )
    final = await run_agent(llm)
    assert (final["decision"], final["reason_code"]) == ("ESCALATE", "DATA_MISSING")


# --- the guardrail ---------------------------------------------------------
async def test_guardrail_rejects_approval_of_flagged_claim_and_agent_recovers():
    llm = FakeLLM(
        lookup("POL-1003"),
        eligibility("POL-1003", "theft", 4500, "2026-11-10"),
        submit("APPROVE"),  # wrong: HIGH_VALUE flag
        [tool_use("flag_for_human_review", policy_id="POL-1003",
                  claim_summary="Theft, $4,500", reason_code="HIGH_VALUE")],
        submit("ESCALATE", reason_code="HIGH_VALUE"),
    )
    final = await run_agent(llm)
    assert final["decision"] == "ESCALATE"
    assert final["guardrail_retries"] == 1
    rejection = llm.calls[3]["messages"][-1]["content"][0]
    assert rejection["is_error"] is True
    assert "HIGH_VALUE" in rejection["content"]


async def test_out_of_steps_escalates_as_data_missing(queue):
    llm = FakeLLM(lookup("POL-1002"), lookup("POL-1002"))
    final = await run_agent(llm, max_steps=2)
    assert final["decision"] == "ESCALATE"
    assert final["reason_code"] == "DATA_MISSING"
    assert final["ticket_id"] == "ESC-0001"
    assert json.loads(queue.read_text(encoding="utf-8"))[0]["policy_id"] == "POL-1002"


async def test_refusal_is_not_continued_and_goes_to_a_human(tmp_path, queue):
    tracer = Tracer(run_id="run-1", enabled=True, trace_dir=tmp_path)
    partial = tool_use("submit_decision", decision="ES")  # cut off by the refusal
    llm = FakeLLM(lookup("POL-1003"), [refusal("general_harms"), partial])
    final = await run_agent(llm, tracer)
    assert (final["decision"], final["reason_code"]) == ("ESCALATE", "DATA_MISSING")
    assert final["steps"] == 2
    kinds = [e["kind"] for e in load_events(tmp_path / "run-1.jsonl")]
    assert "draft" not in kinds  # the partial submit_decision was never used
    record = json.loads(queue.read_text(encoding="utf-8"))[0]
    assert "general_harms" in record["claim_summary"]


# --- reflection --------------------------------------------------------------
async def test_reflection_revises_the_reply_before_it_is_sent(tmp_path):
    tracer = Tracer(run_id="run-1", enabled=True, trace_dir=tmp_path)
    llm = FakeLLM(
        lookup("POL-1003"),
        eligibility("POL-1003", "theft", 4500, "2026-11-10"),
        [tool_use("flag_for_human_review", policy_id="POL-1003",
                  claim_summary="Theft, $4,500", reason_code="HIGH_VALUE")],
        [tool_use("submit_decision", decision="ESCALATE", reason_code="HIGH_VALUE",
                  response="Queued for review as ESC-0001. You will be paid $4,250.")],
    )
    fixed = "Your claim is queued for review by a human adjuster as ticket ESC-0001."
    reviewer = FakeLLM([tool_use("submit_review", verdict="REVISED",
                                 issues=["Promised a payout before review."],
                                 revised_response=fixed)])
    final = await run_agent(llm, tracer, reviewer=reviewer)
    assert final["reflection"] == "REVISED"
    assert final["response"] == fixed
    assert final["draft_response"].endswith("You will be paid $4,250.")
    kinds = [e["kind"] for e in load_events(tmp_path / "run-1.jsonl")]
    assert kinds[-4:] == ["draft", "guardrail", "reflection", "final"]


async def test_without_a_reviewer_the_draft_goes_out_unreviewed():
    llm = FakeLLM(eligibility("POL-1002", "theft", 1200, "2026-11-10"), submit("APPROVE"))
    final = await run_agent(llm)
    assert final["reflection"] is None
    assert final["response"] == final["draft_response"]


# --- loop mechanics --------------------------------------------------------
async def test_today_is_injected_not_taken_from_the_llm(tmp_path):
    tracer = Tracer(run_id="run-1", enabled=True, trace_dir=tmp_path)
    wrong_today = [tool_use("check_claim_eligibility", policy_id="POL-1002", category="theft",
                            amount=1200, incident_date="2026-11-10", today="2030-01-01")]
    llm = FakeLLM(wrong_today, submit("APPROVE"))
    final = await run_agent(llm, tracer)
    assert final["decision"] == "APPROVE"  # with 2030 it would be FILING_WINDOW_EXPIRED
    calls = [e for e in load_events(tmp_path / "run-1.jsonl") if e["kind"] == "mcp_request"]
    assert calls[0]["payload"]["arguments"]["today"] == TODAY

async def test_thinking_summary_becomes_the_thought(tmp_path):
    tracer = Tracer(run_id="run-1", enabled=True, trace_dir=tmp_path)
    turn = [thinking("The plan decides coverage, so look it up."),
            tool_use("get_policyholder_info", policy_id="POL-1002")]
    llm = FakeLLM(turn, eligibility("POL-1002", "theft", 1200, "2026-11-10"), submit("APPROVE"))
    await run_agent(llm, tracer)
    thoughts = [e["payload"] for e in load_events(tmp_path / "run-1.jsonl")
                if e["kind"] == "thought"]
    assert thoughts[0] == "The plan decides coverage, so look it up."


async def test_reply_without_tool_call_gets_a_nudge():
    llm = FakeLLM(
        [text("I think this is fine.")],
        eligibility("POL-1002", "theft", 1200, "2026-11-10"),
        submit("APPROVE"),
    )
    final = await run_agent(llm)
    assert final["decision"] == "APPROVE"
    assert "submit_decision" in llm.calls[1]["messages"][-1]["content"]


async def test_every_tool_call_in_a_turn_gets_a_result():
    both = [tool_use("get_policyholder_info", policy_id="POL-1002"),
            tool_use("get_policy_limits", plan="standard")]
    llm = FakeLLM(both, eligibility("POL-1002", "theft", 1200, "2026-11-10"), submit("APPROVE"))
    await run_agent(llm)
    results = llm.calls[1]["messages"][-1]["content"]
    assert [r["tool_use_id"] for r in results] == [b.id for b in both]


async def test_history_is_append_only():
    first = lookup("POL-1002")
    llm = FakeLLM(first, eligibility("POL-1002", "theft", 1200, "2026-11-10"), submit("APPROVE"))
    await run_agent(llm)
    assert llm.calls[1]["messages"][1] == {"role": "assistant", "content": first}
    assert llm.calls[2]["messages"][:3] == llm.calls[1]["messages"]


async def test_llm_gets_mcp_tools_plus_submit_decision_and_today():
    llm = FakeLLM(eligibility("POL-1002", "theft", 1200, "2026-11-10"), submit("APPROVE"))
    await run_agent(llm, request="POL-1002 laptop stolen")
    first = llm.calls[0]
    assert [t["name"] for t in first["tools"]][-1] == "submit_decision"
    assert first["tools"][-1] == SUBMIT_DECISION
    assert len(first["tools"]) == 5
    assert first["messages"][0]["content"].startswith(f"Today's date is {TODAY}.")


async def test_trace_shows_the_react_cycle(tmp_path):
    tracer = Tracer(run_id="run-1", enabled=True, trace_dir=tmp_path)
    llm = FakeLLM(eligibility("POL-1002", "theft", 1200, "2026-11-10"), submit("APPROVE"))
    await run_agent(llm, tracer)
    kinds = [e["kind"] for e in load_events(tmp_path / "run-1.jsonl")]
    assert kinds == [
        "llm_request", "llm_response", "thought", "tool_call", "mcp_request", "mcp_response",
        "observation",
        "llm_request", "llm_response", "draft", "guardrail", "final",
    ]


async def test_fake_llm_fails_loudly_when_script_runs_out():
    with pytest.raises(AssertionError, match="ran out"):
        await FakeLLM().create("s", [], [])