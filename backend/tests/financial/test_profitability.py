# ruff: noqa: I001
from datetime import UTC, datetime
from decimal import Context, Decimal as D, localcontext

import pytest

from marginguard.financial.ledger import CostCorrectionService, SharedCostAllocationService
from marginguard.financial.profitability import PeriodCompleteness, ProfitabilityService
from marginguard.ingestion.repository import InMemoryRepository


NOW = "2026-11-30T12:00:00Z"


def record(entity, record_id, **fields):
    return {
        "schema_version": "1.0", "tenant_id": "tenant-a", "id": record_id,
        "created_at": NOW, "updated_at": NOW,
        "source": {"system": "fixture", "record_id": record_id, "retrieved_at": NOW},
        **fields, "_entity_type": entity,
    }


def seed():
    repo = InMemoryRepository()
    customer = record(
        "customer", "cust-1", customer_code="ACME", legal_name="Acme Pvt Ltd",
        display_name="Acme", status="active", billing_currency="INR", timezone="Asia/Kolkata",
    )
    contract = record(
        "contract", "contract-1", customer_id="cust-1", contract_number="C-1",
        status="active", service_start="2026-01-01", service_end=None,
        billing_model="fixed", currency="INR", recurring_revenue="12000",
        revenue_period="monthly", services=[{"service_code":"managed","name":"Managed services"}],
        cost_allocation_policy="direct_only",
    )
    repo.put_many_atomic("tenant-a", [customer, contract])
    return repo


def cost(repo, cost_id, amount, *, scope="customer", customer_id="cust-1", category="aws_compute", **extra):
    return record(
        "cost", cost_id, customer_id=customer_id, period="2026-11",
        occurred_at="2026-11-01T00:00:00Z", cost_category=category,
        amount=str(amount), currency="INR", allocation_scope=scope,
        allocation_method="direct" if scope == "customer" else "manual" if scope == "shared" else "unallocated",
        description="fixture cost", **extra,
    )


def complete():
    return PeriodCompleteness(True, True, True, True)


def test_customer_profitability_aggregates_contract_aws_labour_and_other_costs():
    repo = seed()
    repo.put_many_atomic("tenant-a", [
        cost(repo, "aws-1", "500", aws_account_id="123456789012", aws_service="Amazon EC2",
             cost_basis="UnblendedCost"),
        cost(repo, "other-1", "100", category="software"),
        record("labour", "labour-1", customer_id="cust-1", worker_ref="worker-1",
               work_date="2026-11-10", period="2026-11", work_type="engineering",
               hours="2", hourly_rate="100", currency="INR", billable=True,
               approval_status="approved"),
    ])
    result = ProfitabilityService(repo).calculate(
        tenant_id="tenant-a", customer_id="cust-1", period="2026-11", completeness=complete()
    )
    assert result.contract_value == D(12000)
    assert result.revenue == D(12000)
    assert result.aws_direct_cost == D(500)
    assert result.labour_cost == D(200)
    assert result.other_direct_cost == D(100)
    assert result.direct_costs == D(800)
    assert result.gross_profit == D(11200)
    with localcontext(Context(prec=34)):
        expected_margin = D(11200) / D(12000) * D(100)
    assert result.gross_margin_pct == expected_margin
    assert result.cost_to_serve == D(800)
    assert result.completeness.value == "COMPLETE"
    assert len(result.input_fingerprint) == 64


def test_missing_source_completeness_is_not_silently_zero():
    repo = seed()
    result = ProfitabilityService(repo).calculate(
        tenant_id="tenant-a", customer_id="cust-1", period="2026-11",
        completeness=PeriodCompleteness(revenue=True),
    )
    assert result.revenue == D(12000)
    assert result.cloud_cost is None
    assert result.labour_cost is None
    assert result.other_direct_cost is None
    assert result.completeness.value == "INCOMPLETE"
    assert set(result.missing) == {"cloud_cost", "labour_cost", "other_direct_cost"}


def test_unallocated_aws_spend_is_excluded_and_marks_cloud_incomplete():
    repo = seed()
    repo.put_many_atomic("tenant-a", [cost(
        repo, "aws-unallocated", "900", scope="unallocated", customer_id=None,
        category="aws_compute",
        aws_account_id="123456789012", aws_service="Amazon EC2", cost_basis="UnblendedCost",
    )])
    result = ProfitabilityService(repo).calculate(
        tenant_id="tenant-a", customer_id="cust-1", period="2026-11", completeness=complete()
    )
    assert result.cloud_cost is None
    assert "cloud_cost" in result.missing
    assert result.aws_direct_cost is None


def test_shared_cost_allocation_is_materialized_and_reconciles_exactly():
    repo = seed()
    second = record(
        "customer", "cust-2", customer_code="BETA", legal_name="Beta Pvt Ltd",
        display_name="Beta", status="active", billing_currency="INR", timezone="Asia/Kolkata",
    )
    repo.put_many_atomic("tenant-a", [second])
    repo.put_many_atomic("tenant-a", [cost(repo, "shared-1", "100.01", scope="shared", customer_id=None)])
    result = SharedCostAllocationService(repo, lambda: datetime(2026, 11, 30, tzinfo=UTC)).allocate(
        tenant_id="tenant-a", shared_cost_id="shared-1", allocation_version="v1",
        weights={"cust-1": "1", "cust-2": "1"}, actor_sub="admin-sub",
        allocation_method="equal_share",
    )
    assert D(result["allocated_amount"]) == D("100.01")
    allocations = [r for r in repo.list("tenant-a", "cost") if r["id"].startswith("alloc_")]
    assert sum((D(r["amount"]) for r in allocations), D(0)) == D("100.01")
    assert len(allocations) == 2
    assert allocations[0]["allocation_method"] == "manual"
    assert allocations[0]["allocation_policy"] == "equal_share"
    assert SharedCostAllocationService(repo).allocate(
        tenant_id="tenant-a", shared_cost_id="shared-1", allocation_version="v1",
        weights={"cust-1": "1", "cust-2": "1"}, actor_sub="admin-sub",
        allocation_method="equal_share",
    )["inserted"] == 0


def test_cost_correction_appends_reversal_replacement_and_evidence():
    repo = seed()
    original = cost(repo, "original-1", "100", aws_account_id="123456789012",
                    aws_service="Amazon EC2", cost_basis="UnblendedCost")
    repo.put_many_atomic("tenant-a", [original])
    service = CostCorrectionService(repo, lambda: datetime(2026, 11, 30, tzinfo=UTC))
    result = service.correct(
        tenant_id="tenant-a", original_cost_id="original-1", replacement_amount="80",
        reason="Provider revised usage charge", actor_sub="admin-sub", correction_id="corr-001",
    )
    assert result["status"] == "applied"
    costs = repo.list("tenant-a", "cost")
    assert sum((D(r["amount"]) for r in costs if r["customer_id"] == "cust-1"), D(0)) == D(80)
    evidence = repo.get("tenant-a", "evidence", result["evidence_id"])
    assert evidence["extracted_fields"]["old_amount"] == "100"
    assert evidence["extracted_fields"]["new_amount"] == "80"
    again = service.correct(
        tenant_id="tenant-a", original_cost_id="original-1", replacement_amount="80",
        reason="Provider revised usage charge", actor_sub="admin-sub", correction_id="corr-001",
    )
    assert again["status"] == "already_applied"


def test_correction_supports_shared_cost_and_rejects_unchanged_amount():
    repo = seed()
    repo.put_many_atomic("tenant-a", [cost(repo, "shared-1", "100", scope="shared", customer_id=None)])
    result = CostCorrectionService(repo).correct(
        tenant_id="tenant-a", original_cost_id="shared-1", replacement_amount="80",
        reason="provider adjustment", actor_sub="admin", correction_id="c1",
    )
    assert result["status"] == "applied"
    repo.put_many_atomic("tenant-a", [cost(repo, "direct-1", "100")])
    with pytest.raises(ValueError, match="unchanged"):
        CostCorrectionService(repo).correct(
            tenant_id="tenant-a", original_cost_id="direct-1", replacement_amount="100",
            reason="fix", actor_sub="admin", correction_id="c2",
        )


def test_trend_returns_chronological_results_and_caps_periods():
    repo = seed()
    service = ProfitabilityService(repo)
    result = service.trend(
        tenant_id="tenant-a", customer_id="cust-1",
        periods=("2026-11", "2026-09", "2026-10"),
        completeness_by_period={p: complete() for p in ("2026-09", "2026-10", "2026-11")},
    )
    assert [r.period for r in result] == ["2026-09", "2026-10", "2026-11"]
    with pytest.raises(ValueError):
        service.trend(tenant_id="tenant-a", customer_id="cust-1", periods=tuple(["2026-01"] * 25),
                      completeness_by_period={})


def test_profitability_calculation_is_persisted_as_immutable_evidence():
    repo = seed()
    service = ProfitabilityService(repo)
    result = service.calculate_and_record(
        tenant_id="tenant-a", customer_id="cust-1", period="2026-11",
        completeness=complete(), actor_sub="operator-sub",
    )
    evidence = repo.list("tenant-a", "evidence")
    assert len(evidence) == 1
    assert evidence[0]["source_record_id"] == result.input_fingerprint
    assert evidence[0]["extracted_fields"]["calc_version"] == str(result.calc_version)
    again = service.calculate_and_record(
        tenant_id="tenant-a", customer_id="cust-1", period="2026-11",
        completeness=complete(), actor_sub="operator-sub",
    )
    assert again.input_fingerprint == result.input_fingerprint
    assert len(repo.list("tenant-a", "evidence")) == 1


def test_contract_revenue_is_prorated_for_partial_service_month():
    repo = seed()
    contract = repo.get("tenant-a", "contract", "contract-1")
    contract["service_start"] = "2026-11-16"
    repo._records[("tenant-a", "contract", "contract-1")] = contract
    result = ProfitabilityService(repo).calculate(
        tenant_id="tenant-a", customer_id="cust-1", period="2026-11", completeness=complete()
    )
    assert result.revenue == D(12000) * D(15) / D(30)


def test_non_monthly_variable_contract_revenue_is_incomplete():
    repo = seed()
    contract = repo.get("tenant-a", "contract", "contract-1")
    contract["revenue_period"] = "variable"
    repo._records[("tenant-a", "contract", "contract-1")] = contract
    result = ProfitabilityService(repo).calculate(
        tenant_id="tenant-a", customer_id="cust-1", period="2026-11", completeness=complete()
    )
    assert result.completeness.value == "INCOMPLETE"
    assert "revenue" in result.missing


def test_correcting_allocated_aws_cost_retires_old_allocation_until_reallocated():
    repo = seed()
    source = cost(
        repo, "aws-shared-source", "100", scope="unallocated", customer_id=None,
        aws_account_id="123456789012", aws_service="Amazon EC2", cost_basis="UnblendedCost",
    )
    repo.put_many_atomic("tenant-a", [source])
    allocator = SharedCostAllocationService(repo)
    allocator.allocate(
        tenant_id="tenant-a", shared_cost_id="aws-shared-source", allocation_version="v1",
        allocation_method="manual", weights={"cust-1": "100"}, actor_sub="admin",
    )
    service = ProfitabilityService(repo)
    before = service.calculate(
        tenant_id="tenant-a", customer_id="cust-1", period="2026-11", completeness=complete()
    )
    assert before.cloud_cost == D(100)
    correction = CostCorrectionService(repo).correct(
        tenant_id="tenant-a", original_cost_id="aws-shared-source",
        replacement_amount="80", reason="AWS revised charge", actor_sub="admin",
        correction_id="corr-aws-1",
    )
    pending = service.calculate(
        tenant_id="tenant-a", customer_id="cust-1", period="2026-11", completeness=complete()
    )
    assert pending.cloud_cost is None
    assert "cloud_cost" in pending.missing
    allocator.allocate(
        tenant_id="tenant-a", shared_cost_id=correction["replacement_cost_id"],
        allocation_version="v2", allocation_method="manual",
        weights={"cust-1": "80"}, actor_sub="admin",
    )
    after = service.calculate(
        tenant_id="tenant-a", customer_id="cust-1", period="2026-11", completeness=complete()
    )
    assert after.cloud_cost == D(80)
    assert after.aws_allocated_cost == D(80)
    assert after.completeness.value == "COMPLETE"


def test_variable_contract_revenue_is_recognized_from_revenue_ledger():
    repo = seed()
    contract = repo.get("tenant-a", "contract", "contract-1")
    contract["revenue_period"] = "variable"
    contract["recurring_revenue"] = "0"
    repo._records[("tenant-a", "contract", "contract-1")] = contract
    repo.put_many_atomic("tenant-a", [
        record("revenue", "revenue-1", customer_id="cust-1", contract_id="contract-1",
               period="2026-11", occurred_at="2026-11-20T10:00:00Z",
               revenue_type="usage", amount="1500", currency="INR",
               description="Usage revenue"),
    ])
    result = ProfitabilityService(repo).calculate(
        tenant_id="tenant-a", customer_id="cust-1", period="2026-11", completeness=complete()
    )
    assert result.revenue == D(1500)
    assert result.completeness.value == "COMPLETE"
    assert "revenue-1" in result.source_record_ids


def test_negative_shared_aws_credit_allocates_and_reconciles():
    repo = seed()
    repo.put_many_atomic("tenant-a", [cost(
        repo, "aws-credit", "-20.00", scope="unallocated", customer_id=None,
        category="credit", aws_account_id="123456789012", aws_service="Amazon EC2",
        cost_basis="UnblendedCost",
    )])
    result = SharedCostAllocationService(repo).allocate(
        tenant_id="tenant-a", shared_cost_id="aws-credit", allocation_version="credit-v1",
        allocation_method="equal_share", weights={"cust-1": "1"}, actor_sub="admin",
    )
    assert D(result["allocated_amount"]) == D("-20.00")
    rows = [row for row in repo.list("tenant-a", "cost") if row["id"].startswith("alloc_")]
    assert rows[0]["amount"] == "-20.00"
    assert rows[0]["cost_category"] == "credit"


def test_cross_currency_direct_cost_marks_customer_period_incomplete():
    repo = seed()
    repo.put_many_atomic("tenant-a", [record(
        "cost", "eur-cost", customer_id="cust-1", period="2026-11",
        occurred_at="2026-11-01T00:00:00Z", cost_category="software",
        amount="50", currency="EUR", allocation_scope="customer",
        allocation_method="direct", description="foreign currency cost",
    )])
    result = ProfitabilityService(repo).calculate(
        tenant_id="tenant-a", customer_id="cust-1", period="2026-11", completeness=complete()
    )
    assert result.cloud_cost is None
    assert result.other_direct_cost is None
    assert "other_direct_cost" in result.missing


def test_negative_revenue_requires_explicit_adjustment_and_reduces_net_revenue():
    repo = seed()
    repo.put_many_atomic("tenant-a", [
        record("revenue", "revenue-adjustment", customer_id="cust-1", contract_id="contract-1",
               period="2026-11", occurred_at="2026-11-25T10:00:00Z",
               revenue_type="adjustment", amount="-500", currency="INR",
               description="Customer service credit"),
    ])
    result = ProfitabilityService(repo).calculate(
        tenant_id="tenant-a", customer_id="cust-1", period="2026-11", completeness=complete()
    )
    assert result.revenue == D(11500)
