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
