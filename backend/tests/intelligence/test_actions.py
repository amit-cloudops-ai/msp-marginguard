from datetime import UTC, datetime, timedelta

import pytest

from marginguard.ingestion.repository import InMemoryRepository
from marginguard.intelligence.actions import ActionCentre, ActionError


def record(entity, rid):
    return {"_entity_type":entity,"schema_version":"1.0","tenant_id":"t1","id":rid,
        "created_at":"2026-11-30T00:00:00Z","updated_at":"2026-11-30T00:00:00Z",
        "source":{"system":"fixture","record_id":rid},"evidence_type":"manual_note","subject_type":"customer",
        "subject_id":"c1","observed_at":"2026-11-30T00:00:00Z","captured_at":"2026-11-30T00:00:00Z",
        "source_system":"fixture","source_record_id":rid,"integrity_status":"verified","visibility":"tenant","summary":"Evidence"}


def test_recommendation_requires_tenant_evidence_and_human_decision_is_immutable():
    repo=InMemoryRepository()
    repo.put_many_atomic("t1",[record("customer","c1"),record("evidence","ev1")])
    now=[datetime(2026,11,30,tzinfo=UTC)]
    centre=ActionCentre(repo,lambda:now[0])
    action=centre.create(tenant_id="t1",customer_id="c1",period="2026-11",title="Review cloud spend",
        description="Review service usage",evidence_ids=["ev1"],estimated_impact={"currency":"INR","gross_profit_delta":"5000"},
        confidence="medium",limitations=["Estimate"],owner="operator",actor_sub="user-1")
    assert action["status"]=="PENDING"
    now[0]+=timedelta(seconds=1)
    decided=centre.decide(tenant_id="t1",action_id=action["id"],decision="APPROVED",actor_sub="user-2",reason="Reviewed")
    assert decided["status"]=="APPROVED"
    assert len(repo.list("t1","audit_event"))==2
    assert len(repo.list("t1","recommendation_decision"))==1
    with pytest.raises(ActionError,match="immutable decision"):
        centre.decide(tenant_id="t1",action_id=action["id"],decision="REJECTED",actor_sub="user-2",reason="Changed")


def test_recommendation_rejects_cross_tenant_or_missing_evidence():
    centre=ActionCentre(InMemoryRepository())
    centre.repository.put_many_atomic("t1",[{"_entity_type":"customer","schema_version":"1.0","tenant_id":"t1","id":"c1","created_at":"2026-11-30T00:00:00Z","updated_at":"2026-11-30T00:00:00Z","source":{"system":"fixture","record_id":"c1"}}])
    with pytest.raises(ActionError,match="evidence ID"):
        centre.create(tenant_id="t1",customer_id="c1",period="2026-11",title="Test",
            description="Test",evidence_ids=["not-here"],estimated_impact={"currency":"INR","gross_profit_delta":"0"},confidence="low",
            limitations=[],owner="x",actor_sub="u")
