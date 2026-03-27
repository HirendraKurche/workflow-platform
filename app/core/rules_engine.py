"""
Rules Engine
------------
Reads the workflow config JSON and evaluates each rule against the incoming payload.
Supports: threshold_check, mandatory_field, enum_check, conditional_branch, external_api_check.

Adding a new rule type = add one method here. Zero changes elsewhere.
"""
from typing import Any, Dict, List, Tuple
from app.models.schemas import RuleResult
from app.services.mock_external import call_external_dependency


class RulesEngine:

    def evaluate(self, rules: List[Dict], payload: Dict) -> Tuple[List[RuleResult], str]:
        """
        Evaluate all rules in order. Returns (results_list, final_decision).
        Decision: APPROVED | REJECTED | MANUAL_REVIEW
        """
        results: List[RuleResult] = []
        final_decision = "APPROVED"

        for rule in rules:
            result = self._evaluate_single(rule, payload)
            results.append(result)

            if result.result == "FAIL":
                action = rule.get("on_fail", "reject").upper()
                if action == "REJECT":
                    final_decision = "REJECTED"
                    break                     # stop processing on hard reject
                elif action == "MANUAL_REVIEW":
                    final_decision = "MANUAL_REVIEW"
                    # continue evaluating remaining rules

        return results, final_decision

    # ── Rule dispatchers ──────────────────────────────────────────────────────

    def _evaluate_single(self, rule: Dict, payload: Dict) -> RuleResult:
        rule_type = rule.get("type")
        name = rule.get("name", rule_type)

        dispatchers = {
            "threshold_check": self._threshold_check,
            "mandatory_field": self._mandatory_field,
            "enum_check": self._enum_check,
            "conditional_branch": self._conditional_branch,
            "external_api_check": self._external_api_check,
        }

        handler = dispatchers.get(rule_type)
        if not handler:
            return RuleResult(rule_name=name, result="SKIP", reason=f"Unknown rule type: {rule_type}")

        return handler(name, rule, payload)

    # ── Rule implementations ──────────────────────────────────────────────────

    def _threshold_check(self, name: str, rule: Dict, payload: Dict) -> RuleResult:
        field = rule["field"]
        value = payload.get(field)

        if value is None:
            return RuleResult(rule_name=name, result="FAIL", reason=f"Field '{field}' not found in payload")

        min_val = rule.get("min")
        max_val = rule.get("max")

        if min_val is not None and value < min_val:
            return RuleResult(
                rule_name=name, result="FAIL",
                reason=f"{field} = {value} is below minimum {min_val}",
                input_value=value, threshold=min_val
            )
        if max_val is not None and value > max_val:
            return RuleResult(
                rule_name=name, result="FAIL",
                reason=f"{field} = {value} exceeds maximum {max_val}",
                input_value=value, threshold=max_val
            )

        return RuleResult(
            rule_name=name, result="PASS",
            reason=f"{field} = {value} within acceptable range",
            input_value=value
        )

    def _mandatory_field(self, name: str, rule: Dict, payload: Dict) -> RuleResult:
        field = rule["field"]
        value = payload.get(field)

        if value is None or value == "":
            return RuleResult(rule_name=name, result="FAIL", reason=f"Mandatory field '{field}' is missing")

        return RuleResult(rule_name=name, result="PASS", reason=f"Mandatory field '{field}' present")

    def _enum_check(self, name: str, rule: Dict, payload: Dict) -> RuleResult:
        field = rule["field"]
        allowed = rule.get("allowed_values", [])
        value = payload.get(field)

        if value not in allowed:
            return RuleResult(
                rule_name=name, result="FAIL",
                reason=f"{field} = '{value}' not in allowed values {allowed}",
                input_value=value
            )

        return RuleResult(rule_name=name, result="PASS", reason=f"{field} = '{value}' is valid")

    def _conditional_branch(self, name: str, rule: Dict, payload: Dict) -> RuleResult:
        """
        Evaluates a sub-rule only if a condition is met.
        E.g.: if loan_amount > 1000000, then credit_score must be >= 750
        """
        condition_field = rule["condition_field"]
        condition_value = payload.get(condition_field)
        condition_op = rule.get("condition_operator", "gte")
        condition_threshold = rule.get("condition_threshold")

        condition_met = self._compare(condition_value, condition_op, condition_threshold)

        if not condition_met:
            return RuleResult(rule_name=name, result="SKIP", reason="Condition not met, rule skipped")

        # Condition is met — evaluate the sub-rule
        sub_rule = rule.get("then_rule", {})
        if sub_rule:
            return self._evaluate_single(sub_rule, payload)

        return RuleResult(rule_name=name, result="PASS", reason="Condition met, no sub-rule defined")

    def _external_api_check(self, name: str, rule: Dict, payload: Dict) -> RuleResult:
        """
        Calls the mock external dependency with retry logic.
        """
        endpoint = rule.get("endpoint", "default")
        result = call_external_dependency(endpoint, payload)

        if result.get("status") == "verified":
            return RuleResult(rule_name=name, result="PASS", reason=f"External check '{endpoint}' passed")

        return RuleResult(
            rule_name=name, result="FAIL",
            reason=f"External check '{endpoint}' failed: {result.get('reason', 'unknown')}",
        )

    # ── Helpers ───────────────────────────────────────────────────────────────

    @staticmethod
    def _compare(value: Any, operator: str, threshold: Any) -> bool:
        ops = {
            "gt": lambda a, b: a > b,
            "gte": lambda a, b: a >= b,
            "lt": lambda a, b: a < b,
            "lte": lambda a, b: a <= b,
            "eq": lambda a, b: a == b,
        }
        fn = ops.get(operator)
        if fn is None or value is None:
            return False
        return fn(value, threshold)
