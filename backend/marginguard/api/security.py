"""Tenant membership resolution and per-tenant request throttling."""
from __future__ import annotations

from typing import Any, Protocol

from .errors import AuthorizationError, RateLimitExceeded, ServiceUnavailable


class MembershipResolver(Protocol):
    def resolve(self, subject: str, requested_tenant: str | None = None) -> str: ...


class DynamoDbMembershipResolver:
    """Resolve active memberships using USER#subject partition keys only."""

    def __init__(self, table: Any) -> None:
        self._table = table

    def role_for(self, subject: str, tenant_id: str) -> str:
        try:
            memberships: list[dict[str, Any]] = []
            request: dict[str, Any] = {
                "KeyConditionExpression": "PK = :pk AND begins_with(SK, :prefix)",
                "ExpressionAttributeValues": {":pk": f"USER#{subject}", ":prefix": "TENANT#"},
                "ConsistentRead": True,
            }
            while True:
                response = self._table.query(**request)
                memberships.extend(response.get("Items", []))
                if not response.get("LastEvaluatedKey"):
                    break
                request["ExclusiveStartKey"] = response["LastEvaluatedKey"]
        except Exception as exc:
            raise ServiceUnavailable("tenant role could not be verified") from exc
        membership = next((item for item in memberships if item.get("tenant_id") == tenant_id and item.get("status") == "ACTIVE"), None)
        if membership is None:
            raise AuthorizationError("active tenant membership is required")
        return membership.get("role", "")

    def resolve(self, subject: str, requested_tenant: str | None = None) -> str:
        if not isinstance(subject, str) or not subject or len(subject) > 256:
            raise AuthorizationError("authenticated subject is missing")
        try:
            items: list[dict[str, Any]] = []
            query: dict[str, Any] = {
                "KeyConditionExpression": "PK = :pk AND begins_with(SK, :prefix)",
                "ExpressionAttributeValues": {":pk": f"USER#{subject}", ":prefix": "TENANT#"},
                "ConsistentRead": True,
            }
            while True:
                response = self._table.query(**query)
                items.extend(response.get("Items", []))
                if "LastEvaluatedKey" not in response:
                    break
                query["ExclusiveStartKey"] = response["LastEvaluatedKey"]
        except Exception as exc:
            raise ServiceUnavailable("tenant membership could not be verified") from exc
        memberships = [
            item for item in items
            if item.get("status") == "ACTIVE"
            and item.get("tenant_id")
            and item.get("role") in {"tenant_admin", "operator", "viewer"}
        ]
        if requested_tenant:
            match = next((m for m in memberships if m["tenant_id"] == requested_tenant), None)
            if match is None:
                raise AuthorizationError("requested tenant is not an active membership")
            return match["tenant_id"]
        if not memberships:
            raise AuthorizationError("no active tenant membership exists")
        if len(memberships) > 1:
            raise AuthorizationError("select one active tenant membership")
        return memberships[0]["tenant_id"]


class InMemoryMembershipResolver:
    def __init__(self, memberships: dict[str, set[str]], roles: dict[tuple[str, str], str] | None = None) -> None:
        self._memberships = memberships
        self._roles = roles or {}

    def role_for(self, subject: str, tenant_id: str) -> str:
        if tenant_id not in self._memberships.get(subject, set()):
            raise AuthorizationError("active tenant membership is required")
        return self._roles.get((subject, tenant_id), "tenant_admin")

    def resolve(self, subject: str, requested_tenant: str | None = None) -> str:
        tenants = self._memberships.get(subject, set())
        if requested_tenant:
            if requested_tenant not in tenants:
                raise AuthorizationError("requested tenant is not an active membership")
            return requested_tenant
        if len(tenants) != 1:
            raise AuthorizationError("select one active tenant membership")
        return next(iter(tenants))


class DynamoDbRateLimiter:
    """Fixed-window per-tenant request quota backed by a TTL-enabled DynamoDB item."""

    def __init__(self, table: Any, limit_per_minute: int, clock: Any) -> None:
        if limit_per_minute < 1:
            raise ValueError("rate limit must be positive")
        self._table = table
        self._limit = limit_per_minute
        self._clock = clock

    def check(self, tenant_id: str) -> None:
        now = int(self._clock())
        window = now // 60
        key = {"PK": f"TENANT#{tenant_id}", "SK": f"RATE#{window}"}
        try:
            self._table.update_item(
                Key=key,
                UpdateExpression="SET #ttl = :ttl ADD #count :one",
                ConditionExpression="attribute_not_exists(#count) OR #count < :limit",
                ExpressionAttributeNames={"#ttl": "expires_at", "#count": "request_count"},
                ExpressionAttributeValues={":ttl": window * 60 + 180, ":one": 1, ":limit": self._limit},
            )
        except Exception as exc:
            if exc.__class__.__name__ == "ConditionalCheckFailedException":
                raise RateLimitExceeded("tenant request quota exceeded") from exc
            raise ServiceUnavailable("tenant request quota could not be checked") from exc
