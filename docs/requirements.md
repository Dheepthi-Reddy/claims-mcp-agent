# Requirements: Insurance Claims Agent

## Input
A claimant message + `policy_id`. The agent extracts `category`, `amount` (USD) and
`incident_date`. "Today" is injected (demo: `2026-11-24`). **Never call `date.today()`
in business logic.**

## Categories
`theft`, `fire`, `water_damage`, `accidental_damage`.

## Plans (`data/policies.json`)

| Plan | Covered | Per-claim limit | Annual limit | Deductible |
|---|---|---|---|---|
| basic | theft, fire | 2,000 | 5,000 | 250 |
| standard | theft, fire, water_damage | 5,000 | 15,000 | 500 |
| premium | theft, fire, water_damage, accidental_damage | 10,000 | 30,000 | 250 |

All plans: filing window 60 days from the incident; 30-day waiting period after policy
start; auto-approve ceiling $3,000.

## Tools

| Lab tool | This repo | Returns |
|---|---|---|
| get_employee_info | `get_policyholder_info(policy_id)` | name, plan, status, start_date, end_date?, prior claims `[{date, category, amount, status}]` |
| get_policy_limits | `get_policy_limits(plan)` | covered categories, limits, deductible, window, waiting period, auto-approve ceiling |
| check_request_eligibility | `check_claim_eligibility(policy_id, category, amount, incident_date, today)` | `{eligible, failed_rule?, est_payout, remaining_annual, flags: [...]}` |
| flag_for_human_review | `flag_for_human_review(policy_id, claim_summary, reason_code)` | `{ticket_id, status: "queued"}`; writes to `escalations.json` |

## Eligibility (deterministic; all must pass)
- Policy active on the incident date
- Category covered
- Filed ≤ 60 days after the incident
- Incident ≥ 30 days after policy start
- Amount ≤ per-claim limit and ≤ remaining annual limit

`est_payout = amount − deductible` (floor 0).

**Deterministic flags** (returned even when eligible):
- `HIGH_VALUE`: amount > 3,000
- `POSSIBLE_DUPLICATE`: a prior claim with the same category and amount within 30 days

## Decisions
- **APPROVE**: eligible, no flags, no agent-detected ambiguity.
- **DENY**: ineligible (lapsed, uncovered, late, waiting period) and no exception claimed. Cite the rule.
- **ESCALATE** (must call `flag_for_human_review`) with a reason code:
  - `AMBIGUOUS_CLAIM` (agent judgment): category or amount unclear, or several categories in one message
  - `HIGH_VALUE` (from flags)
  - `OVER_LIMIT` (amount above the per-claim or remaining annual limit)
  - `POSSIBLE_DUPLICATE` (from flags)
  - `EXCEPTION_CLAIMED` (agent judgment): a deny rule applies, but the claimant gives an exception reason
  - `DATA_MISSING`: policy not found, a tool error, or max steps reached

## Mock data (`data/policyholders.json`, fixed dates)
- `POL-1001` basic, active since 2025-03-01
- `POL-1002` standard, active since 2025-01-15
- `POL-1003` premium, active since 2024-06-01
- `POL-1004` standard, active since 2025-05-01, prior theft claim for $900 on 2026-11-08 (paid)
- `POL-1005` basic, lapsed 2026-09-30
- `POL-1006` standard, started 2026-11-10 (in the waiting period)
- `POL-1007` premium, prior claims totalling $27,000 this year (near the annual limit)

## Resolving the lab contradiction
Part 4 says "escalate anything outside policy"; Part 6 requires a clear-cut deny.
Resolution: a **hard rule failure with no exception claimed → DENY** (cite the rule).
"Outside policy" with **uncertainty** (ambiguity, limits, risk flags, an exception
claimed, missing data) → ESCALATE. Note: OVER_LIMIT is ineligible but still
escalates, because a human may approve a partial payout.

## Rule IDs (each maps to at least one test)

| ID | Rule | failed_rule / flag | Test (tests/test_eligibility.py) |
|----|------|--------------------|----------------------------|
| R1 | Policy active on incident date | POLICY_INACTIVE | test_lapsed_policy_denied |
| R2 | Category covered by plan | CATEGORY_NOT_COVERED | test_uncovered_category |
| R3 | Filed ≤ 60 days after incident | FILING_WINDOW_EXPIRED | test_filing_day_60_ok / _61_fails |
| R4 | Incident ≥ 30 days after start | WAITING_PERIOD | test_waiting_day_29_fails / _30_ok |
| R5 | Amount ≤ per-claim limit | OVER_PER_CLAIM_LIMIT | test_over_per_claim_limit |
| R6 | Amount ≤ remaining annual | OVER_ANNUAL_LIMIT | test_over_annual_limit |
| R7 | amount > 3,000 | flag HIGH_VALUE | test_high_value_flag |
| R8 | Same category+amount ≤ 30 days | flag POSSIBLE_DUPLICATE | test_possible_duplicate_flag |
| R9 | est_payout = max(0, amount − deductible) | — | test_payout_floor_zero |