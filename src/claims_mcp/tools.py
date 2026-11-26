from datetime import UTC, date, datetime
from pathlib import Path

from claims_mcp import data_store


# reusable error function
def _error(code: str, message: str) -> dict:
    return {"error": message, "code": code}

# to retrieve information of one policy holder
def get_policyholder_info(policy_id: str, data_path: Path | None = None) -> dict:
    if not isinstance(policy_id, str) or not policy_id.strip():
        return _error("INVALID_ARGUMENT", "policy_id must be a non-empty string")

    normalized = policy_id.strip().upper()
    # load json anf find matching policy
    record = data_store.load_policyholders(data_path).get(normalized)
    if record is None:
        return _error("POLICY_NOT_FOUND", f"No policy with id {normalized}")

    return {"policy_id": normalized, **record}

# to retrieve the rules of one plan
def get_policy_limits(plan: str, data_path: Path | None = None) -> dict:
    if not isinstance(plan, str) or not plan.strip():
        return _error("INVALID_ARGUMENT", "plan must be a non-empty string")

    normalized = plan.strip().lower()
    limits = data_store.load_policies(data_path).get(normalized)
    if limits is None:
        return _error("PLAN_NOT_FOUND", f"No plan named {normalized}")

    return {"plan": normalized, **limits}

CATEGORIES = ("theft", "fire", "water_damage", "accidental_damage")
DUPLICATE_WINDOW_DAYS = 30


def _parse_date(value: str) -> date | None:
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        return None


def _decision(failed_rule: str | None, reason: str, payout: float, remaining: float,
              flags: list[str]) -> dict:
    return {
        "eligible": failed_rule is None,
        "failed_rule": failed_rule,
        "reason": reason,
        "est_payout": payout if failed_rule is None else 0,
        "remaining_annual": remaining,
        "flags": flags,
    }


# to apply every eligibility rule to one claim, deterministically
def check_claim_eligibility(
    policy_id: str,
    category: str,
    amount: float,
    incident_date: str,
    today: str,
    data_path: Path | None = None,
    policies_path: Path | None = None,
) -> dict:
    # 1. validate the input
    if category not in CATEGORIES:
        return _error("INVALID_ARGUMENT", f"category must be one of {', '.join(CATEGORIES)}")
    if isinstance(amount, bool) or not isinstance(amount, int | float) or amount <= 0:
        return _error("INVALID_ARGUMENT", "amount must be a positive number")
    incident, now = _parse_date(incident_date), _parse_date(today)
    if incident is None or now is None:
        return _error("INVALID_ARGUMENT", "dates must be ISO format YYYY-MM-DD")
    if incident > now:
        return _error("INVALID_ARGUMENT", "incident_date cannot be after today")

    # 2. load the policyholder and their plan (reuse the two tools)
    holder = get_policyholder_info(policy_id, data_path)
    if "error" in holder:
        return holder
    limits = get_policy_limits(holder["plan"], policies_path)
    if "error" in limits:
        return limits

    # 3. facts the rules need
    start = date.fromisoformat(holder["start_date"])
    end = date.fromisoformat(holder["end_date"]) if holder.get("end_date") else None
    prior = holder.get("prior_claims", [])
    used_this_year = sum(
        c["amount"] for c in prior
        if c["status"] != "denied" and date.fromisoformat(c["date"]).year == incident.year
    )
    remaining = limits["annual_limit"] - used_this_year

    # 4. flags (reported even when eligible)
    flags = []
    if amount > limits["auto_approve_ceiling"]:
        flags.append("HIGH_VALUE")
    if any(
        c["category"] == category
        and c["amount"] == amount
        and abs((date.fromisoformat(c["date"]) - incident).days) <= DUPLICATE_WINDOW_DAYS
        for c in prior
    ):
        flags.append("POSSIBLE_DUPLICATE")

    # 5. rules, in order; the first failure decides
    days_since_incident = (now - incident).days
    days_since_start = (incident - start).days
    if incident < start or (end is not None and incident > end):
        return _decision("POLICY_INACTIVE", "Policy was not active on the incident date",
                         0, remaining, flags)
    if category not in limits["covered_categories"]:
        return _decision("CATEGORY_NOT_COVERED",
                         f"{category} is not covered by the {limits['plan']} plan",
                         0, remaining, flags)
    if days_since_incident > limits["filing_window_days"]:
        return _decision("FILING_WINDOW_EXPIRED",
                         f"Filed {days_since_incident} days after the incident; "
                         f"window is {limits['filing_window_days']}",
                         0, remaining, flags)
    if days_since_start < limits["waiting_period_days"]:
        return _decision("WAITING_PERIOD",
                         f"Incident {days_since_start} days after policy start; "
                         f"waiting period is {limits['waiting_period_days']}",
                         0, remaining, flags)
    if amount > limits["per_claim_limit"]:
        return _decision("OVER_PER_CLAIM_LIMIT",
                         f"{amount:g} exceeds the per-claim limit of {limits['per_claim_limit']}",
                         0, remaining, flags)
    if amount > remaining:
        return _decision("OVER_ANNUAL_LIMIT",
                         f"{amount:g} exceeds the remaining annual limit of {remaining}",
                         0, remaining, flags)

    payout = max(0, amount - limits["deductible"])
    return _decision(None, "All eligibility rules passed", payout, remaining, flags)

REASON_CODES = (
    "AMBIGUOUS_CLAIM",
    "HIGH_VALUE",
    "OVER_LIMIT",
    "POSSIBLE_DUPLICATE",
    "EXCEPTION_CLAIMED",
    "DATA_MISSING",
)


# to queue a claim for a human adjuster; the only tool that writes
def flag_for_human_review(
    policy_id: str,
    claim_summary: str,
    reason_code: str,
    escalations_path: Path | None = None,
) -> dict:
    if not isinstance(policy_id, str) or not policy_id.strip():
        return _error("INVALID_ARGUMENT", "policy_id must be a non-empty string")
    if not isinstance(claim_summary, str) or not claim_summary.strip():
        return _error("INVALID_ARGUMENT", "claim_summary must be a non-empty string")
    code = reason_code.strip().upper() if isinstance(reason_code, str) else ""
    if code not in REASON_CODES:
        return _error("INVALID_ARGUMENT", f"reason_code must be one of {', '.join(REASON_CODES)}")

    existing = data_store.load_escalations(escalations_path)
    ticket_id = f"ESC-{len(existing) + 1:04d}"
    data_store.append_escalation(
        {
            "ticket_id": ticket_id,
            "policy_id": policy_id.strip().upper(),
            "claim_summary": claim_summary.strip(),
            "reason_code": code,
            "status": "queued",
            "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        },
        escalations_path,
    )
    return {"ticket_id": ticket_id, "status": "queued"}