from marginguard.ingestion.repository import InMemoryRepository
from marginguard.intelligence.detection import MarginDeteriorationDetector


def row(entity, rid, **fields):
    return {"_entity_type":entity,"schema_version":"1.0","tenant_id":"t1","id":rid,
        "created_at":"2026-11-30T00:00:00Z","updated_at":"2026-11-30T00:00:00Z",
        "source":{"system":"fixture","record_id":rid},**fields}


def populated():
    repo=InMemoryRepository()
    records=[row("customer","c1",billing_currency="INR")]
    for month,amount,hours,count in [("2026-09","100","10",2),("2026-10","100","10",2),("2026-11","160","16",4)]:
        records.append(row("cost",f"aws-{month}",period=month,amount=amount,currency="INR",
            cost_category="aws_compute",allocation_scope="customer",allocation_method="direct",customer_id="c1",
            occurred_at=f"{month}-15T00:00:00Z",description="AWS compute"))
        records.append(row("labour",f"lab-{month}",customer_id="c1",period=month,hours=hours,hourly_rate="1000",
            currency="INR",approval_status="approved",work_date=f"{month}-15",work_type="engineering",
            worker_ref="worker-1",billable=True))
        for i in range(count):
            records.append(row("ticket",f"ticket-{month}-{i}",customer_id="c1",ticket_number=f"{month}-{i}",
                status="resolved",priority="P1" if month=="2026-11" and i<3 else "P3",category="incident",
                created_at_source=f"{month}-10T00:00:00Z",updated_at_source=f"{month}-11-01T00:00:00Z",is_billable=True))
        for i in range(count):
            records.append(row("sla_measurement",f"sla-{month}-{i}",customer_id="c1",policy_id="p1",
                metric="resolution_time",period=month,measured_value="120",unit="minutes",
                result="breached" if month=="2026-11" else "met",measured_at=f"{month}-20T00:00:00Z"))
    records.append(row("contract","contract-1",customer_id="c1",status="active",service_start="2025-01-01",service_end=None,included_hours_per_period="12",
        included_hours_period="monthly",contract_number="C1"))
    records.append(row("cost","shared-1",period="2026-11",amount="50",currency="INR",cost_category="aws_storage",
        allocation_scope="unallocated",allocation_method="unallocated",customer_id=None,
        occurred_at="2026-11-15T00:00:00Z",description="Shared AWS storage"))
    repo.put_many_atomic("t1",records)
    return repo


def test_detector_emits_all_required_rule_families_with_evidence():
    findings=MarginDeteriorationDetector(populated()).detect(tenant_id="t1",customer_id="c1",period="2026-11")
    rules={f.rule_id for f in findings}
    assert {"AWS_COST_SPIKE","LABOUR_HOURS_SPIKE","REPEATED_MAJOR_INCIDENTS","TICKET_VOLUME_GROWTH",
        "SLA_BREACH_CLUSTER","SLA_WORKLOAD_GROWTH","CONTRACT_WORKLOAD_MISMATCH","UNALLOCATED_SHARED_COST"} <= rules
    for finding in findings:
        assert finding.finding_id and finding.source_record_ids
        assert finding.period=="2026-11"
        assert finding.severity in {"low","medium","high","critical"}
        assert finding.calculation


def test_detector_does_not_create_spike_alert_without_enough_baseline_periods():
    repo=InMemoryRepository()
    repo.put_many_atomic("t1",[row("customer","c1",billing_currency="INR"),row("cost","one",period="2026-11",amount="900",currency="INR",
        cost_category="aws_compute",allocation_scope="customer",allocation_method="direct",customer_id="c1",
        occurred_at="2026-11-01T00:00:00Z",description="AWS")])
    findings=MarginDeteriorationDetector(repo).detect(tenant_id="t1",customer_id="c1",period="2026-11")
    assert "AWS_COST_SPIKE" not in {f.rule_id for f in findings}


def test_detector_rejects_invalid_period_and_tenant_context():
    detector=MarginDeteriorationDetector(InMemoryRepository())
    import pytest
    with pytest.raises(ValueError):
        detector.detect(tenant_id="t1",customer_id="c1",period="2026-13")
