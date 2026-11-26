import json

import pytest

from claims_mcp.tools import REASON_CODES, flag_for_human_review


@pytest.fixture
def queue(tmp_path):
    return tmp_path / "escalations.json"


def flag(queue, policy_id="POL-1003", summary="Theft of laptop, $4,500", reason="HIGH_VALUE"):
    return flag_for_human_review(policy_id, summary, reason, escalations_path=queue)


def test_returns_ticket_and_queued_status(queue):
    assert flag(queue) == {"ticket_id": "ESC-0001", "status": "queued"}


def test_writes_record_to_file(queue):
    flag(queue)
    [record] = json.loads(queue.read_text(encoding="utf-8"))
    assert record["ticket_id"] == "ESC-0001"
    assert record["policy_id"] == "POL-1003"
    assert record["claim_summary"] == "Theft of laptop, $4,500"
    assert record["reason_code"] == "HIGH_VALUE"
    assert record["status"] == "queued"
    assert "created_at" in record


def test_ticket_ids_increase_and_records_append(queue):
    flag(queue)
    second = flag(queue, policy_id="POL-1007", reason="OVER_LIMIT")
    assert second["ticket_id"] == "ESC-0002"
    assert len(json.loads(queue.read_text(encoding="utf-8"))) == 2


@pytest.mark.parametrize("reason", REASON_CODES)
def test_every_reason_code_is_accepted(queue, reason):
    assert flag(queue, reason=reason)["status"] == "queued"


def test_reason_code_is_case_insensitive(queue):
    flag(queue, reason=" high_value ")
    assert json.loads(queue.read_text(encoding="utf-8"))[0]["reason_code"] == "HIGH_VALUE"


def test_unknown_policy_can_still_escalate(queue):
    # DATA_MISSING exists exactly for "policy not found", so do not look it up
    assert flag(queue, policy_id="POL-9999", reason="DATA_MISSING")["status"] == "queued"


@pytest.mark.parametrize(
    ("policy_id", "summary", "reason"),
    [
        ("", "summary", "HIGH_VALUE"),
        ("POL-1003", "   ", "HIGH_VALUE"),
        ("POL-1003", "summary", "BECAUSE_I_SAID_SO"),
        ("POL-1003", "summary", None),
    ],
)
def test_invalid_input_writes_nothing(queue, policy_id, summary, reason):
    assert flag(queue, policy_id, summary, reason)["code"] == "INVALID_ARGUMENT"
    assert not queue.exists()