# Configurable Workflow Decision Platform

A resilient, auditable, LLM-powered workflow engine for financial decisions. Built for the ScoreMe Hackathon.

---

## Quick Start (SQLite — zero setup)

```bash
# 1. Clone and enter the project
cd workflow-platform

# 2. Create virtual environment
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. Copy env file (SQLite works out of the box)
cp .env.example .env
# Optional: add your GEMINI_API_KEY to .env for LLM explanations

# 5. Run the server
uvicorn app.main:app --reload

# 6. Open API docs
open http://localhost:8000/docs
```

---

## Quick Start (PostgreSQL via Docker)

```bash
# Start PostgreSQL
docker-compose up db -d

# Update .env
DATABASE_URL=postgresql://user:password@localhost:5432/workflow_db

# Run app
uvicorn app.main:app --reload
```

---

## Run Tests

```bash
pytest tests/ -v
```

All 6 evaluation scenarios are covered — happy path, invalid input, duplicate request, dependency failure, retry flow, and rule change.

---

## API Reference

### Execute a workflow
```
POST /api/v1/workflows/execute
```

**Request:**
```json
{
  "request_id": "req-abc-123",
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

**Response (APPROVED):**
```json
{
  "request_id": "req-abc-123",
  "workflow_id": "loan_approval",
  "status": "APPROVED",
  "decision": "APPROVED",
  "message": "Application approved. All checks passed.",
  "is_cached": false,
  "rules_evaluated": [
    { "rule_name": "mandatory_fields_check", "result": "PASS", "reason": "Mandatory field 'applicant_name' present" },
    { "rule_name": "credit_score_check", "result": "PASS", "reason": "credit_score = 720 within acceptable range", "input_value": 720 },
    { "rule_name": "income_check", "result": "PASS", "reason": "annual_income = 850000 within acceptable range" },
    { "rule_name": "employment_status_check", "result": "PASS", "reason": "employment_status = 'employed' is valid" },
    { "rule_name": "high_value_loan_check", "result": "SKIP", "reason": "Condition not met, rule skipped" },
    { "rule_name": "kyc_verification", "result": "PASS", "reason": "External check 'kyc_bureau' passed" }
  ]
}
```

---

### Get LLM-powered decision explanation
```
GET /api/v1/workflows/{request_id}/explain
```

**Response:**
```json
{
  "request_id": "req-abc-123",
  "explanation": "Prince Sharma applied for a personal loan of ₹5,00,000. 
    The system verified all mandatory fields were present, confirmed the credit 
    score of 720 exceeded the minimum threshold of 650, validated annual income 
    of ₹8,50,000 against the requirement of ₹3,00,000, and confirmed employment 
    status as 'employed'. KYC verification with the external bureau was successful. 
    The application was approved as all checks passed.",
  "audit_trail": [
    { "event_type": "STATE_CHANGED", "old_status": null, "new_status": "SUBMITTED", "timestamp": "..." },
    { "event_type": "STATE_CHANGED", "old_status": "SUBMITTED", "new_status": "PROCESSING", "timestamp": "..." },
    { "event_type": "RULE_EVALUATED", "rule_name": "credit_score_check", "rule_result": "PASS", "timestamp": "..." },
    { "event_type": "STATE_CHANGED", "old_status": "PROCESSING", "new_status": "APPROVED", "timestamp": "..." }
  ]
}
```

---

### Get raw audit trail
```
GET /api/v1/workflows/{request_id}/audit
```

### Get workflow status
```
GET /api/v1/workflows/{request_id}
```

### Register a new workflow config (no code change)
```
POST /api/v1/configs
```

### List all workflow configs
```
GET /api/v1/configs
```

---

## Pre-loaded Workflow Configs

| ID | Use Case | Rules |
|---|---|---|
| `loan_approval` | Personal loan application | Credit score, income, employment, conditional high-value check, KYC |
| `employee_onboarding` | New hire onboarding | Name, department, experience, senior role threshold, background check |
| `vendor_approval` | Vendor registration | Company name, GST number, turnover, category, compliance check |

---

## How Configurability Works

All workflow logic lives in `app/workflow_configs/*.json`. To change a rule:

```json
// Before: credit_score minimum = 650
{ "name": "credit_score_check", "type": "threshold_check", "field": "credit_score", "min": 650 }

// After: raise threshold to 750 — no code change
{ "name": "credit_score_check", "type": "threshold_check", "field": "credit_score", "min": 750 }
```

Or post a new config via the API at runtime — takes effect on the next request.

---

## Project Structure

```
workflow-platform/
├── app/
│   ├── main.py                    # FastAPI app + startup seeding
│   ├── config.py                  # Environment settings
│   ├── database.py                # SQLAlchemy engine + session
│   ├── api/
│   │   └── routes.py              # All REST endpoints
│   ├── core/
│   │   ├── rules_engine.py        # Rule evaluation logic
│   │   ├── state_manager.py       # State transitions + audit logging
│   │   └── workflow_executor.py   # Orchestrator
│   ├── models/
│   │   ├── db_models.py           # SQLAlchemy ORM models
│   │   └── schemas.py             # Pydantic request/response schemas
│   ├── services/
│   │   ├── idempotency.py         # Duplicate request detection
│   │   ├── llm_service.py         # Gemini API + fallback explanation
│   │   └── mock_external.py       # Mock KYC/bureau API with retries
│   └── workflow_configs/
│       ├── loan_approval.json
│       ├── employee_onboarding.json
│       └── vendor_approval.json
├── tests/
│   ├── conftest.py                # Shared fixtures, in-memory test DB
│   └── test_workflows.py         # All 6 evaluation scenarios
├── ARCHITECTURE.md               # System design + trade-off document
├── docker-compose.yml
├── requirements.txt
└── .env.example
```

---

## Evaluation Criteria Mapping

| Criterion | Marks | How this project addresses it |
|---|---|---|
| Problem Structuring | 20 | Separate modules for rules, state, execution, API — clear boundaries |
| Architecture Quality | 20 | Low coupling: rules engine, state manager, executor are independently testable |
| Engineering Robustness | 20 | Idempotency on `request_id`, tenacity retries with backoff, error handling on all paths |
| Configurability | 15 | All workflow logic in JSON config — change rules via API with zero code rewrite |
| Explainability | 10 | Append-only audit trail + LLM-powered `/explain` endpoint |
| Testing | 10 | pytest suite covering all 6 specified scenarios |
| Trade-off Defence | 5 | Documented in ARCHITECTURE.md with explicit justifications |
