"""Tenant-scoped human approval workflow and append-only audit records."""
from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from typing import Any

from marginguard.ingestion.errors import RepositoryError


class ActionError(ValueError):
    pass


class ActionCentre:
    """Persists recommendations and immutable audit events in the tenant ledger."""

    def __init__(self, repository: Any, clock=lambda: datetime.now(UTC)) -> None:
        self.repository = repository
        self.clock = clock

    def _now(self) -> str:
        value = self.clock()
        if value.tzinfo is None:
            raise ActionError("audit clock must return a timezone-aware datetime")
        return value.astimezone(UTC).isoformat().replace("+00:00", "Z")

    def create(self, *, tenant_id: str, customer_id: str, period: str, title: str,
               description: str, evidence_ids: list[str], estimated_impact: dict[str, str],
               confidence: str, limitations: list[str], owner: str, actor_sub: str) -> dict[str, Any]:
        if not all([tenant_id, customer_id, period, title, description, actor_sub]):
            raise ActionError("tenant, customer, period, title, description and actor are required")
        if confidence not in {"low", "medium", "high"}:
            raise ActionError("confidence must be low, medium or high")
        if not isinstance(evidence_ids, list) or not evidence_ids or len(set(evidence_ids)) != len(evidence_ids):
            raise ActionError("one or more unique evidence IDs are required")
        for evidence_id in evidence_ids:
            record = self.repository.get(tenant_id, "evidence", evidence_id)
            finding = self.repository.get(tenant_id, "finding", evidence_id)
            if record is None and finding is None:
                raise ActionError("every evidence ID must resolve within the active tenant")
        now = self._now()
        raw = json.dumps([tenant_id, customer_id, period, title, evidence_ids, actor_sub, now], separators=(",", ":"))
        action_id = hashlib.sha256(raw.encode()).hexdigest()[:32]
        record = {"schema_version":"1.0","id":action_id,"tenant_id":tenant_id,"customer_id":customer_id,
            "period":period,"title":title,"description":description,"evidence_ids":evidence_ids,
            "estimated_impact":estimated_impact,"confidence":confidence,"limitations":limitations,
            "owner":owner,"status":"PENDING","created_at":now,"updated_at":now,
            "source":{"system":"margin_guard_action_centre","record_id":action_id}}
        try:
            self.repository.put_many_atomic(tenant_id,[{"_entity_type":"recommendation",**record}])
            self._audit(tenant_id, action_id, actor_sub, "CREATED", {"status":"PENDING"})
        except Exception as exc:
            raise RepositoryError("recommendation could not be persisted") from exc
        return record

    def decide(self, *, tenant_id: str, action_id: str, decision: str, actor_sub: str, reason: str) -> dict[str, Any]:
        if decision not in {"APPROVED","REJECTED"} or not reason.strip() or not actor_sub:
            raise ActionError("decision must be APPROVED or REJECTED with actor and reason")
        current = self.repository.get(tenant_id, "recommendation", action_id)
        if current is None:
            raise ActionError("recommendation does not exist in this tenant")
        if current.get("status") != "PENDING":
            raise ActionError("only pending recommendations can be decided")
        now = self._now()
        updated = {**current,"status":decision,"decision_reason":reason,"decided_by":actor_sub,"updated_at":now}
        try:
            self.repository.put_many_atomic(tenant_id,[{"_entity_type":"recommendation",**updated}])
            self._audit(tenant_id, action_id, actor_sub, decision, {"reason":reason})
        except Exception as exc:
            raise RepositoryError("recommendation decision could not be persisted") from exc
        return updated

    def _audit(self, tenant_id: str, action_id: str, actor: str, event: str, details: dict[str, Any]) -> None:
        now = self._now()
        event_id = hashlib.sha256(f"{tenant_id}:{action_id}:{actor}:{event}:{now}".encode()).hexdigest()[:32]
        record = {"_entity_type":"audit_event","schema_version":"1.0","id":event_id,"tenant_id":tenant_id,
            "action_id":action_id,"actor_sub":actor,"event":event,"details":details,"created_at":now,
            "source":{"system":"margin_guard_audit","record_id":event_id}}
        self.repository.put_many_atomic(tenant_id,[record])
