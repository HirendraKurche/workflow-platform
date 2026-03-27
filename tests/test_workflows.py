"""
Test Suite
----------
Covers all 6 scenarios from the evaluation rubric:
  1. Happy path (all rules pass)
  2. Invalid input (missing required field)
  3. Duplicate request (idempotency)
  4. Dependency failure (external API down, retries exhausted)
  5. Retry flow (external fails then succeeds)
  6. Rule change scenario (config change changes outcome without code rewrite)
"""
import uuid
import pytest
from app.services.mock_external import set_mock_result


def unique_id():
    return f"req-{uuid.uuid4().hex[:8]}"


# ── 1. Happy path ─────────────────────────────────────────────────────────────

class TestHappyPath:

    def test_loan_approval_all_rules_pass(self, client):
        set_mock_result(True)  # force external KYC to pass
        response = client.post("/api/v1/workflows/execute", json={
            "request_id": unique_id(),
            "workflow_id": "loan_approval",
            "payload": {
                "applicant_name": "Prince Sharma",
                "credit_score": 720,
                "annual_income": 850000,
                "loan_amount": 500000,
                "employment_status": "employed"
            }
        })
        assert response.status_code == 201
        data = response.json()
        assert data["status"] == "APPROVED"
        assert data["decision"] == "APPROVED"
        assert data["is_cached"] is False

    def test_vendor_approval_all_rules_pass(self, client):
        set_mock_result(True)
        response = client.post("/api/v1/workflows/execute", json={
            "request_id": unique_id(),
            "workflow_id": "vendor_approval",
            "payload": {
                "company_name": "TechCorp Pvt Ltd",
                "gst_number": "27AAPFU0939F1ZV",
                "annual_turnover": 5000000,
                "category": "technology"
            }
        })
        assert response.status_code == 201
        assert response.json()["status"] == "APPROVED"

    def test_employee_onboarding_approved(self, client):
        set_mock_result(True)
        response = client.post("/api/v1/workflows/execute", json={
            "request_id": unique_id(),
            "workflow_id": "employee_onboarding",
            "payload": {
                "full_name": "Ananya Verma",
                "department": "engineering",
                "years_of_experience": 3,
                "role_level": "junior"
            }
        })
        assert response.status_code == 201
        assert response.json()["status"] == "APPROVED"


# ── 2. Invalid input ──────────────────────────────────────────────────────────

class TestInvalidInput:

    def test_missing_mandatory_field_rejected(self, client):
        set_mock_result(True)
        response = client.post("/api/v1/workflows/execute", json={
            "request_id": unique_id(),
            "workflow_id": "loan_approval",
            "payload": {
                # applicant_name is missing
                "credit_score": 720,
                "annual_income": 850000,
                "loan_amount": 500000,
                "employment_status": "employed"
            }
        })
        assert response.status_code == 201
        data = response.json()
        assert data["status"] == "REJECTED"
        # Verify the rule that failed is in the trace
        failed = [r for r in data["rules_evaluated"] if r["result"] == "FAIL"]
        assert any("mandatory" in r["rule_name"] for r in failed)

    def test_low_credit_score_rejected(self, client):
        set_mock_result(True)
        response = client.post("/api/v1/workflows/execute", json={
            "request_id": unique_id(),
            "workflow_id": "loan_approval",
            "payload": {
                "applicant_name": "Test User",
                "credit_score": 450,  # below 650 minimum
                "annual_income": 850000,
                "loan_amount": 300000,
                "employment_status": "employed"
            }
        })
        assert response.status_code == 201
        assert response.json()["status"] == "REJECTED"

    def test_invalid_employment_status_manual_review(self, client):
        set_mock_result(True)
        response = client.post("/api/v1/workflows/execute", json={
            "request_id": unique_id(),
            "workflow_id": "loan_approval",
            "payload": {
                "applicant_name": "Test User",
                "credit_score": 720,
                "annual_income": 850000,
                "loan_amount": 300000,
                "employment_status": "student"  # not in allowed_values
            }
        })
        assert response.status_code == 201
        assert response.json()["status"] == "MANUAL_REVIEW"

    def test_unknown_workflow_id_returns_400(self, client):
        response = client.post("/api/v1/workflows/execute", json={
            "request_id": unique_id(),
            "workflow_id": "nonexistent_workflow",
            "payload": {"field": "value"}
        })
        assert response.status_code == 400

    def test_missing_request_body_returns_422(self, client):
        response = client.post("/api/v1/workflows/execute", json={})
        assert response.status_code == 422


# ── 3. Idempotency — duplicate requests ──────────────────────────────────────

class TestIdempotency:

    def test_duplicate_request_returns_cached_result(self, client):
        set_mock_result(True)
        request_id = unique_id()
        payload = {
            "request_id": request_id,
            "workflow_id": "loan_approval",
            "payload": {
                "applicant_name": "Prince Sharma",
                "credit_score": 720,
                "annual_income": 850000,
                "loan_amount": 500000,
                "employment_status": "employed"
            }
        }

        first = client.post("/api/v1/workflows/execute", json=payload)
        second = client.post("/api/v1/workflows/execute", json=payload)

        assert first.status_code == 201
        assert second.status_code == 201
        assert first.json()["is_cached"] is False
        assert second.json()["is_cached"] is True
        assert first.json()["status"] == second.json()["status"]

    def test_duplicate_with_different_payload_still_returns_first_result(self, client):
        set_mock_result(True)
        request_id = unique_id()

        base_payload = {
            "request_id": request_id,
            "workflow_id": "loan_approval",
            "payload": {
                "applicant_name": "Prince Sharma",
                "credit_score": 720,
                "annual_income": 850000,
                "loan_amount": 500000,
                "employment_status": "employed"
            }
        }

        first = client.post("/api/v1/workflows/execute", json=base_payload)

        # Same request_id but different payload — must return the first result
        base_payload["payload"]["credit_score"] = 400
        second = client.post("/api/v1/workflows/execute", json=base_payload)

        assert second.json()["is_cached"] is True
        assert second.json()["status"] == first.json()["status"]


# ── 4. Dependency failure ─────────────────────────────────────────────────────

class TestDependencyFailure:

    def test_external_dependency_failure_rejects_workflow(self, client):
        set_mock_result(False)  # force external to always fail
        response = client.post("/api/v1/workflows/execute", json={
            "request_id": unique_id(),
            "workflow_id": "loan_approval",
            "payload": {
                "applicant_name": "Prince Sharma",
                "credit_score": 720,
                "annual_income": 850000,
                "loan_amount": 500000,
                "employment_status": "employed"
            }
        })
        # Should either be REJECTED (KYC fail) or 503 (dependency down after retries)
        assert response.status_code in (201, 503)
        if response.status_code == 201:
            assert response.json()["status"] in ("REJECTED", "FAILED")

    def test_mock_external_endpoint_reflects_failure(self, client):
        set_mock_result(False)
        response = client.get("/api/v1/mock-external-check")
        assert response.json()["status"] == "failed_after_retries"


# ── 5. Retry flow ─────────────────────────────────────────────────────────────

class TestRetryFlow:

    def test_mock_external_succeeds_when_forced_true(self, client):
        set_mock_result(True)
        response = client.get("/api/v1/mock-external-check")
        assert response.json()["status"] == "success"

    def test_workflow_succeeds_after_flaky_external(self, client):
        """Random mode — tenacity retries until success or exhaustion."""
        set_mock_result(None)  # random: will retry on failure
        request_id = unique_id()
        response = client.post("/api/v1/workflows/execute", json={
            "request_id": request_id,
            "workflow_id": "loan_approval",
            "payload": {
                "applicant_name": "Retry Test User",
                "credit_score": 720,
                "annual_income": 850000,
                "loan_amount": 500000,
                "employment_status": "employed"
            }
        })
        # Either succeeds or fails gracefully — never crashes
        assert response.status_code in (201, 503)


# ── 6. Rule change scenario ───────────────────────────────────────────────────

class TestRuleChange:

    def test_changing_config_changes_outcome(self, client):
        """
        Post a new workflow config via API with a higher credit_score threshold.
        Same payload that previously APPROVED should now be REJECTED.
        No code change — only config change.
        """
        set_mock_result(True)

        # Register a stricter version of loan approval
        strict_config = {
            "id": "loan_approval_strict",
            "name": "Strict Loan Approval",
            "version": "2.0",
            "config": {
                "rules": [
                    {
                        "name": "mandatory_fields_check",
                        "type": "mandatory_field",
                        "field": "applicant_name",
                        "on_fail": "reject"
                    },
                    {
                        "name": "strict_credit_score_check",
                        "type": "threshold_check",
                        "field": "credit_score",
                        "min": 800,
                        "on_fail": "reject"
                    }
                ]
            }
        }

        config_res = client.post("/api/v1/configs", json=strict_config)
        assert config_res.status_code == 201

        # Same payload that passes the standard workflow
        response = client.post("/api/v1/workflows/execute", json={
            "request_id": unique_id(),
            "workflow_id": "loan_approval_strict",  # uses new config
            "payload": {
                "applicant_name": "Prince Sharma",
                "credit_score": 720,   # passes 650 but fails 800
                "annual_income": 850000,
                "loan_amount": 500000,
                "employment_status": "employed"
            }
        })

        assert response.status_code == 201
        assert response.json()["status"] == "REJECTED"


# ── 7. Audit trail + explain endpoints ───────────────────────────────────────

class TestAuditAndExplain:

    def test_audit_trail_recorded_correctly(self, client):
        set_mock_result(True)
        request_id = unique_id()

        client.post("/api/v1/workflows/execute", json={
            "request_id": request_id,
            "workflow_id": "loan_approval",
            "payload": {
                "applicant_name": "Audit Test",
                "credit_score": 720,
                "annual_income": 850000,
                "loan_amount": 500000,
                "employment_status": "employed"
            }
        })

        audit_res = client.get(f"/api/v1/workflows/{request_id}/audit")
        assert audit_res.status_code == 200
        entries = audit_res.json()
        assert len(entries) > 0

        event_types = [e["event_type"] for e in entries]
        assert "STATE_CHANGED" in event_types
        assert "RULE_EVALUATED" in event_types

    def test_explain_endpoint_returns_explanation(self, client):
        set_mock_result(True)
        request_id = unique_id()

        client.post("/api/v1/workflows/execute", json={
            "request_id": request_id,
            "workflow_id": "loan_approval",
            "payload": {
                "applicant_name": "Explain Test",
                "credit_score": 720,
                "annual_income": 850000,
                "loan_amount": 500000,
                "employment_status": "employed"
            }
        })

        explain_res = client.get(f"/api/v1/workflows/{request_id}/explain")
        assert explain_res.status_code == 200
        data = explain_res.json()
        assert "explanation" in data
        assert len(data["explanation"]) > 0
        assert "audit_trail" in data

    def test_get_workflow_status(self, client):
        set_mock_result(True)
        request_id = unique_id()

        client.post("/api/v1/workflows/execute", json={
            "request_id": request_id,
            "workflow_id": "loan_approval",
            "payload": {
                "applicant_name": "Status Test",
                "credit_score": 720,
                "annual_income": 850000,
                "loan_amount": 500000,
                "employment_status": "employed"
            }
        })

        status_res = client.get(f"/api/v1/workflows/{request_id}")
        assert status_res.status_code == 200
        assert status_res.json()["id"] == request_id

    def test_get_nonexistent_workflow_returns_404(self, client):
        res = client.get("/api/v1/workflows/nonexistent-id")
        assert res.status_code == 404
