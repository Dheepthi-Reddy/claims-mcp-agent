import pytest

from claims_mcp.tools import get_policy_limits, get_policyholder_info


# to check if the application can retrieve an existing policyholder information 
def test_policyholder_found_returns_record():
    info = get_policyholder_info("POL-1002")
    assert info["policy_id"] == "POL-1002"
    assert info["plan"] == "standard"
    assert info["status"] == "active"
    assert info["start_date"] == "2025-01-15"
    assert info["prior_claims"] == []

# to check if we can retrieve previous claims data
def test_policyholder_includes_prior_claims():
    info = get_policyholder_info("POL-1004")
    assert info["prior_claims"] == [
        {"date": "2026-11-08", "category": "theft", "amount": 900, "status": "paid"}
    ]

# to check if we can retrieve end date on lapsed policy
def test_lapsed_policy_has_end_date():
    info = get_policyholder_info("POL-1005")
    assert info["end_date"] == "2026-09-30"

# test if the application automatically noramlizess policy ID before searching
def test_policy_id_is_normalized():
    assert get_policyholder_info("  pol-1001 ")["policy_id"] == "POL-1001"

# searching for a policy that does not exist
def test_unknown_policy_returns_error_not_exception():
    assert get_policyholder_info("POL-9999") == {
        "error": "No policy with id POL-9999",
        "code": "POLICY_NOT_FOUND",
    }

# checks if the application rejects empty or whitespace-only policy ID
def test_empty_policy_id_is_invalid_argument():
    assert get_policyholder_info("   ")["code"] == "INVALID_ARGUMENT"

# checking each insurance plan has correct coverage limits
@pytest.mark.parametrize(
    ("plan", "covered", "per_claim", "annual", "deductible"),
    [
        ("basic", ["theft", "fire"], 2000, 5000, 250),
        ("standard", ["theft", "fire", "water_damage"], 5000, 15000, 500),
        ("premium", ["theft", "fire", "water_damage", "accidental_damage"], 10000, 30000, 250),
    ],
)
def test_policy_limits_per_plan(plan, covered, per_claim, annual, deductible):
    limits = get_policy_limits(plan)
    assert limits["plan"] == plan
    assert limits["covered_categories"] == covered
    assert limits["per_claim_limit"] == per_claim
    assert limits["annual_limit"] == annual
    assert limits["deductible"] == deductible

# checks all three insurance plans share the same general claim processing rules
@pytest.mark.parametrize("plan", ["basic", "standard", "premium"])
def test_all_plans_share_window_waiting_and_ceiling(plan):
    limits = get_policy_limits(plan)
    assert limits["filing_window_days"] == 60
    assert limits["waiting_period_days"] == 30
    assert limits["auto_approve_ceiling"] == 3000

def test_plan_name_is_case_insensitive():
    assert get_policy_limits("  Premium ")["plan"] == "premium"


def test_unknown_plan_returns_error():
    assert get_policy_limits("gold") == {
        "error": "No plan named gold",
        "code": "PLAN_NOT_FOUND",
    }

def test_empty_plan_is_invalid_argument():
    assert get_policy_limits("")["code"] == "INVALID_ARGUMENT"
