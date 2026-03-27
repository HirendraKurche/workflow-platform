"""
LLM Explainability Service
---------------------------
Feeds the audit trail into Gemini and gets back a plain-English
business-friendly explanation of the decision.

This is the "wow factor" endpoint for ScoreMe's LLM focus.
"""
from typing import List
from app.config import settings
from app.models.db_models import AuditLog


def generate_explanation(audit_logs: List[AuditLog], payload: dict) -> str:
    """
    Sends audit trail to Gemini API.
    Falls back to a rule-based explanation if no API key is configured.
    """
    if not settings.GEMINI_API_KEY:
        return _fallback_explanation(audit_logs, payload)

    try:
        import google.generativeai as genai
        genai.configure(api_key=settings.GEMINI_API_KEY)
        model = genai.GenerativeModel("gemini-1.5-flash")

        audit_summary = [
            {
                "event": log.event_type,
                "rule": log.rule_name,
                "result": log.rule_result,
                "status_change": f"{log.old_status} → {log.new_status}" if log.old_status else None,
                "details": log.details,
                "time": log.timestamp.isoformat(),
            }
            for log in audit_logs
        ]

        prompt = f"""You are a compliance officer explaining a financial workflow decision.

Input data submitted:
{payload}

System audit trail (in order):
{audit_summary}

Write a concise, business-friendly explanation (3–5 sentences) covering:
1. What was submitted
2. Which rules were evaluated and what each found
3. The final decision and why

Use plain English. Do not use technical jargon. Do not mention JSON or databases."""

        response = model.generate_content(prompt)
        return response.text

    except Exception as e:
        return _fallback_explanation(audit_logs, payload) + f"\n\n(LLM unavailable: {str(e)})"


def _fallback_explanation(audit_logs: List[AuditLog], payload: dict) -> str:
    """Rule-based explanation when Gemini is not available."""
    lines = ["Decision Explanation (rule-based summary):"]

    rule_events = [log for log in audit_logs if log.event_type == "RULE_EVALUATED"]
    state_events = [log for log in audit_logs if log.event_type == "STATE_CHANGED"]

    final_status = None
    for log in reversed(state_events):
        if log.new_status not in ("SUBMITTED", "PROCESSING"):
            final_status = log.new_status
            break

    lines.append(f"\nFinal decision: {final_status or 'UNKNOWN'}")
    lines.append(f"\nRules evaluated ({len(rule_events)} total):")

    for rule in rule_events:
        details = rule.details or {}
        reason = details.get("reason", "")
        lines.append(f"  - {rule.rule_name}: {rule.rule_result} — {reason}")

    return "\n".join(lines)
