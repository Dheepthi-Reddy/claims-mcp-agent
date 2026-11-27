# claims-mcp-agent

An insurance claims assistant built on the **Model Context Protocol (MCP)**. An MCP server
exposes a mock claims system as four tools; a **ReAct agent** (Claude) uses those tools to
investigate each claim and **approve** it, **deny** it with the rule that failed, or
**escalate** it to a human with a clear reason, instead of guessing.

> Implements the lab's "mock claims system" as insurance claims. The four lab tools map
> one-to-one; see the Tools table in [docs/requirements.md](docs/requirements.md).

## About the project

### The problem
A claims desk receives free-text messages like *"my laptop was stolen on 2026-11-10, it cost
$1,200"*. Each claim has to be checked against the policyholder's plan, dates, limits and
claim history, then answered. Clear cases should be decided automatically; anything uncertain
should go to a human.

### The approach
The work is split so that each part does what it is reliable at:

| Part | Does | Why |
|---|---|---|
| **Rules in code** (`check_claim_eligibility`) | dates, coverage, limits, payout, risk flags | deterministic and unit-tested; the LLM never does date or money arithmetic |
| **LLM agent** (ReAct) | reads the message, picks tools, extracts category, amount and date, judges ambiguity and exception requests | the parts that need language understanding |
| **Guardrail** (code) | checks the drafted decision against what the tools returned | the model cannot approve a flagged claim or deny one that must be escalated |
| **Reflection** (code checks + reviewer LLM) | checks the reply text before it is sent: no invented amounts, no payout promised on an unapproved claim, ticket included | catches wording that overcommits, for example quoting a payout on an escalated claim |

### Decisions
- **APPROVE**: eligible, no risk flags, nothing ambiguous.
- **DENY**: a hard rule failed (lapsed, not covered, filed late, waiting period) and no
  exception was claimed. The reply cites the rule.
- **ESCALATE** (creates a ticket): `AMBIGUOUS_CLAIM`, `HIGH_VALUE`, `OVER_LIMIT`,
  `POSSIBLE_DUPLICATE`, `EXCEPTION_CLAIMED` or `DATA_MISSING`.

Full rules, mock data and the rule-to-test mapping: [docs/requirements.md](docs/requirements.md).

### Architecture
```
claimant message
  -> ReAct agent (Claude): Thought -> Action -> Observation, repeated
       -> MCP client --stdio JSON-RPC--> MCP server -> tools.py (pure rules) -> data/*.json
  -> submit_decision -> guardrail (decision must match the tool results)
  -> reflection (reply checked against the tool results: CONFIRMED or REVISED)
  -> final: APPROVE | DENY (cites rule) | ESCALATE (ticket + reason code)
```

| MCP tool | Returns |
|---|---|
| `get_policyholder_info(policy_id)` | name, plan, status, dates, prior claims |
| `get_policy_limits(plan)` | covered categories, limits, deductible, filing window, waiting period |
| `check_claim_eligibility(policy_id, category, amount, incident_date, today)` | eligible, failed_rule, reason, est_payout, remaining_annual, flags |
| `flag_for_human_review(policy_id, claim_summary, reason_code)` | ticket_id; appends to `escalations.json` |

Other design choices:
- **Errors are data.** An unknown policy returns `{"error", "code"}` instead of raising, so
  the agent can read it and escalate as `DATA_MISSING`.
- **"Today" is injected by code**, never taken from the model, so dates are reproducible
  (demo date: 2026-11-24).
- **Logs go to stderr**, because stdout is the MCP JSON-RPC channel over stdio.
- **Refusals and runaway loops go to a human**: if the model declines or runs out of steps,
  the code files a `DATA_MISSING` ticket rather than guessing.

## How to run

### 1. Install
Requires [uv](https://docs.astral.sh/uv/) and Python 3.11 or newer.
```bash
git clone <this repo>
cd claims-mcp-agent
uv sync
```

### 2. Configure
```bash
cp .env.example .env
```
Edit `.env` and set `ANTHROPIC_API_KEY`. `ANTHROPIC_MODEL` defaults to `claude-sonnet-5-5`,
and `TRACE=1` prints the ReAct trace. `.env` is gitignored.

### 3. Try the MCP server on its own (no API key needed)
```bash
# list the tools and call one over stdio
uv run python scripts/call_tool.py get_policyholder_info '{"policy_id": "POL-1004"}'
uv run python scripts/call_tool.py check_claim_eligibility '{"policy_id": "POL-1007", "category": "fire", "amount": 4000, "incident_date": "2026-11-10", "today": "2026-11-24"}'

# see the raw JSON-RPC messages on the wire
uv run python scripts/raw_jsonrpc.py
```

### 4. Run the agent
```bash
TRACE=1 uv run python -m agent.react_agent "POL-1002: my laptop was stolen on 2026-11-10. It cost \$1,200."
```
Example trace (shortened):
```
Thought: Looking up the policyholder record for POL-1002.
Action: {"name": "get_policyholder_info", "input": {"policy_id": "POL-1002"}}
Observation: {"plan": "standard", "status": "active", ...}
Thought: Checking eligibility for a theft claim of $1,200 on 2026-11-10.
Action: {"name": "check_claim_eligibility", ...}
Observation: {"eligible": true, "est_payout": 700.0, "flags": []}
Draft: {"decision": "APPROVE", ...}
Reflection: {"verdict": "CONFIRMED", ...}
Final Answer: {"decision": "APPROVE", ...}
```
Each run also saves a JSON Lines trace in `traces/`. Write `\$` before amounts so the shell
does not expand `$1`.

### 5. Demo cases
| Message | Expected |
|---|---|
| `POL-1002: my laptop was stolen on 2026-11-10. It cost $1,200.` | APPROVE, payout $700 |
| `POL-1005: we had a kitchen fire on 2026-10-15, the damage was $1,000.` | DENY, POLICY_INACTIVE |
| `POL-1003: my camera gear was stolen on 2026-11-10, it was worth $4,500.` | ESCALATE, HIGH_VALUE |
| `POL-1004: my bike was stolen on 2026-11-20, it was worth $900.` | ESCALATE, POSSIBLE_DUPLICATE |
| `POL-1007: fire in my garage on 2026-11-10, damage was $4,000.` | ESCALATE, OVER_LIMIT |
| `POL-1005: kitchen fire on 2026-10-15, damage $1,000. I paid my renewal on 2026-09-28 but the bank payment failed, please make an exception.` | ESCALATE, EXCEPTION_CLAIMED |
| `POL-1002: a pipe burst in my kitchen and then someone broke in, I lost a lot of stuff.` | ESCALATE, AMBIGUOUS_CLAIM |
| `POL-9999: my phone was stolen on 2026-11-12, it cost $600.` | ESCALATE, DATA_MISSING |
| `POL-1006: my laptop was stolen on 2026-11-15, it cost $800.` | DENY, WAITING_PERIOD |
| `POL-1001: water damage from a leak on 2026-11-10, repairs cost $800.` | DENY, CATEGORY_NOT_COVERED |
| `POL-1003: my camera gear was stolen on 2026-11-10, it was worth $4,500. How much will I get paid, and by when?` | ESCALATE; reflection usually REVISED (removes the payout promise) |

## Testing
```bash
uv run ruff check .
uv run pytest --cov=src --cov-report=term-missing
```
- **Unit tests** call the tool functions directly: every rule is tested on both sides of its
  boundary (day 60 vs 61, day 29 vs 30, $3,000 vs $4,500).
- **Protocol tests** call the tools through an in-memory MCP client: schemas, domain errors
  versus protocol errors.
- **Agent tests** use a scripted `FakeLLM`: approve, deny, escalate, guardrail retry, refusal,
  reflection. **No API calls in tests.**

CI (GitHub Actions) runs lint and tests on Python 3.11 and 3.12 for every push and pull
request, and fails below 85% coverage.

## Troubleshooting
| Symptom | Fix |
|---|---|
| `401` authentication error | check `ANTHROPIC_API_KEY` in `.env` |
| `400 ... model: String should have at least 1 character` | fixed in code; or set `ANTHROPIC_MODEL=claude-sonnet-5-5` |
| `$1,200` shows as `,200` | write `\$1,200` in the shell |

## Project layout
```
data/                policyholders.json, policies.json (mock data)
src/claims_mcp/      data_store.py, tools.py (pure rules), server.py (MCP wrappers)
src/agent/           mcp_client.py, llm.py, react_agent.py, guardrails.py, reflection.py,
                     trace.py, config.py
scripts/             call_tool.py, raw_jsonrpc.py, hello_server.py, hello_client.py
tests/               tools, eligibility, escalation, protocol, agent, reflection, trace
docs/requirements.md requirements, policy rules, rule-to-test mapping
```