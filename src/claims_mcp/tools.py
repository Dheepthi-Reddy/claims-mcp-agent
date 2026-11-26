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