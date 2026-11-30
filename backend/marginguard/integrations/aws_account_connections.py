"""Trusted tenant-to-AWS account role connections for read-only Cost Explorer access."""
from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from typing import Any

_ACCOUNT = re.compile(r"^[0-9]{12}$")
_ROLE = re.compile(r"^arn:aws:iam::([0-9]{12}):role/(?:[A-Za-z0-9+=,.@_/-]{1,512})$")
_EXTERNAL_ID = re.compile(r"^[A-Za-z0-9+=,.@:/_-]{20,1224}$")


class AccountConnectionError(Exception):
    """Invalid, missing or inaccessible linked AWS account connection."""


def validate_connection(account_id: str, role_arn: str, external_id: str) -> None:
    if not isinstance(account_id, str) or not _ACCOUNT.fullmatch(account_id):
        raise AccountConnectionError("linked account ID must be 12 digits")
    if not isinstance(role_arn, str):
        raise AccountConnectionError("role ARN must be a string")
    match = _ROLE.fullmatch(role_arn)
    if not match or match.group(1) != account_id or not role_arn.endswith(":role/MarginGuardCostExplorerReadOnly"):
        raise AccountConnectionError("role ARN must belong to the linked account and use the dedicated read-only MarginGuardCostExplorerReadOnly role")
    if not isinstance(external_id, str) or not _EXTERNAL_ID.fullmatch(external_id):
        raise AccountConnectionError("external ID must be 20–1224 permitted characters")


class InMemoryAccountConnectionStore:
    def __init__(self) -> None:
        self._items: dict[tuple[str, str], dict[str, Any]] = {}

    def put(self, tenant_id: str, record: dict[str, Any]) -> None:
        key = (tenant_id, record["account_id"])
        prior = self._items.get(key)
        if prior is None and len(self.list(tenant_id)) >= 100:
            raise AccountConnectionError("tenant account connection limit of 100 reached")
        if prior and (prior["role_arn"] != record["role_arn"] or prior["external_id"] != record["external_id"]):
            raise AccountConnectionError("account connection already exists; rotate through an audited workflow")
        self._items[key] = dict(record)

    def get(self, tenant_id: str, account_id: str) -> dict[str, Any] | None:
        value = self._items.get((tenant_id, account_id))
        return dict(value) if value else None

    def list(self, tenant_id: str) -> list[dict[str, Any]]:
        return [dict(value) for (owner, _), value in self._items.items() if owner == tenant_id]

    def update_status(self, tenant_id: str, account_id: str, status: dict[str, Any]) -> None:
        key = (tenant_id, account_id)
        if key not in self._items:
            raise AccountConnectionError("account connection does not exist")
        self._items[key].update(status)


class DynamoDbAccountConnectionStore:
    """Store trusted connection metadata in the existing KMS-encrypted tenant table."""

    def __init__(self, table: Any) -> None:
        self._table = table

    @staticmethod
    def _pk(tenant_id: str) -> str:
        return f"TENANT#{tenant_id}"

    @staticmethod
    def _sk(account_id: str) -> str:
        return f"AWS_ACCOUNT#{account_id}"

    def put(self, tenant_id: str, record: dict[str, Any]) -> None:
        if len(self.list(tenant_id)) >= 100:
            raise AccountConnectionError("tenant account connection limit of 100 reached")
        try:
            self._table.put_item(
                Item={
                    "PK": self._pk(tenant_id), "SK": self._sk(record["account_id"]),
                    "record_json": json.dumps(record, sort_keys=True, separators=(",", ":")),
                    "record_type": "aws_account_connection",
                },
                ConditionExpression="attribute_not_exists(PK) AND attribute_not_exists(SK)",
            )
        except Exception as exc:
            if exc.__class__.__name__ == "ConditionalCheckFailedException":
                raise AccountConnectionError("account connection already exists; rotation requires a separate audited workflow") from exc
            raise AccountConnectionError("account connection could not be persisted") from exc

    def get(self, tenant_id: str, account_id: str) -> dict[str, Any] | None:
        try:
            item = self._table.get_item(
                Key={"PK": self._pk(tenant_id), "SK": self._sk(account_id)},
                ConsistentRead=True,
            ).get("Item")
        except Exception as exc:
            raise AccountConnectionError("account connection lookup failed") from exc
        return json.loads(item["record_json"]) if item else None

    def list(self, tenant_id: str) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        request = {
            "KeyConditionExpression": "PK = :pk AND begins_with(SK, :prefix)",
            "ExpressionAttributeValues": {":pk": self._pk(tenant_id), ":prefix": "AWS_ACCOUNT#"},
            "ConsistentRead": True,
        }
        try:
            while True:
                response = self._table.query(**request)
                items.extend(json.loads(item["record_json"]) for item in response.get("Items", []))
                if not response.get("LastEvaluatedKey"):
                    return items
                request["ExclusiveStartKey"] = response["LastEvaluatedKey"]
        except Exception as exc:
            raise AccountConnectionError("account connections could not be listed") from exc

    def update_status(self, tenant_id: str, account_id: str, status: dict[str, Any]) -> None:
        current = self.get(tenant_id, account_id)
        if current is None:
            raise AccountConnectionError("account connection does not exist")
        current.update(status)
        try:
            self._table.put_item(
                Item={
                    "PK": self._pk(tenant_id), "SK": self._sk(account_id),
                    "record_json": json.dumps(current, sort_keys=True, separators=(",", ":")),
                    "record_type": "aws_account_connection",
                },
                ConditionExpression="attribute_exists(PK) AND attribute_exists(SK)",
            )
        except Exception as exc:
            raise AccountConnectionError("account sync status could not be persisted") from exc


def assume_cost_explorer_role(connection: dict[str, Any], *, sts_client: Any, session_factory: Any) -> Any:
    """Assume the explicitly linked role and verify the returned AWS account identity."""
    validate_connection(connection["account_id"], connection["role_arn"], connection["external_id"])
    try:
        response = sts_client.assume_role(
            RoleArn=connection["role_arn"],
            RoleSessionName="MarginGuardCostExplorerReadOnly",
            ExternalId=connection["external_id"],
            DurationSeconds=900,
        )
        credentials = response["Credentials"]
        session = session_factory(
            aws_access_key_id=credentials["AccessKeyId"],
            aws_secret_access_key=credentials["SecretAccessKey"],
            aws_session_token=credentials["SessionToken"],
        )
        identity = session.client("sts").get_caller_identity()
        if identity.get("Account") != connection["account_id"]:
            raise AccountConnectionError("assumed role identity does not match the configured account")
        return session
    except AccountConnectionError:
        raise
    except Exception as exc:
        raise AccountConnectionError("linked AWS role could not be assumed or verified") from exc


def build_connection_record(
    *, tenant_id: str, account_id: str, role_arn: str, external_id: str, actor_sub: str,
    now: datetime | None = None,
) -> dict[str, Any]:
    validate_connection(account_id, role_arn, external_id)
    if not isinstance(tenant_id, str) or not tenant_id.strip() or not isinstance(actor_sub, str) or not actor_sub.strip():
        raise AccountConnectionError("authenticated tenant and actor are required")
    timestamp = now or datetime.now(UTC)
    if timestamp.tzinfo is None:
        raise AccountConnectionError("connection timestamp must be offset-aware")
    return {
        "tenant_id": tenant_id,
        "account_id": account_id,
        "role_arn": role_arn,
        "external_id": external_id,
        "status": "ACTIVE",
        "created_by": actor_sub,
        "created_at": timestamp.astimezone(UTC).isoformat().replace("+00:00", "Z"),
        "last_sync_status": "NEVER",
    }
