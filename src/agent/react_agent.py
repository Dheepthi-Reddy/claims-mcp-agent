"""ReAct agent: Thought -> Action -> Observation, repeated until submit_decision passes."""

import asyncio
import json
import sys
import time

from agent import config
from agent.guardrails import check_decision
from agent.llm import AnthropicLLM
from agent.mcp_client import ClaimsMCP
from agent.reflection import reflect
from agent.trace import Tracer

MAX_STEPS = 10

SYSTEM = """You are a claims assistant for an insurance company. You investigate one claim \
and decide APPROVE, DENY or ESCALATE, using only the tools.

How to work:
- Before each tool call, say in one short line what you are about to do.
- Call get_policyholder_info first. Then take category, amount (USD) and incident_date from \
the message and call check_claim_eligibility. Never compute dates, limits or payouts yourself.

Decide with the first rule that fits:
1. Policy not found, or a tool returned an error: ESCALATE, DATA_MISSING.
2. Category, amount or incident date is unclear, or the message describes several incidents: \
ESCALATE, AMBIGUOUS_CLAIM. Do not guess the missing values.
3. failed_rule is POLICY_INACTIVE, CATEGORY_NOT_COVERED, FILING_WINDOW_EXPIRED or \
WAITING_PERIOD: if the claimant gives a reason for an exception, ESCALATE, EXCEPTION_CLAIMED; \
otherwise DENY and cite failed_rule.
4. failed_rule is OVER_PER_CLAIM_LIMIT or OVER_ANNUAL_LIMIT: ESCALATE, OVER_LIMIT.
5. flags contains POSSIBLE_DUPLICATE: ESCALATE, POSSIBLE_DUPLICATE. Else if flags contains \
HIGH_VALUE: ESCALATE, HIGH_VALUE.
6. Otherwise: APPROVE.

To ESCALATE, call flag_for_human_review with that reason_code before submitting.
Finish by calling submit_decision exactly once. Its response field is the message to the \
claimant: state the decision and the reason, quote amounts and rules only from tool results, \
and promise nothing the tools did not confirm."""

SUBMIT_DECISION = {
    "name": "submit_decision",
    "description": (
        "Submit the final decision for this claim. Call it exactly once, as your last action: "
        "after check_claim_eligibility for APPROVE or DENY, and after flag_for_human_review "
        "for ESCALATE."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "decision": {"type": "string", "enum": ["APPROVE", "DENY", "ESCALATE"]},
            "reason_code": {
                "type": "string",
                "description": "ESCALATE only: the reason_code sent to flag_for_human_review.",
            },
            "failed_rule": {
                "type": "string",
                "description": "DENY only: the failed_rule from check_claim_eligibility.",
            },
            "response": {"type": "string", "description": "The message to the claimant."},
        },
        "required": ["decision", "response"],
    },
}


# remembers what the tools actually returned
def _record_facts(facts: dict, name: str, arguments: dict, result: dict) -> None:
    """Remember what the tools said, so the guardrail checks facts rather than the LLM's word."""
    facts.setdefault("observations", []).append(result)
    if "policy_id" in arguments:
        facts["policy_id"] = arguments["policy_id"]
    if "error" in result:
        return
    if name == "check_claim_eligibility":
        facts["eligibility"] = result
    elif name == "flag_for_human_review":
        facts["ticket"] = {"ticket_id": result["ticket_id"],
                           "reason_code": str(arguments.get("reason_code", "")).upper()}


# hands the claim to a human when the agent can't decide
async def _fallback(request: str, why: str, facts: dict, mcp: ClaimsMCP, tracer: Tracer) -> dict:
    """No accepted decision (out of steps, or the model declined): hand it to a human."""
    arguments = {
        "policy_id": facts.get("policy_id") or "UNKNOWN",
        "claim_summary": f"Agent could not decide: {why}. Request: {request}",
        "reason_code": "DATA_MISSING",
    }
    tracer.event("tool_call", "Agent", "MCPClient",
                 {"name": "flag_for_human_review", "input": arguments})
    result = json.loads(await mcp.call("flag_for_human_review", arguments))
    tracer.event("observation", "MCPClient", "Agent", result)
    return {
        "decision": "ESCALATE",
        "reason_code": "DATA_MISSING",
        "failed_rule": None,
        "response": "Your claim has been passed to a human reviewer, who will contact you.",
        "ticket_id": result.get("ticket_id"),
        "reflection": None,
    }


# the ReAct loop
async def run(request: str, llm, mcp: ClaimsMCP, tracer: Tracer | None = None,
              today: str = config.TODAY, max_steps: int = MAX_STEPS, reviewer=None) -> dict:
    tracer = tracer or Tracer(enabled=False)
    tools = await mcp.anthropic_tools() + [SUBMIT_DECISION]
    messages = [{"role": "user", "content": f"Today's date is {today}.\n\nClaim: {request}"}]
    facts: dict = {}
    retries = 0

    for step in range(1, max_steps + 1):
        tracer.next_step()
        tracer.event("llm_request", "Agent", "LLM", {"model": llm.model, "step": step})
        start = time.perf_counter()
        # THOUGHT: ask Claude what to do next
        response = await llm.create(SYSTEM, messages, tools)
        category = getattr(response.stop_details, "category", None)
        tracer.event("llm_response", "LLM", "Agent",
                     {"stop_reason": response.stop_reason, "refusal_category": category},
                     (time.perf_counter() - start) * 1000)
        if response.stop_reason == "refusal":
            # a declined turn is not continued and its (possibly partial) content is not used
            why = f"the model declined at step {step} (category: {category})"
            tracer.event("guardrail", "Agent", "Agent", why)
            final = await _fallback(request, why, facts, mcp, tracer)
            final.update(steps=step, guardrail_retries=retries)
            tracer.event("final", "Agent", "User", final)
            return final
        # append the assistant turn unchanged: the history must stay append-only
        messages.append({"role": "assistant", "content": response.content})

        notes = [b.thinking for b in response.content if b.type == "thinking"]
        notes += [b.text for b in response.content if b.type == "text"]
        thought = " ".join(n.strip() for n in notes if n.strip()).removeprefix("Thought:").strip()
        if thought:
            tracer.event("thought", "Agent", "Agent", thought)

        calls = [b for b in response.content if b.type == "tool_use"]
        if not calls:
            messages.append({"role": "user",
                             "content": "Finish by calling submit_decision exactly once."})
            continue

        results = []
        for call in calls:
            if call.name == "submit_decision":
                continue  # judged after the other tools in this turn have run
            arguments = dict(call.input)
            if call.name == "check_claim_eligibility":
                arguments["today"] = today  # injected by code, never trusted from the LLM
            tracer.event("tool_call", "Agent", "MCPClient", {"name": call.name, "input": arguments})
            # ACTION → OBSERVATION through the MCP server
            observation = await mcp.call(call.name, arguments)
            tracer.event("observation", "MCPClient", "Agent", observation)
            _record_facts(facts, call.name, arguments, json.loads(observation))
            results.append({"type": "tool_result", "tool_use_id": call.id, "content": observation})

        submit = next((c for c in calls if c.name == "submit_decision"), None)
        if submit is not None:
            draft = dict(submit.input)
            tracer.event("draft", "Agent", "Agent", draft)
            # GUARDRAIL: does the decision match the facts?
            problems = check_decision(draft, facts)
            tracer.event("guardrail", "Agent", "Agent", problems or "passed")
            if not problems:
                # the decision is valid; reflection now checks the wording of the reply
                reply, verdict = draft["response"], None
                if reviewer is not None:
                    # REFLECTION: is the wording safe?
                    review = await reflect(reviewer, request, draft, facts, tracer)
                    reply, verdict = review["response"], review["verdict"]
                final = {
                    "decision": draft["decision"],
                    "reason_code": draft.get("reason_code"),
                    "failed_rule": draft.get("failed_rule"),
                    "response": reply,
                    "ticket_id": (facts.get("ticket") or {}).get("ticket_id"),
                    "steps": step,
                    "guardrail_retries": retries,
                    "reflection": verdict,
                    "draft_response": draft["response"],
                }
                tracer.event("final", "Agent", "User", final)
                return final
            retries += 1
            results.append({"type": "tool_result", "tool_use_id": submit.id, "is_error": True,
                            "content": "Guardrail rejected this decision: " + "; ".join(problems)})

        messages.append({"role": "user", "content": results})

    why = f"no accepted decision in {max_steps} steps"
    final = await _fallback(request, why, facts, mcp, tracer)
    final.update(steps=max_steps, guardrail_retries=retries)
    tracer.event("final", "Agent", "User", final)
    return final


async def main() -> None:
    if len(sys.argv) != 2:
        sys.exit('Usage: uv run python -m agent.react_agent "<claim message with policy id>"')
    tracer = Tracer()
    async with ClaimsMCP(tracer=tracer) as mcp:
        llm = AnthropicLLM()
        final = await run(sys.argv[1], llm, mcp, tracer, reviewer=llm)
    print(json.dumps(final, indent=2))
    if tracer.enabled:
        print(f"trace: {tracer.path}")


if __name__ == "__main__":
    asyncio.run(main())