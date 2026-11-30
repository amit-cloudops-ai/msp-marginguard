"""Tenant-scoped repositories with atomic source-idempotency writes.

The DynamoDB adapter expects a table with string partition/sort keys named PK/SK.
It does not create or modify AWS resources. Provisioning belongs to reviewed IaC.
"""
from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from typing import Any, Protocol

from .errors import IdempotencyConflict, RepositoryError


class Repository(Protocol):
    def get(self, tenant_id: str, entity_type: str, record_id: str) -> dict[str, Any] | None: ...

    def put_many_atomic(self, tenant_id: str, records: list[dict[str, Any]]) -> dict[str, int]: ...


def source_key(record: dict[str, Any]) -> str:
    source = record["source"]
    raw = "\\0".join((record["_entity_type"], source["system"], source["record_id"]))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def content_hash(record: dict[str, Any]) -> str:
    payload = {key: value for key, value in record.items() if key not in {"id", "_entity_type", "created_at", "updated_at"}}
    payload["source"] = {key: value for key, value in record["source"].items()
                         if key not in {"retrieved_at", "import_batch_id"}}
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


class InMemoryRepository:
    """Deterministic repository for tests and local adapter development."""

    def __init__(self) -> None:
        self._records: dict[tuple[str, str, str], dict[str, Any]] = {}
        self._sources: dict[tuple[str, str], tuple[str, str]] = {}
        self._natural: set[tuple[str, str]] = set()

    def get(self, tenant_id: str, entity_type: str, record_id: str) -> dict[str, Any] | None:
        record = self._records.get((tenant_id, entity_type, record_id))
        return dict(record) if record is not None else None

    @staticmethod
    def _natural_key(record: dict[str, Any], entity_type: str) -> str | None:
        if entity_type == "customer":
            value = record.get("customer_code")
            return value.casefold() if value else None
        if entity_type == "contract":
            value = record.get("contract_number")
            return value.casefold() if value else None
        if entity_type == "ticket":
            source = record["source"]
            value = record.get("ticket_number")
            return f"{source['system']}:{value}".casefold() if value else None
        return None

    def put_many_atomic(self, tenant_id: str, records: list[dict[str, Any]]) -> dict[str, int]:
        staged: list[tuple[tuple[str, str, str], tuple[str, str], dict[str, Any]]] = []
        seen: dict[tuple[str, str], str] = {}
        inserted = duplicates = 0
        for record in records:
            if record["tenant_id"] != tenant_id:
                raise RepositoryError("record tenant does not match repository context")
            identity = (tenant_id, source_key(record))
            digest = content_hash(record)
            prior_digest = seen.get(identity)
            if prior_digest is not None:
                if prior_digest != digest:
                    raise IdempotencyConflict("same source identity appears with different row content")
                duplicates += 1
                continue
            seen[identity] = digest
            prior = self._sources.get(identity)
            if prior is not None:
                if prior[0] != digest:
                    raise IdempotencyConflict("source record changed; use an explicit correction workflow")
                duplicates += 1
                continue
            entity_type = record["_entity_type"]
            key = (tenant_id, entity_type, record["id"])
            if key in self._records:
                raise RepositoryError("record identifier already exists")
            canonical = {name: value for name, value in record.items() if name != "_entity_type"}
            natural = self._natural_key(canonical, entity_type)
            if natural:
                natural_key = (tenant_id, f"UNIQUE#{entity_type}#{natural}")
                if any(existing[1] == natural_key for existing in staged):
                    raise RepositoryError("duplicate natural key within import batch")
                if natural_key in self._natural:
                    raise RepositoryError("tenant-scoped natural key already exists")
            else:
                natural_key = None
            staged.append((key, identity, canonical, natural_key))
            inserted += 1
        # Mutate only after every row has passed all checks: file-level atomicity.
        for key, identity, record, natural_key in staged:
            self._records[key] = record
            self._sources[identity] = (content_hash({**record, "_entity_type": key[1]}), record["id"])
            if natural_key:
                self._natural.add(natural_key)
        return {"inserted": inserted, "duplicates": duplicates}


class DynamoDbRepository:
    """DynamoDB implementation; caller supplies an already configured boto3 Table."""

    def __init__(self, table: Any) -> None:
        self._table = table
        self._client = table.meta.client

    @staticmethod
    def _pk(tenant_id: str) -> str:
        return f"TENANT#{tenant_id}"

    def get(self, tenant_id: str, entity_type: str, record_id: str) -> dict[str, Any] | None:
        try:
            response = self._table.get_item(
                Key={"PK": self._pk(tenant_id), "SK": f"{entity_type.upper()}#{record_id}"},
                ConsistentRead=True,
            )
        except Exception as exc:  # provider errors are deliberately not returned to callers
            raise RepositoryError("tenant-scoped record lookup failed") from exc
        item = response.get("Item")
        return json.loads(item["record_json"]) if item else None

    def put_many_atomic(self, tenant_id: str, records: list[dict[str, Any]]) -> dict[str, int]:
        if len(records) > 33:
            raise RepositoryError("atomic CSV import limit is 33 new or duplicate rows")
        if not records:
            return {"inserted": 0, "duplicates": 0}
        writes: list[dict[str, Any]] = []
        inserted = duplicates = 0
        seen: dict[str, str] = {}
        try:
            for record in records:
                if record["tenant_id"] != tenant_id:
                    raise RepositoryError("record tenant does not match repository context")
                entity_type = record["_entity_type"]
                canonical = {name: value for name, value in record.items() if name != "_entity_type"}
                idem = source_key(record)
                digest = content_hash(record)
                if idem in seen:
                    if seen[idem] != digest:
                        raise IdempotencyConflict("same source identity appears with different row content")
                    duplicates += 1
                    continue
                seen[idem] = digest
                idem_key = {"PK": self._pk(tenant_id), "SK": f"IDEMPOTENCY#{idem}"}
                prior = self._table.get_item(Key=idem_key, ConsistentRead=True).get("Item")
                if prior:
                    if prior["content_hash"] != digest:
                        raise IdempotencyConflict("source record changed; use an explicit correction workflow")
                    duplicates += 1
                    continue
                record_key = {"PK": self._pk(tenant_id), "SK": f"{entity_type.upper()}#{canonical['id']}"}
                writes.extend([
                    {"Put": {
                        "TableName": self._table.name,
                        "Item": {**record_key, "entity_type": entity_type,
                                 "record_json": json.dumps(canonical, sort_keys=True, separators=(",", ":"))},
                        "ConditionExpression": "attribute_not_exists(PK) AND attribute_not_exists(SK)",
                    }},
                    {"Put": {
                        "TableName": self._table.name,
                        "Item": {**idem_key, "content_hash": digest, "record_id": canonical["id"],
                                 "entity_type": entity_type},
                        "ConditionExpression": "attribute_not_exists(PK) AND attribute_not_exists(SK)",
                    }},
                ])
                inserted += 1
            if writes:
                self._client.transact_write_items(TransactItems=writes)
        except (IdempotencyConflict, RepositoryError):
            raise
        except Exception as exc:
            # Conditional races fail the entire transaction; caller can safely retry.
            raise RepositoryError("atomic tenant-scoped batch persistence failed; retry is safe") from exc
        return {"inserted": inserted, "duplicates": duplicates}
