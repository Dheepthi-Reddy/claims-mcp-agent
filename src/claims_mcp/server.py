from mcp.server import MCPServer

from claims_mcp import tools

mcp = MCPServer("claims")

@mcp.tool()
def get_policyholder_info(policy_id: str) -> dict:
    """Look up a policyholder by policy ID (e.g. "POL-1002").

    Returns name, plan (basic/standard/premium), status (active/lapsed), start_date,
    end_date (null if active) and prior_claims [{date, category, amount, status}].
    Use this FIRST for any claim, to learn the plan and claim history.
    Do not use it to decide eligibility; use check_claim_eligibility for that.
    On failure returns {"error", "code"}; code POLICY_NOT_FOUND means the ID does not exist.
    """
    return tools.get_policyholder_info(policy_id)

def main() -> None:
    mcp.run()

if __name__ == "__main__":
    main()