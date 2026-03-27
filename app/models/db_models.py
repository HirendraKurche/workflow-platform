import json
from datetime import datetime
from sqlalchemy import Column, String, Text, DateTime, JSON
from app.database import Base


class WorkflowConfig(Base):
    """
    Stores workflow definitions (rules + stages) as JSON.
    Changing this record changes the entire workflow — no code rewrite needed.
    """
    __tablename__ = "workflow_configs"

    id = Column(String, primary_key=True)          # e.g. "loan_approval"
    name = Column(String, nullable=False)
    version = Column(String, default="1.0")
    config = Column(JSON, nullable=False)          # JSONB on PostgreSQL, JSON on SQLite
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def to_dict(self):
        return {
            "id": self.id,
            "name": self.name,
            "version": self.version,
            "config": self.config,
        }


class WorkflowInstance(Base):
    """
    Tracks the lifecycle of a single workflow execution request.
    """
    __tablename__ = "workflow_instances"

    id = Column(String, primary_key=True)          # idempotency key / request ID
    workflow_config_id = Column(String, nullable=False)
    status = Column(String, default="SUBMITTED")   # SUBMITTED | PROCESSING | APPROVED | REJECTED | MANUAL_REVIEW | FAILED
    payload = Column(JSON, nullable=False)          # original input data
    result = Column(JSON, nullable=True)            # final decision output
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def to_dict(self):
        return {
            "id": self.id,
            "workflow_config_id": self.workflow_config_id,
            "status": self.status,
            "payload": self.payload,
            "result": self.result,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
        }


class AuditLog(Base):
    """
    Append-only log of every state transition and rule evaluation.
    Never update or delete rows — only insert.
    """
    __tablename__ = "audit_logs"

    id = Column(String, primary_key=True)
    request_id = Column(String, nullable=False, index=True)
    event_type = Column(String, nullable=False)    # RULE_EVALUATED | STATE_CHANGED | RETRY | ERROR
    old_status = Column(String, nullable=True)
    new_status = Column(String, nullable=True)
    rule_name = Column(String, nullable=True)
    rule_result = Column(String, nullable=True)    # PASS | FAIL | SKIP
    details = Column(JSON, nullable=True)          # any extra context
    timestamp = Column(DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {
            "id": self.id,
            "request_id": self.request_id,
            "event_type": self.event_type,
            "old_status": self.old_status,
            "new_status": self.new_status,
            "rule_name": self.rule_name,
            "rule_result": self.rule_result,
            "details": self.details,
            "timestamp": self.timestamp.isoformat(),
        }
