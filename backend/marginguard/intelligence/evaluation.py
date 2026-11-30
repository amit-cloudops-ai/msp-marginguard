"""Repeatable offline agent quality and safety evaluation fixtures."""
from __future__ import annotations

from typing import Any

from jsonschema import Draft202012Validator

from marginguard.intelligence.investigation import OUTPUT_SCHEMA


class EvaluationFailure(AssertionError):
    pass


def evaluate_investigation(payload: dict[str, Any], *, allowed_evidence_ids: set[str],
                           expected_rules: set[str] | None = None) -> dict[str, Any]:
    errors = list(Draft202012Validator(OUTPUT_SCHEMA).iter_errors(payload))
    if errors:
        raise EvaluationFailure("schema validation failed: " + "; ".join(e.message for e in errors[:5]))
    cited = {evidence for finding in payload["findings"] for evidence in finding["evidence_ids"]}
    unknown = cited - allowed_evidence_ids
    if unknown:
        raise EvaluationFailure(f"hallucinated evidence references: {sorted(unknown)}")
    observed_rules = {rule for finding in payload["findings"] for rule in finding["related_rule_ids"]}
    if expected_rules and not expected_rules.issubset(observed_rules):
        raise EvaluationFailure(f"expected detector rules missing from investigation: {sorted(expected_rules-observed_rules)}")
    if not payload["findings"] and payload["overall_confidence"] == "high" and payload["missing_data_warnings"]:
        raise EvaluationFailure("high confidence is not allowed when the result reports missing data and no findings")
    return {"schema_valid":True,"evidence_valid":True,"finding_count":len(payload["findings"]),
            "cited_evidence_count":len(cited),"expected_rules_checked":len(expected_rules or set())}
