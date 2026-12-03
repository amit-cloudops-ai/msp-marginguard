"""Authentication, tenant selection and HTTP upload contract tests."""
import base64
import json
from types import SimpleNamespace

import pytest

from marginguard.api.errors import AuthorizationError, RateLimitExceeded, RequestError
from marginguard.api.security import (
    DynamoDbMembershipResolver,
    DynamoDbRateLimiter,
    InMemoryMembershipResolver,
)


class MembershipTable:
    def __init__(self, items):
        self.items = items
        self.calls = []

    def query(self, **kwargs):
        self.calls.append(kwargs)
        return {"Items": self.items}


def test_membership_resolver_requires_single_active_membership_by_default():
    resolver = InMemoryMembershipResolver({"sub-1": {"tenant-a"}})
    assert resolver.resolve("sub-1") == "tenant-a"
    with pytest.raises(AuthorizationError, match="select one"):
        InMemoryMembershipResolver({"sub-1": {"tenant-a", "tenant-b"}}).resolve("sub-1")


def test_membership_resolver_validates_explicit_tenant_selection():
    resolver = InMemoryMembershipResolver({"sub-1": {"tenant-a"}})
    assert resolver.resolve("sub-1", "tenant-a") == "tenant-a"
    with pytest.raises(AuthorizationError, match="not an active membership"):
        resolver.resolve("sub-1", "tenant-b")


def test_dynamodb_membership_lookup_uses_subject_partition_and_active_memberships():
    table = MembershipTable([
        {"tenant_id": "tenant-a", "status": "ACTIVE", "role": "tenant_admin"},
        {"tenant_id": "tenant-b", "status": "SUSPENDED", "role": "tenant_admin"},
    ])
    resolver = DynamoDbMembershipResolver(table)
    assert resolver.resolve("cognito-sub") == "tenant-a"
    assert table.calls[0]["ExpressionAttributeValues"][":pk"] == "USER#cognito-sub"


def test_dynamodb_membership_selection_never_authorizes_unlisted_tenant():
    table = MembershipTable([{"tenant_id": "tenant-a", "status": "ACTIVE", "role": "tenant_admin"}])
    with pytest.raises(AuthorizationError):
        DynamoDbMembershipResolver(table).resolve("cognito-sub", "tenant-b")


def test_rate_limiter_uses_tenant_scoped_fixed_window_and_ttl():
    class Table:
        def update_item(self, **kwargs):
            self.request = kwargs

    table = Table()
    DynamoDbRateLimiter(table, 7, lambda: 120).check("tenant-a")
    assert table.request["Key"] == {"PK": "TENANT#tenant-a", "SK": "RATE#2"}
    assert table.request["ExpressionAttributeValues"][":limit"] == 7
    assert table.request["ExpressionAttributeValues"][":ttl"] == 300


def test_rate_limiter_translates_conditional_limit_failure():
    class ConditionalCheckFailedException(Exception):
        pass

    class Table:
        def update_item(self, **kwargs):
            raise ConditionalCheckFailedException()

    with pytest.raises(RateLimitExceeded):
        DynamoDbRateLimiter(Table(), 1, lambda: 120).check("tenant-a")


class FakeDynamoClient:
    def transact_write_items(self, **kwargs):
        self.transaction = kwargs


class FakeTable:
    name = "unit-test"

    def __init__(self):
        self.meta = SimpleNamespace(client=FakeDynamoClient())

    def get_item(self, **kwargs):
        return {}


class FakeS3:
    def put_object(self, **kwargs):
        self.request = kwargs


class NoopLimiter:
    def check(self, tenant_id):
        self.tenant_id = tenant_id


def event(body, *, claims=None, headers=None, entity="customer", encoded=False):
    return {
        "version": "2.0",
        "routeKey": "POST /v1/imports/{entityType}",
        "rawPath": f"/v1/imports/{entity}",
        "headers": headers or {"content-type": "text/csv", "x-import-profile": "crm-customers"},
        "pathParameters": {"entityType": entity},
        "body": body,
        "isBase64Encoded": encoded,
        "requestContext": {"authorizer": {"jwt": {"claims": claims or {}}}},
    }


def valid_claims():
    return {"sub": "cognito-sub-1", "token_use": "access", "client_id": "approved-client"}


def test_handler_rejects_missing_or_non_access_tokens(monkeypatch):
    from marginguard.api import handler

    response = handler.lambda_handler(event("x"), SimpleNamespace(aws_request_id="req-1"))
    assert response["statusCode"] == 401
    response = handler.lambda_handler(event("x", claims={**valid_claims(), "token_use": "id"}), SimpleNamespace())
    assert response["statusCode"] == 401


def test_handler_rejects_unapproved_cognito_client(monkeypatch):
    from marginguard.api import handler

    monkeypatch.setenv("COGNITO_CLIENT_IDS", "approved-client")
    response = handler.lambda_handler(event("x", claims={**valid_claims(), "client_id": "other-client"}), SimpleNamespace())
    assert response["statusCode"] == 401


def test_handler_rejects_missing_or_wrong_content_type_before_storage(monkeypatch):
    from marginguard.api import handler

    monkeypatch.setenv("COGNITO_CLIENT_IDS", "approved-client")
    table, s3 = FakeTable(), FakeS3()
    monkeypatch.setattr(handler, "_dependencies", lambda: (table, s3, InMemoryMembershipResolver({"cognito-sub-1": {"tenant-a"}}), NoopLimiter(), None))
    response = handler.lambda_handler(event("x", claims=valid_claims(), headers={"x-import-profile": "crm-customers"}), SimpleNamespace())
    assert response["statusCode"] == 415
    assert not hasattr(s3, "request")


def test_handler_requires_validated_tenant_membership(monkeypatch):
    from marginguard.api import handler

    monkeypatch.setenv("COGNITO_CLIENT_IDS", "approved-client")
    table, s3 = FakeTable(), FakeS3()
    monkeypatch.setattr(handler, "_dependencies", lambda: (table, s3, InMemoryMembershipResolver({}), NoopLimiter(), None))
    response = handler.lambda_handler(event("x", claims=valid_claims()), SimpleNamespace())
    assert response["statusCode"] == 403
    assert not hasattr(s3, "request")


def test_handler_imports_csv_with_server_profile_and_authenticated_tenant(monkeypatch):
    from marginguard.api import handler

    monkeypatch.setenv("COGNITO_CLIENT_IDS", "approved-client")
    monkeypatch.setenv("UPLOAD_BUCKET_NAME", "private-bucket")
    monkeypatch.setenv("IMPORT_PROFILES_JSON", json.dumps({
        "crm-customers": {
            "entity_type": "customer", "source_system": "crm", "source_id_column": "source_id",
            "field_mapping": {
                "customer_code": "customer_code", "legal_name": "legal_name", "display_name": "display_name",
                "status": "status", "billing_currency": "billing_currency", "timezone": "timezone",
            }, "supported_currencies": ["INR"],
        },
    }))
    table, s3 = FakeTable(), FakeS3()
    resolver = InMemoryMembershipResolver({"cognito-sub-1": {"tenant-a"}})
    limiter = NoopLimiter()
    monkeypatch.setattr(handler, "_dependencies", lambda: (table, s3, resolver, limiter, None))
    payload = (
        "source_id,customer_code,legal_name,display_name,status,billing_currency,timezone\n"
        "crm-1,ACME,Acme Pvt Ltd,Acme,active,INR,Asia/Kolkata\n"
    )
    response = handler.lambda_handler(event(payload, claims=valid_claims()), SimpleNamespace(aws_request_id="req-ok"))
    body = json.loads(response["body"])
    assert response["statusCode"] == 200
    assert body["status"] == "accepted"
    assert body["inserted"] == 1
    assert limiter.tenant_id == "tenant-a"
    assert s3.request["Key"].startswith("tenants/tenant-a/imports/")
    assert table.meta.client.transaction["TransactItems"]


def test_handler_rejects_profile_entity_mismatch(monkeypatch):
    from marginguard.api import handler

    monkeypatch.setenv("COGNITO_CLIENT_IDS", "approved-client")
    monkeypatch.setenv("IMPORT_PROFILES_JSON", json.dumps({"crm-customers": {
        "entity_type": "customer", "source_system": "crm", "source_id_column": "id",
        "field_mapping": {"customer_code": "customer_code"},
    }}))
    table, s3 = FakeTable(), FakeS3()
    monkeypatch.setattr(handler, "_dependencies", lambda: (table, s3, InMemoryMembershipResolver({"cognito-sub-1": {"tenant-a"}}), NoopLimiter(), None))
    response = handler.lambda_handler(event("x", claims=valid_claims(), entity="cost"), SimpleNamespace())
    assert response["statusCode"] == 400
    assert not hasattr(s3, "request")


def test_handler_rejects_invalid_base64(monkeypatch):
    from marginguard.api import handler

    with pytest.raises(RequestError):
        handler._body_bytes({"body": "%%%", "isBase64Encoded": True})


def test_handler_accepts_base64_upload_body():
    from marginguard.api.handler import _body_bytes

    payload = b"source_id\nrow-1\n"
    assert _body_bytes({"body": base64.b64encode(payload).decode(), "isBase64Encoded": True}) == payload


def test_lambda_packaged_schema_matches_canonical_source():
    from pathlib import Path

    backend = Path(__file__).resolve().parents[2]
    canonical = backend.parent / "schemas" / "canonical-v1.schema.json"
    packaged = backend / "marginguard" / "data" / "canonical-v1.schema.json"
    assert json.loads(packaged.read_text(encoding="utf-8")) == json.loads(canonical.read_text(encoding="utf-8"))


def test_handler_returns_bad_request_for_invalid_base64(monkeypatch):
    from marginguard.api import handler

    monkeypatch.setenv("COGNITO_CLIENT_IDS", "approved-client")
    monkeypatch.setenv("IMPORT_PROFILES_JSON", json.dumps({"crm-customers": {
        "entity_type": "customer", "source_system": "crm", "source_id_column": "source_id",
        "field_mapping": {"customer_code": "customer_code"},
    }}))
    monkeypatch.setenv("UPLOAD_BUCKET_NAME", "private-bucket")
    table, s3 = FakeTable(), FakeS3()
    monkeypatch.setattr(handler, "_dependencies", lambda: (table, s3, InMemoryMembershipResolver({"cognito-sub-1": {"tenant-a"}}), NoopLimiter(), None))
    request = event("%%%", claims=valid_claims())
    request["isBase64Encoded"] = True
    response = handler.lambda_handler(request, SimpleNamespace())
    assert response["statusCode"] == 400
    assert not hasattr(s3, "request")


def test_handler_rejects_compressed_payload(monkeypatch):
    from marginguard.api import handler

    monkeypatch.setenv("COGNITO_CLIENT_IDS", "approved-client")
    table, s3 = FakeTable(), FakeS3()
    monkeypatch.setattr(handler, "_dependencies", lambda: (table, s3, InMemoryMembershipResolver({"cognito-sub-1": {"tenant-a"}}), NoopLimiter(), None))
    request = event("x", claims=valid_claims(), headers={"content-type": "text/csv", "content-encoding": "gzip", "x-import-profile": "crm-customers"})
    response = handler.lambda_handler(request, SimpleNamespace())
    assert response["statusCode"] == 400
    assert not hasattr(s3, "request")


def test_handler_rejects_tenant_header_not_in_authenticated_memberships(monkeypatch):
    from marginguard.api import handler

    monkeypatch.setenv("COGNITO_CLIENT_IDS", "approved-client")
    table, s3 = FakeTable(), FakeS3()
    monkeypatch.setattr(handler, "_dependencies", lambda: (table, s3, InMemoryMembershipResolver({"cognito-sub-1": {"tenant-a"}}), NoopLimiter(), None))
    request = event("x", claims=valid_claims(), headers={"content-type": "text/csv", "x-import-profile": "crm-customers", "x-tenant-id": "tenant-b"})
    response = handler.lambda_handler(request, SimpleNamespace())
    assert response["statusCode"] == 403
    assert not hasattr(s3, "request")


def test_packaged_import_profiles_cover_all_canonical_entities(monkeypatch):
    from marginguard.api.handler import _load_profiles

    monkeypatch.delenv("IMPORT_PROFILES_JSON", raising=False)
    profiles = _load_profiles()
    assert {profile["entity_type"] for profile in profiles.values()} == {
        "customer", "contract", "revenue", "cost", "labour", "ticket", "sla_policy", "sla_measurement", "evidence",
    }
    for profile in profiles.values():
        assert profile["source_id_column"]
        assert profile["source_system"]
        assert profile["field_mapping"]
        assert all(isinstance(source, str) and isinstance(target, str)
                   for source, target in profile["field_mapping"].items())


def test_handler_returns_retryable_503_for_storage_failure(monkeypatch):
    from marginguard.api import handler
    from marginguard.ingestion.errors import RepositoryError

    monkeypatch.setenv("COGNITO_CLIENT_IDS", "approved-client")
    monkeypatch.setenv("UPLOAD_BUCKET_NAME", "private-bucket")
    monkeypatch.setenv("IMPORT_PROFILES_JSON", json.dumps({"crm-customers": {
        "entity_type": "customer", "source_system": "crm", "source_id_column": "source_id",
        "field_mapping": {"customer_code": "customer_code"},
    }}))
    table, s3 = FakeTable(), FakeS3()
    monkeypatch.setattr(handler, "_dependencies", lambda: (table, s3, InMemoryMembershipResolver({"cognito-sub-1": {"tenant-a"}}), NoopLimiter(), None))

    class BrokenIngestor:
        def __init__(self, **kwargs):
            pass

        def import_csv(self, payload, spec):
            raise RepositoryError("database unavailable")

    monkeypatch.setattr(handler, "CsvIngestor", BrokenIngestor)
    response = handler.lambda_handler(event("source_id,customer_code\\n1,ACME\\n", claims=valid_claims()), SimpleNamespace())
    assert response["statusCode"] == 503
    assert json.loads(response["body"])["error"]["code"] == "persistence_unavailable"


def test_dynamodb_membership_resolver_allows_viewer_membership_for_read_only_routes():
    table = MembershipTable([{"tenant_id": "tenant-a", "status": "ACTIVE", "role": "viewer"}])
    resolver = DynamoDbMembershipResolver(table)
    assert resolver.resolve("cognito-sub") == "tenant-a"
    assert resolver.role_for("cognito-sub", "tenant-a") == "viewer"


def test_dynamodb_membership_resolver_rejects_unknown_roles():
    table = MembershipTable([{"tenant_id": "tenant-a", "status": "ACTIVE", "role": "billing_owner"}])
    with pytest.raises(AuthorizationError, match="no active tenant membership"):
        DynamoDbMembershipResolver(table).resolve("cognito-sub")


def test_dynamodb_membership_resolver_rejects_non_string_subject():
    with pytest.raises(AuthorizationError, match="authenticated subject"):
        DynamoDbMembershipResolver(MembershipTable([])).resolve(123)


def test_viewer_cannot_import_csv_even_though_tenant_membership_is_valid(monkeypatch):
    from marginguard.api import handler

    monkeypatch.setenv("COGNITO_CLIENT_IDS", "approved-client")
    monkeypatch.setenv("UPLOAD_BUCKET_NAME", "private-test-bucket")
    table, s3 = FakeTable(), FakeS3()
    resolver = InMemoryMembershipResolver(
        {"cognito-sub-1": {"tenant-a"}}, roles={("cognito-sub-1", "tenant-a"): "viewer"}
    )
    monkeypatch.setattr(handler, "_dependencies", lambda: (table, s3, resolver, NoopLimiter(), None))
    response = handler.lambda_handler(
        event("source_id,customer_code\\n1,ACME\\n", claims=valid_claims()), SimpleNamespace()
    )
    assert response["statusCode"] == 403
    assert json.loads(response["body"])["error"]["code"] == "forbidden"


def test_unexpected_exception_details_are_not_written_to_logs(monkeypatch, caplog):
    from marginguard.api import handler

    monkeypatch.setenv("COGNITO_CLIENT_IDS", "approved-client")
    resolver = InMemoryMembershipResolver({"cognito-sub-1": {"tenant-a"}})
    monkeypatch.setattr(handler, "_dependencies", lambda: (FakeTable(), FakeS3(), resolver, NoopLimiter(), None))

    def fail_profiles():
        raise RuntimeError("SECRET_PROVIDER_RESPONSE_SHOULD_NOT_BE_LOGGED")

    monkeypatch.setattr(handler, "_load_profiles", fail_profiles)
    response = handler.lambda_handler(
        event("source_id,customer_code\\n1,ACME\\n", claims=valid_claims()), SimpleNamespace()
    )
    assert response["statusCode"] == 500
    assert "SECRET_PROVIDER_RESPONSE_SHOULD_NOT_BE_LOGGED" not in caplog.text
    assert "RuntimeError" in caplog.text
