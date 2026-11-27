import functools
import json
import logging
import sys
import time

from mcp.server import MCPServer

from claims_mcp import tools

# stdout is the JSON-RPC channel over stdio, so every log line goes to stderr
logger = logging.getLogger("claims_mcp.server")
mcp = MCPServer("claims")

def logged(fn):
    """Log each tool call (name, arguments, result, duration) to stderr."""

    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        start = time.perf_counter()
        result = fn(*args, **kwargs)
        ms = (time.perf_counter() - start) * 1000
        logger.info("tools/call %s %s -> %s (%.1f ms)", fn.__name__, json.dumps(kwargs),
                    json.dumps(result), ms)
        return result

    return wrapper

@mcp.tool()
@logged
def get_policyholder_info(policy_id: str) -> dict:
    """Look up a policyholder by policy ID (e.g. "POL-1002").

    Returns name, plan (basic/standard/premium), status (active/lapsed), start_date,
    end_date (null if active) and prior_claims [{date, category, amount, status}].
    Use this FIRST for any claim, to learn the plan and claim history.
    Do not use it to decide eligibility; use check_claim_eligibility for that.
    On failure returns {"error", "code"}; code POLICY_NOT_FOUND means the ID does not exist.
    """
    return tools.get_policyholder_info(policy_id)

@mcp.tool()
@logged
def get_policy_limits(plan: str) -> dict:
    """Get the coverage rules for a plan: "basic", "standard" or "premium".

    Take the plan name from get_policyholder_info. Returns covered_categories,
    per_claim_limit, annual_limit, deductible (all USD), filing_window_days,
    waiting_period_days and auto_approve_ceiling.
    Use it to explain coverage or limits. Do not use it to decide eligibility yourself;
    check_claim_eligibility applies these rules together with the claim history.
    On failure returns {"error", "code"}; PLAN_NOT_FOUND means the plan name is unknown.
    """
    return tools.get_policy_limits(plan)

@mcp.tool()
@logged
def check_claim_eligibility(
    policy_id: str, category: str, amount: float, incident_date: str, today: str
) -> dict:
    """Apply every policy rule to one claim and return a deterministic verdict.

    category: theft, fire, water_damage or accidental_damage. amount: USD, > 0.
    incident_date and today: ISO dates (YYYY-MM-DD); pass the today you were given.
    Returns eligible, failed_rule (POLICY_INACTIVE, CATEGORY_NOT_COVERED,
    FILING_WINDOW_EXPIRED, WAITING_PERIOD, OVER_PER_CLAIM_LIMIT, OVER_ANNUAL_LIMIT or null),
    reason, est_payout, remaining_annual and flags (HIGH_VALUE, POSSIBLE_DUPLICATE).
    ALWAYS call this before deciding; never compute dates or limits yourself.
    Flags mean escalate even when eligible.
    On failure returns {"error", "code"} (INVALID_ARGUMENT, POLICY_NOT_FOUND).
    """
    return tools.check_claim_eligibility(policy_id, category, amount, incident_date, today)

@mcp.tool()
@logged
def flag_for_human_review(policy_id: str, claim_summary: str, reason_code: str) -> dict:
    """Send a claim to a human adjuster. Required for every ESCALATE decision.

    claim_summary: one or two sentences a human can act on (what, amount, date, why).
    reason_code: one of AMBIGUOUS_CLAIM, HIGH_VALUE, OVER_LIMIT, POSSIBLE_DUPLICATE,
    EXCEPTION_CLAIMED, DATA_MISSING. Use DATA_MISSING when the policy is not found
    or a tool failed. Call it once per claim, before submit_decision; when the policy
    is not found or the claim is ambiguous, call it without check_claim_eligibility.
    Do not use it for clear approvals or clear denials.
    Returns {"ticket_id", "status": "queued"}; on bad input {"error", "code"}.
    """
    return tools.flag_for_human_review(policy_id, claim_summary, reason_code)

def main() -> None:
    logging.basicConfig(stream=sys.stderr, level=logging.INFO,
                        format="[server] %(levelname)s %(message)s", force=True)
    mcp.run()

if __name__ == "__main__":
    main()