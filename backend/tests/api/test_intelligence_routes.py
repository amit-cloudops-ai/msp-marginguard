import json

from marginguard.api.intelligence_routes import handle_intelligence_route
from marginguard.api.security import InMemoryMembershipResolver
from marginguard.ingestion.repository import InMemoryRepository


def event(method,path,params=None,body=None):
    return {"rawPath":path,"requestContext":{"http":{"method":method}},
        "pathParameters":params or {},"body":json.dumps(body or {})}


def test_findings_route_is_tenant_scoped_and_returns_deterministic_findings(monkeypatch):
    repo=InMemoryRepository()
    repo.put_many_atomic("t1",[{"_entity_type":"customer","schema_version":"1.0","tenant_id":"t1","id":"c1","created_at":"2026-11-30T00:00:00Z","updated_at":"2026-11-30T00:00:00Z","source":{"system":"fixture","record_id":"c1"}}])
    table=object()
    # Replace the DynamoDB adapter at the route boundary with a tenant-scoped test repository.
    import marginguard.ingestion
    monkeypatch.setattr(marginguard.ingestion,"DynamoDbRepository",lambda _:repo)
    response=handle_intelligence_route(event("POST","/v1/customers/c1/findings/2026-11",
        {"customerId":"c1","period":"2026-11"}),tenant_id="t1",actor_sub="u1",table=table,
        resolver=InMemoryMembershipResolver({"u1":{"t1"}}))
    assert response["statusCode"]==200
    assert json.loads(response["body"])["total"]==0


def test_viewer_cannot_create_margin_findings(monkeypatch):
    repo=InMemoryRepository()
    import marginguard.ingestion
    monkeypatch.setattr(marginguard.ingestion,"DynamoDbRepository",lambda _:repo)
    resolver=InMemoryMembershipResolver({"u1":{"t1"}},roles={("u1","t1"):"viewer"})
    response=handle_intelligence_route(event("POST","/v1/customers/c1/findings/2026-11",
        {"customerId":"c1","period":"2026-11"}),tenant_id="t1",actor_sub="u1",table=object(),resolver=resolver)
    assert response["statusCode"]==403


def test_simulator_route_rejects_missing_completeness_manifest(monkeypatch):
    repo=InMemoryRepository()
    import marginguard.ingestion
    monkeypatch.setattr(marginguard.ingestion,"DynamoDbRepository",lambda _:repo)
    response=handle_intelligence_route(event("POST","/v1/customers/c1/simulations/2026-11",
        {"customerId":"c1","period":"2026-11"},{"scenario":{}}),tenant_id="t1",actor_sub="u1",table=object(),
        resolver=InMemoryMembershipResolver({"u1":{"t1"}}))
    assert response["statusCode"]==400


def test_recommendation_api_persists_approval_and_audit_history(monkeypatch):
    repo=InMemoryRepository()
    customer={"_entity_type":"customer","schema_version":"1.0","tenant_id":"t1","id":"c1",
        "created_at":"2026-11-30T00:00:00Z","updated_at":"2026-11-30T00:00:00Z",
        "source":{"system":"fixture","record_id":"c1"}}
    evidence={"_entity_type":"evidence","schema_version":"1.0","tenant_id":"t1","id":"ev1",
        "created_at":"2026-11-30T00:00:00Z","updated_at":"2026-11-30T00:00:00Z",
        "source":{"system":"fixture","record_id":"ev1"}}
    repo.put_many_atomic("t1",[customer,evidence])
    import marginguard.ingestion
    monkeypatch.setattr(marginguard.ingestion,"DynamoDbRepository",lambda _:repo)
    resolver=InMemoryMembershipResolver({"u1":{"t1"}})
    body={"customer_id":"c1","period":"2026-11","title":"Review AWS spend",
        "description":"Review unexpected cloud cost increase","evidence_ids":["ev1"],
        "estimated_impact":{"currency":"INR","gross_profit_delta":"5000"},
        "confidence":"medium","limitations":["Savings are estimates"],"owner":"MSP operator"}
    created=handle_intelligence_route(event("POST","/v1/recommendations",body=body),
        tenant_id="t1",actor_sub="u1",table=object(),resolver=resolver)
    assert created["statusCode"]==201
    action=json.loads(created["body"])
    decided=handle_intelligence_route(event("POST",f"/v1/recommendations/{action['id']}/decision",
        {"actionId":action["id"]},{"decision":"APPROVED","reason":"Reviewed evidence"}),
        tenant_id="t1",actor_sub="u1",table=object(),resolver=resolver)
    assert decided["statusCode"]==200
    history=handle_intelligence_route(event("GET",f"/v1/recommendations/{action['id']}/audit",
        {"actionId":action["id"]}),tenant_id="t1",actor_sub="u1",table=object(),resolver=resolver)
    audit=json.loads(history["body"])
    assert history["statusCode"]==200
    assert len(audit["audit_events"])==2
    assert audit["decisions"][0]["decision"]=="APPROVED"


def test_viewer_is_denied_every_intelligence_mutation_route(monkeypatch):
    import pytest
    import marginguard.ingestion

    monkeypatch.setattr(marginguard.ingestion, "DynamoDbRepository", lambda _: InMemoryRepository())
    resolver = InMemoryMembershipResolver({"viewer": {"t1"}}, roles={("viewer", "t1"): "viewer"})
    cases = [
        ("/v1/customers/c1/findings/2026-11", {"customerId": "c1", "period": "2026-11"}),
        ("/v1/customers/c1/investigations/2026-11", {"customerId": "c1", "period": "2026-11"}),
        ("/v1/customers/c1/simulations/2026-11", {"customerId": "c1", "period": "2026-11"}),
        ("/v1/recommendations", {}),
        ("/v1/recommendations/action-1/decision", {"actionId": "action-1"}),
    ]
    for path, params in cases:
        response = handle_intelligence_route(
            event("POST", path, params=params, body={}),
            tenant_id="t1", actor_sub="viewer", table=object(), resolver=resolver,
        )
        assert response["statusCode"] == 403, path


def test_viewer_can_read_customer_directory(monkeypatch):
    repo = InMemoryRepository()
    repo.put_many_atomic("t1", [{
        "_entity_type": "customer", "schema_version": "1.0", "tenant_id": "t1", "id": "c1",
        "created_at": "2026-11-30T00:00:00Z", "updated_at": "2026-11-30T00:00:00Z",
        "customer_code": "C-001", "display_name": "Customer One",
        "source": {"system": "fixture", "record_id": "c1"},
    }])
    import marginguard.ingestion
    monkeypatch.setattr(marginguard.ingestion, "DynamoDbRepository", lambda _: repo)
    resolver = InMemoryMembershipResolver({"viewer": {"t1"}}, roles={("viewer", "t1"): "viewer"})
    response = handle_intelligence_route(
        event("GET", "/v1/customers"),
        tenant_id="t1", actor_sub="viewer", table=object(), resolver=resolver,
    )
    assert response["statusCode"] == 200
    assert json.loads(response["body"])["customers"][0]["id"] == "c1"
