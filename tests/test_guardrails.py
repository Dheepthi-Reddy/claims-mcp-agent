import pytest

from agent.guardrails import check_decision

ELIGIBLE = {"eligible": True, "failed_rule": None, "flags": []}
FLAGGED = {"eligible": True, "failed_rule": None, "flags": ["HIGH_VALUE"]}
LAPSED = {"eligible": False, "failed_rule": "POLICY_INACTIVE", "flags": []}
OVER_LIMIT = {"eligible": False, "failed_rule": "OVER_ANNUAL_LIMIT", "flags": []}
TICKET = {"ticket_id": "ESC-0001", "reason_code": "HIGH_VALUE"}


def facts(eligibility=None, ticket=None):
    return {"eligibility": eligibility, "ticket": ticket}


# --- APPROVE ---------------------------------------------------------------
def test_approve_eligible_claim_without_flags_passes():
    assert check_decision({"decision": "APPROVE"}, facts(ELIGIBLE)) == []


def test_approve_without_eligibility_check_is_blocked():
    assert check_decision({"decision": "APPROVE"}, facts()) == [
        "APPROVE requires a check_claim_eligibility result"
    ]


def test_approve_ineligible_claim_is_blocked():
    [problem] = check_decision({"decision": "APPROVE"}, facts(LAPSED))
    assert "POLICY_INACTIVE" in problem


def test_approve_with_flags_is_blocked():
    [problem] = check_decision({"decision": "APPROVE"}, facts(FLAGGED))
    assert "HIGH_VALUE" in problem


# --- DENY ------------------------------------------------------------------
def test_deny_citing_the_failed_rule_passes():
    decision = {"decision": "DENY", "failed_rule": "POLICY_INACTIVE"}
    assert check_decision(decision, facts(LAPSED)) == []


def test_deny_eligible_claim_is_blocked():
    decision = {"decision": "DENY", "failed_rule": "POLICY_INACTIVE"}
    assert check_decision(decision, facts(ELIGIBLE)) == [
        "DENY contradicts eligibility: the claim is eligible"
    ]


def test_deny_over_limit_must_escalate_instead():
    decision = {"decision": "DENY", "failed_rule": "OVER_ANNUAL_LIMIT"}
    [problem] = check_decision(decision, facts(OVER_LIMIT))
    assert "OVER_LIMIT" in problem


def test_deny_citing_the_wrong_rule_is_blocked():
    decision = {"decision": "DENY", "failed_rule": "WAITING_PERIOD"}
    assert check_decision(decision, facts(LAPSED)) == [
        "DENY must cite failed_rule POLICY_INACTIVE, not WAITING_PERIOD"
    ]


def test_deny_without_eligibility_check_is_blocked():
    assert check_decision({"decision": "DENY"}, facts()) == [
        "DENY requires a check_claim_eligibility result"
    ]


# --- ESCALATE --------------------------------------------------------------
def test_escalate_with_matching_ticket_passes():
    decision = {"decision": "ESCALATE", "reason_code": "HIGH_VALUE"}
    assert check_decision(decision, facts(FLAGGED, TICKET)) == []


def test_escalate_without_ticket_is_blocked():
    decision = {"decision": "ESCALATE", "reason_code": "HIGH_VALUE"}
    assert check_decision(decision, facts(FLAGGED)) == [
        "ESCALATE requires calling flag_for_human_review first"
    ]


def test_escalate_reason_must_match_the_ticket():
    decision = {"decision": "ESCALATE", "reason_code": "OVER_LIMIT"}
    assert check_decision(decision, facts(FLAGGED, TICKET)) == [
        "reason_code OVER_LIMIT does not match the ticket's HIGH_VALUE"
    ]


@pytest.mark.parametrize("value", ["MAYBE", None, "approve"])
def test_unknown_decision_is_blocked(value):
    assert check_decision({"decision": value}, facts(ELIGIBLE)) == [
        "decision must be APPROVE, DENY or ESCALATE"
    ]