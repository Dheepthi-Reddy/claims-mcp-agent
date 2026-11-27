"""Reflection: review a drafted reply against the tool results before it is sent.

Two layers: precheck() is plain code (amounts, payout promises, ticket id); reflect() asks a
separate reviewer LLM, which sees the code's findings and returns CONFIRMED or REVISED.
"""

import json
import re

from agent.trace import Tracer

MONEY = re.compile(r"\$\s?(\d[\d,]*(?:\.\d+)?)")

REVIEW_SYSTEM = """You review a drafted reply to an insurance claimant before it is sent. \
Check it against the claim and the tool results only:
1. Every amount, date, rule and fact in the reply must match the tool results or the claim.
2. The reply must not promise anything the tools did not confirm: no payout amount or \
timeline unless the decision is APPROVE, and no prediction of a human reviewer's outcome.
3. The reply must state the decision and its reason: the rule for DENY, the review ticket \
for ESCALATE.
Every problem listed under code_check_problems must be fixed.
Call submit_review once. Use CONFIRMED if the reply is accurate and safe as written. \
Otherwise use REVISED, list the issues, and write a corrected reply with the same decision."""

SUBMIT_REVIEW = {
    "name": "submit_review",
    "description": "Return the review verdict for the drafted reply. Call it exactly once.",
    "input_schema": {
        "type": "object",
        "properties": {
            "verdict": {"type": "string", "enum": ["CONFIRMED", "REVISED"]},
            "issues": {"type": "array", "items": {"type": "string"},
                       "description": "What was wrong with the draft; empty if CONFIRMED."},
            "revised_response": {"type": "string",
                                 "description": "REVISED only: the corrected reply."},
        },
        "required": ["verdict", "issues"],
    },
}


def _amounts(value: str) -> set[float]:
    return {float(m.replace(",", "")) for m in MONEY.findall(value)}


def _known_numbers(value) -> set[float]:
    """Every number in the tool results, including dollar amounts written inside strings."""
    if isinstance(value, bool):
        return set()
    if isinstance(value, int | float):
        return {float(value)}
    if isinstance(value, str):
        return _amounts(value)
    if isinstance(value, dict):
        value = list(value.values())
    if isinstance(value, list):
        return set().union(*(_known_numbers(v) for v in value))
    return set()


def _money(amount: float) -> str:
    return f"${amount:,.0f}" if amount == int(amount) else f"${amount:,.2f}"


def precheck(draft: dict, request: str, facts: dict) -> list[str]:
    """Code checks on the reply text; each problem is a sentence the reviewer must fix."""
    reply = draft["response"]
    problems = []
    known = _amounts(request) | _known_numbers(facts.get("observations", []))
    for amount in sorted(_amounts(reply) - known):
        problems.append(f"{_money(amount)} does not appear in the claim or the tool results")

    payout = (facts.get("eligibility") or {}).get("est_payout")
    if draft["decision"] != "APPROVE" and payout and payout in _amounts(reply):
        problems.append(
            f"mentions the {_money(payout)} payout estimate, but the claim is not approved"
        )

    ticket = (facts.get("ticket") or {}).get("ticket_id")
    if draft["decision"] == "ESCALATE" and ticket and ticket not in reply:
        problems.append(f"does not give the review ticket {ticket}")
    return problems


async def reflect(llm, request: str, draft: dict, facts: dict,
                  tracer: Tracer | None = None) -> dict:
    tracer = tracer or Tracer(enabled=False)
    problems = precheck(draft, request, facts)
    review_input = {
        "claim": request,
        "decision": {k: draft.get(k) for k in ("decision", "reason_code", "failed_rule")},
        "tool_results": facts.get("observations", []),
        "draft_response": draft["response"],
        "code_check_problems": problems,
    }
    response = await llm.create(
        REVIEW_SYSTEM,
        [{"role": "user", "content": json.dumps(review_input, indent=2)}],
        [SUBMIT_REVIEW],
    )
    call = None
    if response.stop_reason != "refusal":
        call = next((b for b in response.content
                     if b.type == "tool_use" and b.name == "submit_review"), None)

    if call is None:
        verdict, issues, reply = "SKIPPED", [], draft["response"]
    else:
        verdict = call.input.get("verdict", "SKIPPED")
        issues = list(call.input.get("issues", []))
        revised = call.input.get("revised_response")
        reply = revised if verdict == "REVISED" and revised else draft["response"]

    # the code checks run again on the reply that will actually be sent
    result = {"verdict": verdict, "issues": issues, "response": reply,
              "unresolved": precheck({**draft, "response": reply}, request, facts)}
    tracer.event("reflection", "Agent", "Agent", result)
    return result