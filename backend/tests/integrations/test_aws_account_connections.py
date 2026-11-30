from datetime import UTC, datetime

import pytest

from marginguard.integrations.aws_account_connections import (
    AccountConnectionError,
    InMemoryAccountConnectionStore,
    assume_cost_explorer_role,
    build_connection_record,
    validate_connection,
)

ACCOUNT = "123456789012"
ROLE = f"arn:aws:iam::{ACCOUNT}:role/MarginGuardCostExplorerReadOnly"
EXTERNAL_ID = "marginguard-external-id-123456789"


def test_connection_record_is_tenant_scoped_and_contains_no_session_credentials():
    record = build_connection_record(
        tenant_id="tenant-a", account_id=ACCOUNT, role_arn=ROLE,
        external_id=EXTERNAL_ID, actor_sub="admin-sub",
        now=datetime(2026, 11, 30, tzinfo=UTC),
    )
    store = InMemoryAccountConnectionStore()
    store.put("tenant-a", record)
    assert store.get("tenant-a", ACCOUNT)["status"] == "ACTIVE"
    assert store.get("tenant-b", ACCOUNT) is None
    assert store.list("tenant-a") == [record]
    assert "access_key" not in record and "secret_access_key" not in record


def test_connection_requires_matching_account_role_and_external_id():
    validate_connection(ACCOUNT, ROLE, EXTERNAL_ID)
    with pytest.raises(AccountConnectionError, match="belong"):
        validate_connection(ACCOUNT, "arn:aws:iam::999999999999:role/MarginGuardCostExplorerReadOnly", EXTERNAL_ID)
    with pytest.raises(AccountConnectionError, match="read-only"):
        validate_connection(ACCOUNT, f"arn:aws:iam::{ACCOUNT}:role/Admin", EXTERNAL_ID)
    with pytest.raises(AccountConnectionError, match="external ID"):
        validate_connection(ACCOUNT, ROLE, "short")


def test_role_assumption_verifies_identity_and_returns_ephemeral_session():
    class FakeSts:
        def assume_role(self, **kwargs):
            self.request = kwargs
            return {"Credentials": {
                "AccessKeyId": "temporary", "SecretAccessKey": "temporary-secret",
                "SessionToken": "temporary-token",
            }}

    class FakeAssumedSession:
        def client(self, name):
            assert name == "sts"
            return type("Identity", (), {"get_caller_identity": lambda self: {"Account": ACCOUNT}})()

    sts = FakeSts()
    session = assume_cost_explorer_role(
        {"account_id": ACCOUNT, "role_arn": ROLE, "external_id": EXTERNAL_ID},
        sts_client=sts, session_factory=lambda **kwargs: FakeAssumedSession(),
    )
    assert isinstance(session, FakeAssumedSession)
    assert sts.request["ExternalId"] == EXTERNAL_ID
    assert sts.request["DurationSeconds"] == 900


def test_role_assumption_rejects_wrong_account_identity():
    class FakeSts:
        def assume_role(self, **kwargs):
            return {"Credentials": {"AccessKeyId": "a", "SecretAccessKey": "b", "SessionToken": "c"}}

    class FakeSession:
        def client(self, name):
            return type("Identity", (), {"get_caller_identity": lambda self: {"Account": "999999999999"}})()

    with pytest.raises(AccountConnectionError, match="does not match"):
        assume_cost_explorer_role(
            {"account_id": ACCOUNT, "role_arn": ROLE, "external_id": EXTERNAL_ID},
            sts_client=FakeSts(), session_factory=lambda **kwargs: FakeSession(),
        )


def test_account_connection_is_immutable_until_rotation_workflow_exists():
    store = InMemoryAccountConnectionStore()
    record = build_connection_record(
        tenant_id="tenant-a", account_id=ACCOUNT, role_arn=ROLE,
        external_id=EXTERNAL_ID, actor_sub="admin-sub",
    )
    store.put("tenant-a", record)
    changed = {**record, "external_id": "different-external-id-123456789"}
    with pytest.raises(AccountConnectionError, match="already exists"):
        store.put("tenant-a", changed)
