import json

from marginguard.api.intelligence_routes import handle_intelligence_route
from marginguard.api.security import InMemoryMembershipResolver
from marginguard.ingestion.repository import InMemoryRepository


def test_tenant_customer_list_returns_safe_customer_projection(monkeypatch):
    repository = InMemoryRepository()
    repository.put_many_atomic("tenant-a", [{
        "_entity_type": "customer",
        "schema_version": "1.0",
        "tenant_id": "tenant-a",
        "id": "customer-1",
        "customer_code": "ACME",
        "legal_name": "Acme Services Pvt Ltd",
        "display_name": "Acme",
        "status": "active",
        "billing_currency": "INR",
        "timezone": "Asia/Kolkata",
        "created_at": "2026-11-30T00:00:00Z",
        "updated_at": "2026-11-30T00:00:00Z",
        "source": {"system": "fixture", "record_id": "customer-1"},
        "private_internal_note": "must not be exposed",
    }])
    import marginguard.ingestion
    monkeypatch.setattr(marginguard.ingestion, "DynamoDbRepository", lambda _: repository)
    response = handle_intelligence_route(
        {"rawPath": "/v1/customers", "requestContext": {"http": {"method": "GET"}}},
        tenant_id="tenant-a", actor_sub="operator", table=object(),
        resolver=InMemoryMembershipResolver({"operator": {"tenant-a"}}),
    )
    payload = json.loads(response["body"])
    assert response["statusCode"] == 200
    assert payload["total"] == 1
    assert payload["customers"][0]["display_name"] == "Acme"
    assert "private_internal_note" not in payload["customers"][0]


def test_customer_list_rejects_cross_tenant_membership(monkeypatch):
    repository = InMemoryRepository()
    import marginguard.ingestion
    monkeypatch.setattr(marginguard.ingestion, "DynamoDbRepository", lambda _: repository)
    resolver = InMemoryMembershipResolver({"operator": {"tenant-b"}})
    response = handle_intelligence_route(
        {"rawPath": "/v1/customers", "requestContext": {"http": {"method": "GET"}}},
        tenant_id="tenant-a", actor_sub="operator", table=object(), resolver=resolver,
    )
    assert response["statusCode"] == 403


def test_customer_findings_read_returns_only_active_tenant_period(monkeypatch):
    repository = InMemoryRepository()
    repository.put_many_atomic("tenant-a", [
        {
            "_entity_type": "customer", "schema_version": "1.0", "tenant_id": "tenant-a",
            "id": "customer-1", "created_at": "2026-11-30T00:00:00Z",
            "updated_at": "2026-11-30T00:00:00Z",
            "source": {"system": "fixture", "record_id": "customer-1"},
        },
        {
            "_entity_type": "finding", "schema_version": "1.0", "tenant_id": "tenant-a",
            "id": "finding-1", "customer_id": "customer-1", "period": "2026-11",
            "severity": "high", "created_at": "2026-11-30T00:00:00Z",
            "source": {"system": "fixture", "record_id": "finding-1"},
        },
    ])
    import marginguard.ingestion
    monkeypatch.setattr(marginguard.ingestion, "DynamoDbRepository", lambda _: repository)
    response = handle_intelligence_route(
        {
            "rawPath": "/v1/customers/customer-1/findings/2026-11",
            "requestContext": {"http": {"method": "GET"}},
            "pathParameters": {"customerId": "customer-1", "period": "2026-11"},
        },
        tenant_id="tenant-a", actor_sub="operator", table=object(),
        resolver=InMemoryMembershipResolver({"operator": {"tenant-a"}}),
    )
    payload = json.loads(response["body"])
    assert response["statusCode"] == 200
    assert payload["total"] == 1
    assert payload["findings"][0]["id"] == "finding-1"
