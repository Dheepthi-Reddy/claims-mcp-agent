"""Code checks on the agent's decision. The LLM decides; these rules can veto."""

DENY_RULES = {"POLICY_INACTIVE", "CATEGORY_NOT_COVERED", "FILING_WINDOW_EXPIRED", "WAITING_PERIOD"}


def check_decision(decision: dict, facts: dict) -> list[str]:
    """Return the problems with a drafted decision; an empty list means it may go out."""
    kind = decision.get("decision")
    eligibility = facts.get("eligibility")
    ticket = facts.get("ticket")

    if kind == "APPROVE":
        if eligibility is None:
            return ["APPROVE requires a check_claim_eligibility result"]
        if not eligibility["eligible"]:
            return [f"APPROVE contradicts eligibility: failed_rule {eligibility['failed_rule']}"]
        if eligibility["flags"]:
            return [f"APPROVE is not allowed with flags {eligibility['flags']}; escalate"]
        return []

    if kind == "DENY":
        if eligibility is None:
            return ["DENY requires a check_claim_eligibility result"]
        if eligibility["eligible"]:
            return ["DENY contradicts eligibility: the claim is eligible"]
        rule = eligibility["failed_rule"]
        if rule not in DENY_RULES:
            return [f"{rule} must be escalated as OVER_LIMIT, not denied"]
        if decision.get("failed_rule") != rule:
            return [f"DENY must cite failed_rule {rule}, not {decision.get('failed_rule')}"]
        return []

    if kind == "ESCALATE":
        if ticket is None:
            return ["ESCALATE requires calling flag_for_human_review first"]
        if decision.get("reason_code") != ticket["reason_code"]:
            return [
                f"reason_code {decision.get('reason_code')} does not match "
                f"the ticket's {ticket['reason_code']}"
            ]
        return []

    return ["decision must be APPROVE, DENY or ESCALATE"]