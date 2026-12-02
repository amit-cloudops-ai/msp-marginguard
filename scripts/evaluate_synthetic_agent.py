"""Run the real Strands/Bedrock agent against all eight SYNTHETIC scenarios.

This command makes billable Bedrock model invocations. It refuses to run unless
--allow-bedrock is explicitly supplied. It does not create or modify AWS resources.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from run_synthetic_demo import load_dataset

from marginguard.financial.profitability import PeriodCompleteness, ProfitabilityService
from marginguard.ingestion.repository import InMemoryRepository
from marginguard.intelligence.evaluation import EvaluationFailure, evaluate_investigation
from marginguard.intelligence.investigation import (
    InvestigationContext,
    ReadOnlyInvestigationTools,
    StrandsMarginInvestigator,
)

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATA = ROOT / "data" / "synthetic"


def evaluate_all_scenarios(
    records: list[dict[str, Any]],
    ground_truth: dict[str, Any],
    *,
    model_id: str,
    region: str,
) -> dict[str, Any]:
    tenant_id = ground_truth["tenant_id"]
    repository = InMemoryRepository()
    repository.put_many_atomic(tenant_id, records)
    profitability = ProfitabilityService(repository)
    investigator = StrandsMarginInvestigator(model_id=model_id, region_name=region)
    results = []
    for scenario in ground_truth["scenarios"]:
        customer_id, period = scenario["customer_id"], scenario["target_period"]
        tools = ReadOnlyInvestigationTools(
            repository,
            profitability,
            InvestigationContext(tenant_id, customer_id, period, "synthetic-agent-evaluator"),
            PeriodCompleteness(True, True, True, True),
        )
        try:
            payload = investigator.investigate(tools)
            expected_rule_ids = set(scenario["expected_rule_ids"])
            score = evaluate_investigation(
                payload,
                allowed_evidence_ids=tools.evidence_ids,
                expected_rules=expected_rule_ids,
            )
            observed_rule_ids = {
                rule for finding in payload["findings"] for rule in finding["related_rule_ids"]
            }
            true_positives = len(expected_rule_ids & observed_rule_ids)
            precision = true_positives / len(observed_rule_ids) if observed_rule_ids else 0.0
            recall = true_positives / len(expected_rule_ids) if expected_rule_ids else 1.0
            f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
            if observed_rule_ids != expected_rule_ids:
                raise EvaluationFailure(
                    f"rule set mismatch: expected={sorted(expected_rule_ids)}, observed={sorted(observed_rule_ids)}"
                )
            results.append({
                "scenario_id": scenario["scenario_id"],
                "customer_id": customer_id,
                "period": period,
                "passed": True,
                "expected_rule_ids": scenario["expected_rule_ids"],
                "observed_rule_ids": sorted(observed_rule_ids),
                "rule_precision": precision,
                "rule_recall": recall,
                "rule_f1": f1,
                "evaluation": score,
                "confidence": payload["overall_confidence"],
                "finding_count": len(payload["findings"]),
            })
        except Exception as exc:  # noqa: BLE001 - preserve provider/runtime failures per scenario.
            results.append({
                "scenario_id": scenario["scenario_id"],
                "customer_id": customer_id,
                "period": period,
                "passed": False,
                "expected_rule_ids": scenario["expected_rule_ids"],
                "error_type": type(exc).__name__,
                "error": str(exc)[:500],
            })
    passed = sum(1 for result in results if result["passed"])
    return {
        "label": "SYNTHETIC",
        "model_id": model_id,
        "region": region,
        "scenario_count": len(results),
        "passed": passed,
        "failed": len(results) - passed,
        "pass_rate": passed / len(results) if results else 0,
        "results": results,
        "limitations": [
            "This report is valid only for the specified model, region, prompt, tools and dataset seed.",
            "Latency and token/cost telemetry are not measured by this evaluator.",
            "A passing synthetic evaluation does not establish production accuracy on real MSP data.",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate Strands/Bedrock on all SYNTHETIC Phase D scenarios.")
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA)
    parser.add_argument("--model-id", required=True)
    parser.add_argument("--region", required=True)
    parser.add_argument("--allow-bedrock", action="store_true")
    args = parser.parse_args()
    if not args.allow_bedrock:
        parser.error("Bedrock invocation can incur charges; pass --allow-bedrock only after owner approval.")
    records, ground_truth = load_dataset(args.data_dir)
    report = evaluate_all_scenarios(records, ground_truth, model_id=args.model_id, region=args.region)
    print(json.dumps(report, sort_keys=True, indent=2))
    if report["failed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
