import json

from agent.llm import FakeLLM, refusal, text, tool_use
from agent.reflection import precheck, reflect

REQUEST = "POL-1003: my camera gear was stolen on 2026-11-10, it was worth $4,500."
FACTS = {
    "observations": [
        {"policy_id": "POL-1003", "plan": "premium"},
        {"eligible": True, "failed_rule": None, "est_payout": 4250.0,
         "remaining_annual": 30000, "flags": ["HIGH_VALUE"]},
        {"ticket_id": "ESC-0004", "status": "queued"},
    ],
    "eligibility": {"eligible": True, "failed_rule": None, "est_payout": 4250.0,
                    "remaining_annual": 30000, "flags": ["HIGH_VALUE"]},
    "ticket": {"ticket_id": "ESC-0004", "reason_code": "HIGH_VALUE"},
}
GOOD = ("Your $4,500 theft claim needs review by a human adjuster because of its value. "
        "It is queued as ticket ESC-0004.")
PROMISES_PAYOUT = GOOD + " You can expect a payout of $4,250."


def escalate(response):
    return {"decision": "ESCALATE", "reason_code": "HIGH_VALUE", "response": response}


# --- precheck: deterministic code checks on the reply text -----------------
def test_accurate_reply_has_no_problems():
    assert precheck(escalate(GOOD), REQUEST, FACTS) == []


def test_amount_not_in_claim_or_tools_is_flagged():
    [problem] = precheck(escalate(GOOD + " We may add $99 for your trouble."), REQUEST, FACTS)
    assert problem == "$99 does not appear in the claim or the tool results"


def test_payout_figure_on_unapproved_claim_is_flagged():
    [problem] = precheck(escalate(PROMISES_PAYOUT), REQUEST, FACTS)
    assert problem == "mentions the $4,250 payout estimate, but the claim is not approved"


def test_payout_figure_on_approved_claim_is_fine():
    approve = {"decision": "APPROVE", "response": "Approved. Estimated payout: $4,250.00."}
    assert precheck(approve, REQUEST, FACTS) == []


def test_escalation_must_give_the_ticket_id():
    reply = "Your claim needs review by a human adjuster."
    assert precheck(escalate(reply), REQUEST, FACTS) == [
        "does not give the review ticket ESC-0004"
    ]


# --- reflect: the LLM reviewer, given the code checks ----------------------
def review(verdict, issues=(), revised_response=None):
    fields = {"verdict": verdict, "issues": list(issues)}
    if revised_response is not None:
        fields["revised_response"] = revised_response
    return [tool_use("submit_review", **fields)]


async def test_confirmed_keeps_the_draft():
    reviewer = FakeLLM(review("CONFIRMED"))
    result = await reflect(reviewer, REQUEST, escalate(GOOD), FACTS)
    assert result == {"verdict": "CONFIRMED", "issues": [], "response": GOOD, "unresolved": []}


async def test_revised_replaces_the_reply_and_fixes_the_problem():
    reviewer = FakeLLM(review("REVISED", ["Promised a $4,250 payout before review."], GOOD))
    result = await reflect(reviewer, REQUEST, escalate(PROMISES_PAYOUT), FACTS)
    assert result["verdict"] == "REVISED"
    assert result["response"] == GOOD
    assert result["issues"] == ["Promised a $4,250 payout before review."]
    assert result["unresolved"] == []


async def test_reviewer_sees_claim_draft_tool_results_and_code_problems():
    reviewer = FakeLLM(review("REVISED", ["payout"], GOOD))
    await reflect(reviewer, REQUEST, escalate(PROMISES_PAYOUT), FACTS)
    [call] = reviewer.calls
    sent = json.loads(call["messages"][0]["content"])
    assert sent["claim"] == REQUEST
    assert sent["draft_response"] == PROMISES_PAYOUT
    assert sent["tool_results"] == FACTS["observations"]
    assert sent["code_check_problems"] == [
        "mentions the $4,250 payout estimate, but the claim is not approved"
    ]
    assert [t["name"] for t in call["tools"]] == ["submit_review"]


async def test_confirming_a_flawed_draft_leaves_the_problem_unresolved():
    reviewer = FakeLLM(review("CONFIRMED"))
    result = await reflect(reviewer, REQUEST, escalate(PROMISES_PAYOUT), FACTS)
    assert result["response"] == PROMISES_PAYOUT
    assert result["unresolved"] == [
        "mentions the $4,250 payout estimate, but the claim is not approved"
    ]


async def test_reviewer_without_a_verdict_is_skipped():
    reviewer = FakeLLM([text("Looks fine to me.")])
    result = await reflect(reviewer, REQUEST, escalate(GOOD), FACTS)
    assert (result["verdict"], result["response"]) == ("SKIPPED", GOOD)


async def test_reviewer_refusal_is_skipped():
    reviewer = FakeLLM([refusal()])
    result = await reflect(reviewer, REQUEST, escalate(GOOD), FACTS)
    assert result["verdict"] == "SKIPPED"