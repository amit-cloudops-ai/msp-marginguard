"""Run the offline SYNTHETIC Phase D end-to-end product demonstration."""
from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from marginguard.financial.profitability import PeriodCompleteness, ProfitabilityService
from marginguard.ingestion.repository import InMemoryRepository
from marginguard.intelligence.actions import ActionCentre
from marginguard.intelligence.detection import MarginDeteriorationDetector
from marginguard.intelligence.evaluation import evaluate_investigation
from marginguard.intelligence.investigation import (
    InvestigationContext,
    ReadOnlyInvestigationTools,
)
from marginguard.intelligence.simulator import MarginRecoverySimulator, RecoveryScenario

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATA = ROOT / "data" / "synthetic"
LABEL = "SYNTHETIC"


def load_dataset(data_dir: Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    data_dir = Path(data_dir)
    records = []
    for line_number, line in enumerate((data_dir / "records.jsonl").read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        envelope = json.loads(line)
        if envelope.get("label") != LABEL:
            raise ValueError(f"record on line {line_number} is not labelled SYNTHETIC")
        entity = envelope["entity_type"]
        record = dict(envelope["record"])
        record["_entity_type"] = entity
        if record.get("tenant_id") != "demo-tenant-synthetic":
            raise ValueError(f"tenant mismatch on line {line_number}")
        if record.get("source", {}).get("system") != "marginguard_synthetic_v1":
            raise ValueError(f"non-synthetic source on line {line_number}")
        records.append(record)
    ground_truth = json.loads((data_dir / "ground_truth.json").read_text(encoding="utf-8"))
    if ground_truth.get("label") != LABEL:
        raise ValueError("ground truth is not labelled SYNTHETIC")
    return records, ground_truth


def run_demo(records: list[dict[str, Any]], ground_truth: dict[str, Any]) -> dict[str, Any]:
    if ground_truth.get("label") != LABEL:
        raise ValueError("refusing to run a demo without the SYNTHETIC label")
    tenant_id = ground_truth["tenant_id"]
    if any(
        record.get("tenant_id") != tenant_id
        or record.get("source", {}).get("system") != "marginguard_synthetic_v1"
        for record in records
    ):
        raise ValueError("offline demo accepts only tenant-matched SYNTHETIC source records")
    scenario = next(item for item in ground_truth["scenarios"] if item["scenario_id"] == "S07")
    customer_id, period = scenario["customer_id"], scenario["target_period"]
    repository = InMemoryRepository()
    repository.put_many_atomic(tenant_id, records)

    completeness = PeriodCompleteness(
        revenue=True, cloud_cost=True, labour=True, other_direct_cost=True
    )
    profitability = ProfitabilityService(repository)
    result = profitability.calculate(
        tenant_id=tenant_id, customer_id=customer_id, period=period, completeness=completeness
    )
    expected = scenario["expected_financials"]
    actual = {
        "revenue": str(result.revenue),
        "aws_direct_cost": str(result.aws_direct_cost),
        "labour_cost": str(result.labour_cost),
        "other_direct_cost": str(result.other_direct_cost),
        "gross_profit": str(result.gross_profit),
        "gross_margin_pct": str(result.gross_margin_pct),
        "completeness": result.completeness.value,
    }
    for key, expected_value in (
        ("revenue", expected["revenue"]),
        ("aws_direct_cost", expected["aws_direct_cost"]),
        ("labour_cost", expected["labour_cost"]),
        ("other_direct_cost", expected["other_direct_cost"]),
        ("gross_profit", expected["gross_profit"]),
        ("gross_margin_pct", expected["gross_margin_pct"]),
        ("completeness", expected["completeness"]),
    ):
        if actual[key] != expected_value:
            raise AssertionError(f"independent ground truth mismatch for {key}: {actual[key]} != {expected_value}")

    findings = MarginDeteriorationDetector(repository).detect(
        tenant_id=tenant_id, customer_id=customer_id, period=period
    )
    observed_rules = {finding.rule_id for finding in findings}
    expected_rules = set(scenario["expected_rule_ids"])
    if observed_rules != expected_rules:
        raise AssertionError(
            f"detector rule set differs from ground truth: expected={sorted(expected_rules)}, "
            f"observed={sorted(observed_rules)}"
        )

    fixed_time = datetime(2026, 12, 1, tzinfo=UTC)
    for finding in findings:
        repository.put_many_atomic(tenant_id, [{
            "_entity_type": "finding",
            **finding.to_record(created_at=fixed_time.isoformat().replace("+00:00", "Z")),
        }])

    tools = ReadOnlyInvestigationTools(
        repository, profitability,
        InvestigationContext(tenant_id, customer_id, period, "synthetic-demo-operator"),
        completeness,
    )
    margin_summary = tools.margin_summary()
    tools.cost_breakdown()
    tools.labour_summary()
    tools.historical_baseline()
    reference_findings = []
    for finding in findings:
        evidence_ids = [item for item in finding.source_record_ids if item in tools.evidence_ids][:10]
        if not evidence_ids:
            raise AssertionError(f"finding {finding.finding_id} has no tool-returned evidence")
        reference_findings.append({
            "title": finding.title,
            "explanation": finding.summary,
            "severity": finding.severity,
            "confidence": "high" if finding.severity in {"critical", "high"} else "medium",
            "evidence_ids": evidence_ids,
            "limitations": list(finding.data_gaps),
            "related_rule_ids": [finding.rule_id],
        })
    reference_payload = {
        "summary": (
            f"{LABEL}: deterministic reference explanation for {customer_id} in {period}. "
            "This is not a Bedrock inference."
        ),
        "findings": reference_findings,
        "overall_confidence": "high" if margin_summary["completeness"] == "COMPLETE" else "medium",
        "missing_data_warnings": list(margin_summary["missing"]),
    }
    evaluation = evaluate_investigation(
        reference_payload,
        allowed_evidence_ids=tools.evidence_ids,
        expected_rules=expected_rules,
    )

    simulation = MarginRecoverySimulator().simulate(
        currency=result.currency,
        revenue=str(result.revenue),
        cloud_cost=str(result.cloud_cost),
        labour_cost=str(result.labour_cost),
        other_direct_cost=str(result.other_direct_cost),
        scenario=RecoveryScenario(
            cloud_cost_reduction_pct="10",
            labour_hours_reduction_pct="5",
        ),
    )
    if Decimal(simulation.gross_profit_delta) <= 0:
        raise AssertionError("recovery scenario must improve gross profit for the selected demonstration")

    primary_finding = findings[0]
    impact = {
        "currency": simulation.currency,
        "gross_profit_delta": simulation.gross_profit_delta,
        "direct_cost_delta": str(Decimal(simulation.scenario_direct_costs) - Decimal(simulation.baseline_direct_costs)),
    }
    if simulation.gross_margin_delta_pp is not None:
        impact["gross_margin_delta_pp"] = simulation.gross_margin_delta_pp
    action_centre = ActionCentre(repository, clock=lambda: fixed_time)
    recommendation = action_centre.create(
        tenant_id=tenant_id,
        customer_id=customer_id,
        period=period,
        title="Review cloud and engineering-efficiency recovery plan",
        description=(
            f"{LABEL}: review the deterministic simulation only. No AWS, billing, or customer changes are performed."
        ),
        evidence_ids=[primary_finding.finding_id],
        estimated_impact=impact,
        confidence="high",
        limitations=["Synthetic scenario; validate with live customer and billing data before any decision."],
        owner="Synthetic demo operator",
        actor_sub="synthetic-demo-operator",
    )
    decision = action_centre.decide(
        tenant_id=tenant_id,
        action_id=recommendation["id"],
        decision="APPROVED",
        actor_sub="synthetic-demo-operator",
        reason="Approved within the synthetic demonstration only; no external action is executed.",
    )
    audit_events = repository.list(tenant_id, "audit_event")
    return {
        "label": LABEL,
        "customer_id": customer_id,
        "period": period,
        "financials": actual,
        "expected_rules": sorted(expected_rules),
        "observed_rules": sorted(observed_rules),
        "offline_reference_investigation": evaluation,
        "offline_reference_is_bedrock_inference": False,
        "recovery_simulation": {
            "baseline_gross_profit": simulation.baseline_gross_profit,
            "scenario_gross_profit": simulation.scenario_gross_profit,
            "gross_profit_delta": simulation.gross_profit_delta,
            "gross_margin_delta_pp": simulation.gross_margin_delta_pp,
        },
        "recommendation_status": decision["status"],
        "audit_event_count": len(audit_events),
        "live_bedrock_agent_evaluation": "NOT_RUN: requires separately approved Bedrock access and invocation",
        "external_side_effects": False,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the offline SYNTHETIC MarginGuard end-to-end demo.")
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA)
    args = parser.parse_args()
    records, ground_truth = load_dataset(args.data_dir)
    print(json.dumps(run_demo(records, ground_truth), sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
