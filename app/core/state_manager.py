"""
State Manager
-------------
Single source of truth for workflow instance lifecycle.
All status changes go through here — nothing writes to WorkflowInstance directly.
"""
import uuid
from datetime import datetime
from sqlalchemy.orm import Session
from app.models.db_models import WorkflowInstance, AuditLog


class StateManager:

    def create_instance(self, db: Session, request_id: str, workflow_config_id: str, payload: dict) -> WorkflowInstance:
        instance = WorkflowInstance(
            id=request_id,
            workflow_config_id=workflow_config_id,
            status="SUBMITTED",
            payload=payload,
        )
        db.add(instance)
        db.commit()
        db.refresh(instance)

        self._log(db, request_id, "STATE_CHANGED",
                  old_status=None, new_status="SUBMITTED",
                  details={"message": "Workflow instance created"})
        return instance

    def transition(self, db: Session, instance: WorkflowInstance,
                   new_status: str, result: dict = None, details: dict = None):
        old_status = instance.status
        instance.status = new_status
        instance.updated_at = datetime.utcnow()
        if result:
            instance.result = result
        db.commit()
        db.refresh(instance)

        self._log(db, instance.id, "STATE_CHANGED",
                  old_status=old_status, new_status=new_status,
                  details=details or {})

    def log_rule(self, db: Session, request_id: str, rule_name: str,
                 rule_result: str, details: dict = None):
        self._log(db, request_id, "RULE_EVALUATED",
                  rule_name=rule_name, rule_result=rule_result,
                  details=details or {})

    def log_retry(self, db: Session, request_id: str, attempt: int, error: str):
        self._log(db, request_id, "RETRY",
                  details={"attempt": attempt, "error": error})

    def log_error(self, db: Session, request_id: str, error: str):
        self._log(db, request_id, "ERROR", details={"error": error})

    # ── Internal ──────────────────────────────────────────────────────────────

    def _log(self, db: Session, request_id: str, event_type: str,
             old_status: str = None, new_status: str = None,
             rule_name: str = None, rule_result: str = None,
             details: dict = None):
        entry = AuditLog(
            id=str(uuid.uuid4()),
            request_id=request_id,
            event_type=event_type,
            old_status=old_status,
            new_status=new_status,
            rule_name=rule_name,
            rule_result=rule_result,
            details=details or {},
        )
        db.add(entry)
        db.commit()
