from claims_mcp.tools import get_policyholder_info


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