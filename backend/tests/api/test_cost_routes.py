import json

import pytest

from marginguard.api.cost_routes import handle_cost_route
from marginguard.api.errors import AuthorizationError
from marginguard.api.security import InMemoryMembershipResolver

ACCOUNT = "123456789012"
ROLE = f"arn:aws:iam::{ACCOUNT}:role/MarginGuardCostExplorerReadOnly"
EXTERNAL = "marginguard-external-id-123456789"


class FakeTable:
    def __init__(self):
        self.items = {}
        self.meta = type("Meta", (), {"client": object()})()

    def put_item(self, Item, **kwargs):
        self.items[(Item["PK"], Item["SK"])] = Item

    def get_item(self, Key, **kwargs):
        return {"Item": self.items.get((Key["PK"], Key["SK"]))}

    def query(self, **kwargs):
        pk = kwargs["ExpressionAttributeValues"][":pk"]
        prefix = kwargs["ExpressionAttributeValues"][":prefix"]
        return {"Items": [
            item for (owner, sk), item in self.items.items()
            if owner == pk and sk.startswith(prefix)
        ]}


class FakeSts:
    def assume_role(self, **kwargs):
        assert kwargs["ExternalId"] == EXTERNAL
        return {"Credentials": {
            "AccessKeyId": "temporary", "SecretAccessKey": "temporary-secret",
            "SessionToken": "temporary-token",
        }}


class FakeSession:
    def client(self, service):
        assert service == "sts"
        return type("Identity", (), {"get_caller_identity": lambda self: {"Account": ACCOUNT}})()


def event(method, path, *, body=None, params=None):
    return {
        "rawPath": path,
        "requestContext": {"http": {"method": method}},
        "body": json.dumps(body) if body is not None else None,
        "pathParameters": params or {},
    }


def test_tenant_admin_can_connect_read_only_account_without_exposing_external_id(monkeypatch):
    monkeypatch.setattr("marginguard.api.cost_routes.boto3.client", lambda service: FakeSts())
    monkeypatch.setattr("marginguard.api.cost_routes.boto3.Session", lambda **kwargs: FakeSession())
    table = FakeTable()
    resolver = InMemoryMembershipResolver({"operator-sub": {"tenant-a"}}, {("operator-sub", "tenant-a"): "tenant_admin"})
    response = handle_cost_route(
        event("PUT", f"/v1/aws/accounts/{ACCOUNT}", body={"role_arn": ROLE, "external_id": EXTERNAL},
              params={"accountId": ACCOUNT}),
        tenant_id="tenant-a", actor_sub="operator-sub", table=table, s3=object(),
        membership_resolver=resolver,
    )
    assert response["statusCode"] == 201
    assert EXTERNAL not in response["body"]
    listed = handle_cost_route(
        event("GET", "/v1/aws/accounts"), tenant_id="tenant-a",
        actor_sub="operator-sub", table=table, s3=object(), membership_resolver=resolver,
    )
    assert EXTERNAL not in listed["body"]
    assert json.loads(listed["body"])["accounts"][0]["account_id"] == ACCOUNT


def test_only_tenant_admin_can_link_aws_account(monkeypatch):
    monkeypatch.setattr("marginguard.api.cost_routes.boto3.client", lambda service: FakeSts())
    monkeypatch.setattr("marginguard.api.cost_routes.boto3.Session", lambda **kwargs: FakeSession())
    resolver = InMemoryMembershipResolver({"operator-sub": {"tenant-a"}}, {("operator-sub", "tenant-a"): "operator"})
    with pytest.raises(AuthorizationError):
        handle_cost_route(
            event("PUT", f"/v1/aws/accounts/{ACCOUNT}", body={"role_arn": ROLE, "external_id": EXTERNAL},
                  params={"accountId": ACCOUNT}),
            tenant_id="tenant-a", actor_sub="operator-sub", table=FakeTable(), s3=object(),
            membership_resolver=resolver,
        )


def test_viewer_cannot_trigger_cost_sync_write_route():
    resolver = InMemoryMembershipResolver(
        {"viewer-sub": {"tenant-a"}}, roles={("viewer-sub", "tenant-a"): "viewer"}
    )
    with pytest.raises(AuthorizationError, match="cannot perform"):
        handle_cost_route(
            event("POST", "/v1/aws/cost-sync", body={"account_id": ACCOUNT, "start": "2026-11-01", "end": "2026-11-30"}),
            tenant_id="tenant-a", actor_sub="viewer-sub", table=FakeTable(), s3=object(),
            membership_resolver=resolver,
        )


@pytest.mark.parametrize("path,params", [
    (f"/v1/aws/accounts/{ACCOUNT}", {"accountId": ACCOUNT}),
    ("/v1/costs/cost-1/corrections", {"costId": "cost-1"}),
    ("/v1/costs/cost-1/allocations", {"costId": "cost-1"}),
])
def test_operator_cannot_perform_tenant_admin_only_financial_or_account_actions(path, params):
    resolver = InMemoryMembershipResolver(
        {"operator-sub": {"tenant-a"}}, roles={("operator-sub", "tenant-a"): "operator"}
    )
    method = "PUT" if path.startswith("/v1/aws/accounts/") else "POST"
    with pytest.raises(AuthorizationError, match="tenant_admin"):
        handle_cost_route(
            event(method, path, body={}, params=params),
            tenant_id="tenant-a", actor_sub="operator-sub", table=FakeTable(), s3=object(),
            membership_resolver=resolver,
        )
