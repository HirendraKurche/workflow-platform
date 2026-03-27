from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field, model_validator


# ── Incoming request ──────────────────────────────────────────────────────────

class WorkflowExecuteRequest(BaseModel):
    request_id: str = Field(..., description="Unique ID — used for idempotency")
    workflow_id: str = Field(..., description="Which workflow config to run, e.g. 'loan_approval'")
    payload: Dict[str, Any] = Field(..., description="Input data for the workflow")

    model_config = {"json_schema_extra": {
        "example": {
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
    }}


# ── Rule evaluation result ────────────────────────────────────────────────────

class RuleResult(BaseModel):
    rule_name: str
    result: str          # PASS | FAIL | SKIP
    reason: str
    input_value: Any = None
    threshold: Any = None


# ── Workflow execution response ───────────────────────────────────────────────

class WorkflowResponse(BaseModel):
    request_id: str
    workflow_id: str
    status: str
    decision: str        # APPROVED | REJECTED | MANUAL_REVIEW | PENDING
    rules_evaluated: List[RuleResult]
    message: str
    is_cached: bool = False   # True if this was a duplicate request


# ── Audit / explain response ──────────────────────────────────────────────────

class AuditEntry(BaseModel):
    event_type: str
    old_status: Optional[str]
    new_status: Optional[str]
    rule_name: Optional[str]
    rule_result: Optional[str]
    details: Optional[Dict]
    timestamp: str


class ExplainResponse(BaseModel):
    request_id: str
    audit_trail: List[AuditEntry]
    explanation: str     # LLM-generated plain-English summary


# ── Workflow config registration ──────────────────────────────────────────────

class WorkflowConfigCreate(BaseModel):
    id: str
    name: str
    version: str = "1.0"
    config: Dict[str, Any]
