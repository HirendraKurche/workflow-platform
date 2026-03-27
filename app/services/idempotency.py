"""
Idempotency Service
-------------------
If a request_id already exists in the DB, return the cached result
instead of re-running the workflow. This ensures:
  - Duplicate HTTP calls return the same response
  - Retried client requests don't create double entries
"""
from sqlalchemy.orm import Session
from app.models.db_models import WorkflowInstance
from app.models.schemas import WorkflowResponse, RuleResult


def get_cached_response(db: Session, request_id: str) -> WorkflowResponse | None:
    instance = db.query(WorkflowInstance).filter_by(id=request_id).first()

    if not instance:
        return None

    # If still processing (e.g., crashed mid-run), don't return cached
    if instance.status in ("SUBMITTED", "PROCESSING"):
        return None

    result = instance.result or {}
    rules = [RuleResult(**r) for r in result.get("rules_evaluated", [])]

    return WorkflowResponse(
        request_id=instance.id,
        workflow_id=instance.workflow_config_id,
        status=instance.status,
        decision=result.get("decision", instance.status),
        rules_evaluated=rules,
        message="Cached result returned (duplicate request detected).",
        is_cached=True,
    )
