"""
API Routes
----------
POST /workflows/execute        — run a workflow
GET  /workflows/{id}           — get instance status
GET  /workflows/{id}/explain   — LLM-powered decision explanation
GET  /workflows/{id}/audit     — raw audit trail
POST /configs                  — register a new workflow config
GET  /configs                  — list all workflow configs
GET  /mock-external-check      — test the mock dependency manually
"""
import uuid
from typing import List
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.db_models import WorkflowConfig, WorkflowInstance, AuditLog
from app.models.schemas import (
    WorkflowExecuteRequest, WorkflowResponse,
    WorkflowConfigCreate, ExplainResponse, AuditEntry
)
from app.core.workflow_executor import WorkflowExecutor
from app.services.idempotency import get_cached_response
from app.services.llm_service import generate_explanation
from app.services.mock_external import call_external_dependency, ExternalDependencyError

router = APIRouter()
executor = WorkflowExecutor()


# ── Execute a workflow ────────────────────────────────────────────────────────

@router.post("/workflows/execute", response_model=WorkflowResponse, status_code=201)
def execute_workflow(request: WorkflowExecuteRequest, db: Session = Depends(get_db)):
    # Idempotency check — return cached result if request already processed
    cached = get_cached_response(db, request.request_id)
    if cached:
        return cached

    try:
        return executor.execute(db, request)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except ExternalDependencyError as e:
        raise HTTPException(status_code=503, detail=f"External dependency failed after retries: {str(e)}")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Internal error: {str(e)}")


# ── Get workflow instance ─────────────────────────────────────────────────────

@router.get("/workflows/{request_id}", response_model=dict)
def get_workflow(request_id: str, db: Session = Depends(get_db)):
    instance = db.query(WorkflowInstance).filter_by(id=request_id).first()
    if not instance:
        raise HTTPException(status_code=404, detail="Workflow instance not found")
    return instance.to_dict()


# ── LLM-powered decision explanation ─────────────────────────────────────────

@router.get("/workflows/{request_id}/explain", response_model=ExplainResponse)
def explain_workflow(request_id: str, db: Session = Depends(get_db)):
    instance = db.query(WorkflowInstance).filter_by(id=request_id).first()
    if not instance:
        raise HTTPException(status_code=404, detail="Workflow instance not found")

    audit_logs = db.query(AuditLog).filter_by(request_id=request_id).order_by(AuditLog.timestamp).all()
    explanation = generate_explanation(audit_logs, instance.payload)

    return ExplainResponse(
        request_id=request_id,
        audit_trail=[AuditEntry(**{k: v for k, v in log.to_dict().items() if k not in ("id", "request_id")}) for log in audit_logs],
        explanation=explanation,
    )


# ── Raw audit trail ───────────────────────────────────────────────────────────

@router.get("/workflows/{request_id}/audit", response_model=List[AuditEntry])
def get_audit_trail(request_id: str, db: Session = Depends(get_db)):
    logs = db.query(AuditLog).filter_by(request_id=request_id).order_by(AuditLog.timestamp).all()
    if not logs:
        raise HTTPException(status_code=404, detail="No audit logs found for this request")
    return [AuditEntry(**{k: v for k, v in log.to_dict().items() if k not in ("id", "request_id")}) for log in logs]


# ── Workflow config CRUD ──────────────────────────────────────────────────────

@router.post("/configs", status_code=201)
def create_config(config: WorkflowConfigCreate, db: Session = Depends(get_db)):
    existing = db.query(WorkflowConfig).filter_by(id=config.id).first()
    if existing:
        raise HTTPException(status_code=409, detail=f"Config '{config.id}' already exists")

    record = WorkflowConfig(**config.model_dump())
    db.add(record)
    db.commit()
    return {"message": f"Workflow config '{config.id}' registered", "id": config.id}


@router.get("/configs")
def list_configs(db: Session = Depends(get_db)):
    configs = db.query(WorkflowConfig).all()
    return [c.to_dict() for c in configs]


# ── Mock external dependency test endpoint ────────────────────────────────────

@router.get("/mock-external-check")
def test_mock_external():
    try:
        result = call_external_dependency("test", {"test": True})
        return {"status": "success", "result": result}
    except ExternalDependencyError as e:
        return {"status": "failed_after_retries", "error": str(e)}
