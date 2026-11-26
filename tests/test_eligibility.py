import pytest

from claims_mcp.tools import check_claim_eligibility

TODAY = "2026-11-24"


def check(policy_id, category, amount, incident_date, today=TODAY):
    return check_claim_eligibility(policy_id, category, amount, incident_date, today)


#  happy path 
def test_clean_claim_is_eligible():
    assert check("POL-1002", "theft", 1200, "2026-11-10") == {
        "eligible": True,
        "failed_rule": None,
        "reason": "All eligibility rules passed",
        "est_payout": 700,
        "remaining_annual": 15000,
        "flags": [],
    }


#  R1 policy active on incident date 
def test_lapsed_policy_denied():
    result = check("POL-1005", "fire", 1000, "2026-10-15")
    assert result["eligible"] is False
    assert result["failed_rule"] == "POLICY_INACTIVE"
    assert result["est_payout"] == 0


def test_incident_before_lapse_is_still_covered():
    assert check("POL-1005", "fire", 1000, "2026-09-30")["eligible"] is True


#  R2 category covered 
def test_uncovered_category():
    assert check("POL-1001", "water_damage", 800, "2026-11-10")["failed_rule"] == (
        "CATEGORY_NOT_COVERED"
    )


#  R3 filing window (boundary: day 60 ok, day 61 fails) 
def test_filing_day_60_ok():
    assert check("POL-1002", "theft", 1000, "2026-09-25")["eligible"] is True


def test_filing_day_61_fails():
    assert check("POL-1002", "theft", 1000, "2026-09-24")["failed_rule"] == (
        "FILING_WINDOW_EXPIRED"
    )


#  R4 waiting period (POL-1006 starts 2026-11-10) 
def test_waiting_day_29_fails():
    result = check("POL-1006", "theft", 1000, "2026-12-09", today="2026-12-15")
    assert result["failed_rule"] == "WAITING_PERIOD"


def test_waiting_day_30_ok():
    assert check("POL-1006", "theft", 1000, "2026-12-10", today="2026-12-15")["eligible"]


#  R5 / R6 limits 
def test_over_per_claim_limit():
    assert check("POL-1001", "theft", 2500, "2026-11-10")["failed_rule"] == (
        "OVER_PER_CLAIM_LIMIT"
    )


def test_over_annual_limit():
    result = check("POL-1007", "fire", 4000, "2026-11-10")
    assert result["failed_rule"] == "OVER_ANNUAL_LIMIT"
    assert result["remaining_annual"] == 3000


def test_remaining_annual_allows_claim_that_fits():
    result = check("POL-1007", "fire", 2000, "2026-11-10")
    assert result["eligible"] is True
    assert result["remaining_annual"] == 3000


#  R7 / R8 flags (returned even when eligible) 
def test_high_value_flag():
    result = check("POL-1003", "theft", 4500, "2026-11-10")
    assert result["eligible"] is True
    assert result["flags"] == ["HIGH_VALUE"]


def test_exactly_ceiling_is_not_high_value():
    assert check("POL-1003", "theft", 3000, "2026-11-10")["flags"] == []


def test_possible_duplicate_flag():
    result = check("POL-1004", "theft", 900, "2026-11-20")
    assert result["eligible"] is True
    assert result["flags"] == ["POSSIBLE_DUPLICATE"]
    assert result["remaining_annual"] == 14100


def test_same_category_different_amount_is_not_duplicate():
    assert check("POL-1004", "theft", 950, "2026-11-20")["flags"] == []


#  R9 payout 
def test_payout_floor_zero():
    result = check("POL-1002", "theft", 300, "2026-11-10")
    assert result["eligible"] is True
    assert result["est_payout"] == 0


#  bad input is returned as data 
def test_unknown_policy_returns_error():
    assert check("POL-9999", "theft", 100, "2026-11-10")["code"] == "POLICY_NOT_FOUND"


@pytest.mark.parametrize(
    ("category", "amount", "incident_date", "today"),
    [
        ("flood", 100, "2026-11-10", TODAY),  # unknown category
        ("theft", 0, "2026-11-10", TODAY),  # amount must be > 0
        ("theft", "100", "2026-11-10", TODAY),  # amount must be a number
        ("theft", True, "2026-11-10", TODAY),  # bool is not an amount
        ("theft", 100, "10/11/2026", TODAY),  # not ISO date
        ("theft", 100, "2026-11-30", TODAY),  # incident in the future
        ("theft", 100, "2026-11-10", "yesterday"),  # bad today
    ],
)
def test_invalid_input_is_invalid_argument(category, amount, incident_date, today):
    assert check("POL-1002", category, amount, incident_date, today)["code"] == (
        "INVALID_ARGUMENT"
    )


def test_plan_missing_from_policies_returns_error(tmp_path):
    policies = tmp_path / "policies.json"
    policies.write_text("{}", encoding="utf-8")
    result = check_claim_eligibility(
        "POL-1002", "theft", 100, "2026-11-10", TODAY, policies_path=policies
    )
    assert result["code"] == "PLAN_NOT_FOUND"
    