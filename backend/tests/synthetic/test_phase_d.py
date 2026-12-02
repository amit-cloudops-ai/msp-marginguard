from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest

from marginguard.financial.profitability import (
    PeriodCompleteness,
    ProfitabilityService,
)
from marginguard.ingestion.repository import InMemoryRepository
from marginguard.intelligence.detection import MarginDeteriorationDetector
from scripts.generate_synthetic import PERIODS, TENANT_ID, generate_dataset, write_dataset
from scripts.run_synthetic_demo import run_demo


COMPLETE = PeriodCompleteness(True, True, True, True)


def seeded_repository(seed: int = 20261202):
    records, truth = generate_dataset(seed)
    repository = InMemoryRepository()
    repository.put_many_atomic(TENANT_ID, [
        {**envelope["record"], "_entity_type": envelope["entity_type"]}
        for envelope in records
    ])
    return repository, records, truth


def test_dataset_has_ten_customers_six_months_and_all_required_record_families():
    records, truth = generate_dataset()
    counts = {}
    for envelope in records:
        assert envelope["label"] == "SYNTHETIC"
        counts[envelope["entity_type"]] = counts.get(envelope["entity_type"], 0) + 1
    assert counts["customer"] == 10
    assert counts["contract"] == 10
    assert counts["revenue"] == 60
    assert counts["cost"] >= 241
    assert counts["labour"] >= 120
    assert counts["ticket"] >= 180
    assert counts["sla_policy"] == 10
    assert counts["sla_measurement"] >= 120
    assert counts["evidence"] == 60
    assert truth["label"] == "SYNTHETIC"
    assert truth["periods"] == list(PERIODS)
    assert truth["scenario_count"] == 8


def test_generation_is_byte_deterministic_for_a_fixed_seed(tmp_path: Path):
    records_a, truth_a = generate_dataset(7)
    records_b, truth_b = generate_dataset(7)
    out_a, out_b = tmp_path / "a", tmp_path / "b"
    manifest_a = write_dataset(out_a, records_a, truth_a)
    manifest_b = write_dataset(out_b, records_b, truth_b)
    assert manifest_a == manifest_b
    for filename in ("records.jsonl", "ground_truth.json", "manifest.json"):
        assert (out_a / filename).read_bytes() == (out_b / filename).read_bytes()


def test_different_seed_changes_the_dataset_but_preserves_shape():
    records_a, truth_a = generate_dataset(1)
    records_b, truth_b = generate_dataset(2)
    assert records_a != records_b
    assert truth_a["scenario_count"] == truth_b["scenario_count"] == 8
    assert truth_a["periods"] == truth_b["periods"]


def test_all_complete_financial_fixtures_match_independent_ground_truth():
    repository, _, truth = seeded_repository()
    service = ProfitabilityService(repository)
    for expected in truth["expected_financials"]:
        result = service.calculate(
            tenant_id=TENANT_ID,
            customer_id=expected["customer_id"],
            period=expected["period"],
            completeness=COMPLETE,
        )
        assert result.revenue == Decimal(expected["revenue"])
        if expected["completeness"] == "COMPLETE":
            assert result.completeness.value == "COMPLETE"
            assert result.aws_direct_cost == Decimal(expected["aws_direct_cost"])
            assert result.labour_cost == Decimal(expected["labour_cost"])
            assert result.other_direct_cost == Decimal(expected["other_direct_cost"])
            assert result.gross_profit == Decimal(expected["gross_profit"])
            assert result.gross_margin_pct == Decimal(expected["gross_margin_pct"])
        else:
            assert result.completeness.value == "INCOMPLETE"
            assert result.gross_profit is None
            assert set(result.missing) == set(expected["missing_components"])


def test_scenario_eight_is_known_negative_margin_before_unallocated_period():
    repository, _, truth = seeded_repository()
    scenario = next(row for row in truth["scenarios"] if row["scenario_id"] == "S08")
    expected = scenario["expected_financials"]
    assert expected["completeness"] == "COMPLETE"
    assert Decimal(expected["gross_profit"]) < 0
    result = ProfitabilityService(repository).calculate(
        tenant_id=TENANT_ID,
        customer_id=scenario["customer_id"],
        period=scenario["target_period"],
        completeness=COMPLETE,
    )
    assert result.gross_profit == Decimal(expected["gross_profit"])
    assert result.gross_margin_pct < 0


def test_unallocated_shared_cost_and_pending_timesheet_never_become_zero():
    repository, _, truth = seeded_repository()
    final_period = truth["periods"][-1]
    customer = ProfitabilityService(repository).calculate(
        tenant_id=TENANT_ID, customer_id="cust-06", period=final_period, completeness=COMPLETE
    )
    assert customer.completeness.value == "INCOMPLETE"
    assert {"cloud_cost", "other_direct_cost"}.issubset(customer.missing)
    pending = ProfitabilityService(repository).calculate(
        tenant_id=TENANT_ID, customer_id="cust-10", period=final_period, completeness=COMPLETE
    )
    assert pending.completeness.value == "INCOMPLETE"
    assert "labour_cost" in pending.missing
    assert pending.labour_cost is None


@pytest.mark.parametrize("scenario_id", ["S01", "S02", "S03", "S04", "S05", "S06", "S07", "S08"])
def test_each_planted_scenario_emits_its_expected_deterministic_rules(scenario_id: str):
    repository, _, truth = seeded_repository()
    scenario = next(row for row in truth["scenarios"] if row["scenario_id"] == scenario_id)
    findings = MarginDeteriorationDetector(repository).detect(
        tenant_id=TENANT_ID,
        customer_id=scenario["customer_id"],
        period=scenario["target_period"],
    )
    observed = {finding.rule_id for finding in findings}
    assert set(scenario["expected_rule_ids"]).issubset(observed)


def test_offline_demo_completes_financial_investigation_simulation_and_approval():
    _, records, truth = seeded_repository()
    report = run_demo(
        [{**item["record"], "_entity_type": item["entity_type"]} for item in records],
        truth,
    )
    assert report["label"] == "SYNTHETIC"
    assert report["offline_reference_investigation"]["schema_valid"] is True
    assert report["offline_reference_investigation"]["evidence_valid"] is True
    assert report["offline_reference_is_bedrock_inference"] is False
    assert Decimal(report["recovery_simulation"]["gross_profit_delta"]) > 0
    assert report["recommendation_status"] == "APPROVED"
    assert report["audit_event_count"] == 2
    assert report["external_side_effects"] is False
    assert report["live_bedrock_agent_evaluation"].startswith("NOT_RUN")


def test_writer_emits_manifest_hashes_and_synthetic_label(tmp_path: Path):
    records, truth = generate_dataset()
    manifest = write_dataset(tmp_path, records, truth)
    assert manifest["label"] == "SYNTHETIC"
    assert manifest["record_count"] == len(records)
    assert len(manifest["records_sha256"]) == 64
    assert len(manifest["ground_truth_sha256"]) == 64
    loaded = json.loads((tmp_path / "ground_truth.json").read_text(encoding="utf-8"))
    assert loaded["label"] == "SYNTHETIC"


def test_demo_refuses_unlabelled_ground_truth():
    _, records, truth = seeded_repository()
    truth["label"] = "LIVE"
    with pytest.raises(ValueError, match="SYNTHETIC"):
        run_demo(records, truth)
