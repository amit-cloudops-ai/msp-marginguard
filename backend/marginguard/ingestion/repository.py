"""Tenant-scoped repositories with atomic source-idempotency writes.

DynamoDB table contract: string partition/sort keys named PK/SK. Each import row
writes a canonical record, source-idempotency marker and (where applicable)
natural-key marker in one transaction. No AWS resources are provisioned here.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any, Protocol

from boto3.dynamodb.types import TypeSerializer

from .errors import IdempotencyConflict, NaturalKeyConflict, RepositoryError


class Repository(Protocol):
    def get(self, tenant_id: str, entity_type: str, record_id: str) -> dict[str, Any] | None: ...

    def list(self, tenant_id: str, entity_type: str, *, limit: int = 5000) -> list[dict[str, Any]]: ...

    def put_many_atomic(self, tenant_id: str, records: list[dict[str, Any]]) -> dict[str, int]: ...


def _canonical(record: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in record.items() if key != "_entity_type"}


def source_key(record: dict[str, Any]) -> str:
    source = record["source"]
    raw = "\\0".join((record["_entity_type"], source["system"], source["record_id"]))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def content_hash(record: dict[str, Any]) -> str:
    payload = _canonical(record)
    payload.pop("id", None)
    payload.pop("created_at", None)
    payload.pop("updated_at", None)
    payload["source"] = {
        key: value for key, value in payload["source"].items()
        if key not in {"retrieved_at", "import_batch_id", "uri", "content_hash"}
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def natural_key(record: dict[str, Any], entity_type: str) -> str | None:
    """Return a stable tenant-local unique key where the canonical contract defines one."""
    if entity_type == "customer":
        value = record.get("customer_code")
        parts = (value.casefold(),) if value else ()
    elif entity_type == "contract":
        value = record.get("contract_number")
        parts = (value.casefold(),) if value else ()
    elif entity_type == "ticket":
        value = record.get("ticket_number")
        parts = (record["source"]["system"].casefold(), value.casefold()) if value else ()
    elif entity_type == "sla_policy":
        if not record.get("policy_name") or not record.get("contract_id"):
            return None
        parts = (record["contract_id"], record["policy_name"].casefold(), record["effective_from"])
    else:
        return None
    if not parts:
        return None
    return hashlib.sha256("\\0".join(parts).encode("utf-8")).hexdigest()


class InMemoryRepository:
    """Deterministic test repository with file-level atomicity and tenant isolation."""

    def __init__(self) -> None:
        self._records: dict[tuple[str, str, str], dict[str, Any]] = {}
        self._sources: dict[tuple[str, str], tuple[str, str]] = {}
        self._natural: set[tuple[str, str, str]] = set()

    def get(self, tenant_id: str, entity_type: str, record_id: str) -> dict[str, Any] | None:
        record = self._records.get((tenant_id, entity_type, record_id))
        return dict(record) if record is not None else None

    def list(self, tenant_id: str, entity_type: str, *, limit: int = 1000) -> list[dict[str, Any]]:
        if not 1 <= limit <= 5000:
            raise ValueError("limit must be between 1 and 5000")
        matches = [dict(record) for (owner, kind, _), record in self._records.items() if owner == tenant_id and kind == entity_type]
        if len(matches) > limit:
            raise RepositoryError("tenant-scoped record listing exceeded its safety limit")
        return matches

    def put_many_atomic(self, tenant_id: str, records: list[dict[str, Any]]) -> dict[str, int]:
        staged: list[tuple[tuple[str, str, str], tuple[str, str], dict[str, Any], tuple[str, str, str] | None]] = []
        seen_sources: dict[tuple[str, str], str] = {}
        seen_natural: set[tuple[str, str, str]] = set()
        inserted = duplicates = 0
        for item in records:
            if item.get("tenant_id") != tenant_id:
                raise RepositoryError("record tenant does not match repository context")
            entity_type = item["_entity_type"]
            record = _canonical(item)
            identity = (tenant_id, source_key(item))
            digest = content_hash(item)
            if identity in seen_sources:
                if seen_sources[identity] != digest:
                    raise IdempotencyConflict("same source identity appears with different row content")
                duplicates += 1
                continue
            seen_sources[identity] = digest
            prior = self._sources.get(identity)
            if prior:
                if prior[0] != digest:
                    raise IdempotencyConflict("source record changed; use an explicit correction workflow")
                duplicates += 1
                continue
            record_key = (tenant_id, entity_type, record["id"])
            if record_key in self._records:
                raise RepositoryError("record identifier already exists")
            key_digest = natural_key(record, entity_type)
            unique = (tenant_id, entity_type, key_digest) if key_digest else None
            if unique and (unique in self._natural or unique in seen_natural):
                raise NaturalKeyConflict("tenant-scoped natural key already exists")
            if unique:
                seen_natural.add(unique)
            staged.append((record_key, identity, record, unique))
            inserted += 1
        # No mutation occurs until all source and natural-key checks have passed.
        for record_key, identity, record, unique in staged:
            self._records[record_key] = record
            self._sources[identity] = (content_hash({**record, "_entity_type": record_key[1]}), record["id"])
            if unique:
                self._natural.add(unique)
        return {"inserted": inserted, "duplicates": duplicates}


class DynamoDbRepository:
    """DynamoDB adapter using one transaction per imported CSV batch."""

    def __init__(self, table: Any) -> None:
        self._table = table
        self._client = table.meta.client
        self._serializer = TypeSerializer()

    def _ddb_item(self, item: dict[str, Any]) -> dict[str, Any]:
        return {key: self._serializer.serialize(value) for key, value in item.items()}

    @staticmethod
    def _pk(tenant_id: str) -> str:
        return f"TENANT#{tenant_id}"

    def get(self, tenant_id: str, entity_type: str, record_id: str) -> dict[str, Any] | None:
        try:
            response = self._table.get_item(
                Key={"PK": self._pk(tenant_id), "SK": f"{entity_type.upper()}#{record_id}"},
                ConsistentRead=True,
            )
        except Exception as exc:
            raise RepositoryError("tenant-scoped record lookup failed") from exc
        item = response.get("Item")
        return json.loads(item["record_json"]) if item else None

    def list(self, tenant_id: str, entity_type: str, *, limit: int = 1000) -> list[dict[str, Any]]:
        if not 1 <= limit <= 5000:
            raise ValueError("limit must be between 1 and 5000")
        items: list[dict[str, Any]] = []
        request: dict[str, Any] = {
            "KeyConditionExpression": "PK = :pk AND begins_with(SK, :prefix)",
            "ExpressionAttributeValues": {":pk": self._pk(tenant_id), ":prefix": f"{entity_type.upper()}#"},
            "Limit": min(limit, 1000),
            "ConsistentRead": True,
        }
        try:
            while len(items) < limit:
                response = self._table.query(**request)
                items.extend(json.loads(item["record_json"]) for item in response.get("Items", []))
                if not response.get("LastEvaluatedKey"):
                    break
                if len(items) >= limit:
                    raise RepositoryError("tenant-scoped record listing exceeded its safety limit")
                request["ExclusiveStartKey"] = response["LastEvaluatedKey"]
        except Exception as exc:
            raise RepositoryError("tenant-scoped record listing failed") from exc
        return items[:limit]

    def put_many_atomic(self, tenant_id: str, records: list[dict[str, Any]]) -> dict[str, int]:
        if len(records) > 33:
            raise RepositoryError("atomic CSV import limit is 33 rows")
        if not records:
            return {"inserted": 0, "duplicates": 0}
        writes: list[dict[str, Any]] = []
        seen_sources: dict[str, str] = {}
        seen_natural: set[str] = set()
        inserted = duplicates = 0
        try:
            for item in records:
                if item.get("tenant_id") != tenant_id:
                    raise RepositoryError("record tenant does not match repository context")
                entity_type = item["_entity_type"]
                record = _canonical(item)
                idem = source_key(item)
                digest = content_hash(item)
                if idem in seen_sources:
                    if seen_sources[idem] != digest:
                        raise IdempotencyConflict("same source identity appears with different row content")
                    duplicates += 1
                    continue
                seen_sources[idem] = digest
                idem_key = {"PK": self._pk(tenant_id), "SK": f"IDEMPOTENCY#{idem}"}
                prior = self._table.get_item(Key=idem_key, ConsistentRead=True).get("Item")
                if prior:
                    if prior["content_hash"] != digest:
                        raise IdempotencyConflict("source record changed; use an explicit correction workflow")
                    duplicates += 1
                    continue
                record_key = {"PK": self._pk(tenant_id), "SK": f"{entity_type.upper()}#{record['id']}"}
                writes.append({"Put": {
                    "TableName": self._table.name,
                    "Item": self._ddb_item({**record_key, "entity_type": entity_type,
                             "record_json": json.dumps(record, sort_keys=True, separators=(",", ":"))}),
                    "ConditionExpression": "attribute_not_exists(PK) AND attribute_not_exists(SK)",
                }})
                writes.append({"Put": {
                    "TableName": self._table.name,
                    "Item": self._ddb_item({**idem_key, "content_hash": digest, "record_id": record["id"],
                             "entity_type": entity_type}),
                    "ConditionExpression": "attribute_not_exists(PK) AND attribute_not_exists(SK)",
                }})
                unique_digest = natural_key(record, entity_type)
                if unique_digest:
                    if unique_digest in seen_natural:
                        raise NaturalKeyConflict("duplicate natural key within import batch")
                    seen_natural.add(unique_digest)
                    unique_key = {"PK": self._pk(tenant_id),
                                  "SK": f"UNIQUE#{entity_type.upper()}#{unique_digest}"}
                    existing = self._table.get_item(Key=unique_key, ConsistentRead=True).get("Item")
                    if existing:
                        raise RepositoryError("tenant-scoped natural key already exists")
                    writes.append({"Put": {
                        "TableName": self._table.name,
                        "Item": self._ddb_item({**unique_key, "record_id": record["id"], "entity_type": entity_type}),
                        "ConditionExpression": "attribute_not_exists(PK) AND attribute_not_exists(SK)",
                    }})
                inserted += 1
            if writes:
                self._client.transact_write_items(TransactItems=writes)
        except (IdempotencyConflict, RepositoryError):
            raise
        except Exception as exc:
            raise RepositoryError("atomic tenant-scoped batch persistence failed; retry is safe") from exc
        return {"inserted": inserted, "duplicates": duplicates}


class RepositoryReferenceValidator:
    """Resolve references only inside the caller's authenticated tenant partition."""

    def __init__(self, repository: Repository) -> None:
        self._repository = repository

    def __call__(self, tenant_id: str, entity_type: str, record_id: str, field_name: str) -> dict[str, Any]:
        if entity_type not in {"customer", "contract", "revenue", "ticket", "sla_policy", "sla_measurement", "cost", "labour", "evidence"}:
            raise RepositoryError(f"{field_name} references an unsupported entity type")
        record = self._repository.get(tenant_id, entity_type, record_id)
        if record is None:
            from .errors import ReferentialIntegrityError

            raise ReferentialIntegrityError(f"{field_name} reference does not exist in this tenant")
        return record
