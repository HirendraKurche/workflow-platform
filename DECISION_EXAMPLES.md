# Decision Explanation Examples

These examples demonstrate how the platform processes requests, which rules are triggered,
and the full audit reasoning behind each decision.

---

## Example 1 — Loan Approved (all rules pass)

### Input
```json
{
  "request_id": "req-demo-001",
  "workflow_id": "loan_approval",
  "payload": {
    "applicant_name": "Prince Sharma",
    "credit_score": 720,
    "annual_income": 850000,
    "loan_amount": 500000,
    "employment_status": "employed"
  }
}
```

### Rules Triggered
| Rule | Type | Result | Reason |
|---|---|---|---|
| `mandatory_fields_check` | mandatory_field | ✅ PASS | Field 'applicant_name' is present |
| `credit_score_check` | threshold_check | ✅ PASS | credit_score = 720 ≥ minimum 650 |
| `income_check` | threshold_check | ✅ PASS | annual_income = 850000 ≥ minimum 300000 |
| `employment_status_check` | enum_check | ✅ PASS | 'employed' is in allowed values |
| `high_value_loan_check` | conditional_branch | ⏭ SKIP | loan_amount = 500000 < 1000000, condition not met |
| `kyc_verification` | external_api_check | ✅ PASS | External KYC bureau verified |

### Output
```json
{
  "status": "APPROVED",
  "decision": "APPROVED",
  "message": "Application approved. All checks passed.",
  "is_cached": false
}
```

### Audit Trail
```
[SUBMITTED]   Workflow instance created
[PROCESSING]  Starting rule evaluation
[RULE]        mandatory_fields_check → PASS
[RULE]        credit_score_check     → PASS  (720 ≥ 650)
[RULE]        income_check           → PASS  (850000 ≥ 300000)
[RULE]        employment_status_check→ PASS
[RULE]        high_value_loan_check  → SKIP  (condition not met)
[RULE]        kyc_verification       → PASS
[APPROVED]    Decision: APPROVED
```

### LLM Explanation (GET /workflows/req-demo-001/explain)
> Prince Sharma applied for a personal loan of ₹5,00,000. The system verified all
> mandatory fields were present, confirmed the credit score of 720 exceeded the
> minimum threshold of 650, and validated annual income of ₹8,50,000 against the
> ₹3,00,000 requirement. Employment status was confirmed as 'employed'. The
> high-value loan rule was skipped as the loan amount did not exceed ₹10,00,000.
> KYC verification with the external bureau passed. The application was approved
> as all checks were satisfied.

---

## Example 2 — Loan Rejected (credit score too low)

### Input
```json
{
  "request_id": "req-demo-002",
  "workflow_id": "loan_approval",
  "payload": {
    "applicant_name": "Rahul Mehta",
    "credit_score": 520,
    "annual_income": 650000,
    "loan_amount": 300000,
    "employment_status": "employed"
  }
}
```

### Rules Triggered
| Rule | Type | Result | Reason |
|---|---|---|---|
| `mandatory_fields_check` | mandatory_field | ✅ PASS | Field 'applicant_name' is present |
| `credit_score_check` | threshold_check | ❌ FAIL | credit_score = 520 is below minimum 650 |

> Processing stops here — `on_fail: reject` triggers an immediate REJECTED decision.

### Output
```json
{
  "status": "REJECTED",
  "decision": "REJECTED",
  "message": "Application rejected. One or more checks failed."
}
```

### Audit Trail
```
[SUBMITTED]   Workflow instance created
[PROCESSING]  Starting rule evaluation
[RULE]        mandatory_fields_check → PASS
[RULE]        credit_score_check     → FAIL  (520 < 650)
[REJECTED]    Decision: REJECTED — credit_score below threshold
```

---

## Example 3 — Flagged for Manual Review (invalid employment status)

### Input
```json
{
  "request_id": "req-demo-003",
  "workflow_id": "loan_approval",
  "payload": {
    "applicant_name": "Priya Nair",
    "credit_score": 700,
    "annual_income": 600000,
    "loan_amount": 400000,
    "employment_status": "freelancer"
  }
}
```

### Rules Triggered
| Rule | Type | Result | Reason |
|---|---|---|---|
| `mandatory_fields_check` | mandatory_field | ✅ PASS | Present |
| `credit_score_check` | threshold_check | ✅ PASS | 700 ≥ 650 |
| `income_check` | threshold_check | ✅ PASS | 600000 ≥ 300000 |
| `employment_status_check` | enum_check | ❌ FAIL | 'freelancer' not in ['employed', 'self_employed', 'business_owner'] |
| `high_value_loan_check` | conditional_branch | ⏭ SKIP | loan_amount < 1000000 |
| `kyc_verification` | external_api_check | ✅ PASS | Verified |

> `on_fail: manual_review` — processing continues but final decision is MANUAL_REVIEW.

### Output
```json
{
  "status": "MANUAL_REVIEW",
  "decision": "MANUAL_REVIEW",
  "message": "Application flagged for manual review."
}
```

---

## Example 4 — Duplicate Request (idempotency)

The same `request_id` is sent twice (e.g., a client retry after a network timeout).

### Second Request Response
```json
{
  "request_id": "req-demo-001",
  "status": "APPROVED",
  "decision": "APPROVED",
  "is_cached": true,
  "message": "Cached result returned (duplicate request detected)."
}
```

> The workflow was **not re-executed**. The original result is returned immediately.
> The audit trail remains unchanged — no duplicate entries.

---

## Example 5 — External Dependency Failure with Retries

The KYC bureau API fails. `tenacity` retries 3 times with exponential backoff.

### Audit Trail
```
[SUBMITTED]    Workflow instance created
[PROCESSING]   Starting rule evaluation
[RULE]         mandatory_fields_check  → PASS
[RULE]         credit_score_check      → PASS
[RULE]         income_check            → PASS
[RULE]         employment_status_check → PASS
[RETRY]        kyc_verification attempt 1 failed — retrying in 0.5s
[RETRY]        kyc_verification attempt 2 failed — retrying in 1.0s
[RETRY]        kyc_verification attempt 3 failed — retrying in 2.0s
[RULE]         kyc_verification        → FAIL  (external dependency exhausted)
[REJECTED]     Decision: REJECTED
```

---

## Example 6 — Rule Change Without Code Rewrite

A new stricter config `loan_approval_strict` is registered via API (credit score min raised to 800).
The same payload that was APPROVED under `loan_approval` is now REJECTED.

```bash
# Register new config via API — zero code change
POST /api/v1/configs
{
  "id": "loan_approval_strict",
  "config": { "rules": [{ "type": "threshold_check", "field": "credit_score", "min": 800 }] }
}

# Same applicant, new workflow — different outcome
POST /api/v1/workflows/execute
{ "workflow_id": "loan_approval_strict", "payload": { "credit_score": 720 ... } }
# → REJECTED  (720 < 800)
```

This demonstrates full configurability — business rules live in data, not code.
