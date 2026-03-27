"""
Workflow Executor
-----------------
Orchestrates the full execution:
  1. Load config from DB
  2. Validate payload schema
  3. Run rules engine
  4. Log each rule result to audit trail
  5. Transition state based on decision
  6. Return structured response
"""
from sqlalchemy.orm import Session
from app.core.rules_engine import RulesEngine
from app.core.state_manager import StateManager
from app.models.db_models import WorkflowConfig, WorkflowInstance
from app.models.schemas import WorkflowExecuteRequest, WorkflowResponse, RuleResult


class WorkflowExecutor:

    def __init__(self):
        self.rules_engine = RulesEngine()
        self.state_manager = StateManager()

    def execute(self, db: Session, request: WorkflowExecuteRequest) -> WorkflowResponse:
        # 1. Load workflow config
        config_record = db.query(WorkflowConfig).filter_by(id=request.workflow_id).first()
        if not config_record:
            raise ValueError(f"Workflow config '{request.workflow_id}' not found")

        config = config_record.config
        rules = config.get("rules", [])

        # 2. Create instance (status = SUBMITTED)
        instance = self.state_manager.create_instance(
            db, request.request_id, request.workflow_id, request.payload
        )

        # 3. Transition to PROCESSING
        self.state_manager.transition(db, instance, "PROCESSING",
                                      details={"message": "Starting rule evaluation"})

        # 4. Evaluate rules
        rule_results, decision = self.rules_engine.evaluate(rules, request.payload)

        # 5. Log each rule result to audit trail
        for r in rule_results:
            self.state_manager.log_rule(
                db, request.request_id,
                rule_name=r.rule_name,
                rule_result=r.result,
                details={"reason": r.reason, "input_value": r.input_value}
            )

        # 6. Map decision to final status
        status_map = {
            "APPROVED": "APPROVED",
            "REJECTED": "REJECTED",
            "MANUAL_REVIEW": "MANUAL_REVIEW",
        }
        final_status = status_map.get(decision, "FAILED")
        result_payload = {
            "decision": decision,
            "rules_evaluated": [r.model_dump() for r in rule_results],
        }

        self.state_manager.transition(db, instance, final_status,
                                      result=result_payload,
                                      details={"decision": decision})

        # 7. Build response
        messages = {
            "APPROVED": "Application approved. All checks passed.",
            "REJECTED": "Application rejected. One or more checks failed.",
            "MANUAL_REVIEW": "Application flagged for manual review.",
        }

        return WorkflowResponse(
            request_id=request.request_id,
            workflow_id=request.workflow_id,
            status=final_status,
            decision=decision,
            rules_evaluated=rule_results,
            message=messages.get(decision, "Workflow complete."),
            is_cached=False,
        )
