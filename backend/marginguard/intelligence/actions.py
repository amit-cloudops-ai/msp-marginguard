"""Tenant-scoped human approval workflow and append-only audit records."""
from __future__ import annotations

import hashlib
import json
import re
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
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
        if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])",period):
            raise ActionError("period must be a valid YYYY-MM month")
        if self.repository.get(tenant_id,"customer",customer_id) is None:
            raise ActionError("customer does not exist in this tenant")
        if confidence not in {"low", "medium", "high"}:
            raise ActionError("confidence must be low, medium or high")
        if not isinstance(evidence_ids, list) or not evidence_ids or len(evidence_ids) > 20 or any(not isinstance(v,str) or not v for v in evidence_ids) or len(set(evidence_ids)) != len(evidence_ids):
            raise ActionError("between one and twenty unique evidence IDs are required")
        if not isinstance(limitations,list) or len(limitations) > 10 or any(not isinstance(v,str) or not v.strip() or len(v) > 300 for v in limitations):
            raise ActionError("limitations must contain at most ten non-empty strings of 300 characters")
        if not isinstance(title,str) or len(title) > 160 or not isinstance(description,str) or len(description) > 1000:
            raise ActionError("title or description exceeds the allowed length")
        if not isinstance(owner,str) or not owner.strip() or len(owner) > 128:
            raise ActionError("an accountable owner is required")
        if not isinstance(estimated_impact,dict) or not estimated_impact or estimated_impact.get("currency") not in {"INR","USD","EUR","GBP"}:
            raise ActionError("estimated impact must include a supported currency and decimal impact values")
        allowed_impact = {"currency","gross_profit_delta","gross_margin_delta_pp","direct_cost_delta","revenue_delta","annualized_savings"}
        if len(estimated_impact) > 8 or set(estimated_impact) - allowed_impact:
            raise ActionError("estimated impact contains unsupported fields")
        for key,value in estimated_impact.items():
            if key == "currency":
                continue
            if not isinstance(value,str):
                raise ActionError("estimated impact values must be decimal strings")
            try:
                amount = Decimal(value)
            except InvalidOperation as exc:
                raise ActionError("estimated impact values must be valid decimal strings") from exc
            if not amount.is_finite():
                raise ActionError("estimated impact values must be finite")
        for evidence_id in evidence_ids:
            record = self.repository.get(tenant_id, "evidence", evidence_id)
            finding = self.repository.get(tenant_id, "finding", evidence_id)
            if record is None and finding is None:
                raise ActionError("every evidence ID must resolve within the active tenant")
        now = self._now()
        raw = json.dumps([tenant_id, customer_id, period, title, description, sorted(evidence_ids),
            estimated_impact, confidence, sorted(limitations), owner], sort_keys=True, separators=(",", ":"))
        action_id = hashlib.sha256(raw.encode()).hexdigest()[:32]
        evidence_ids = sorted(evidence_ids)
        limitations = sorted(limitations)
        record = {"schema_version":"1.0","id":action_id,"tenant_id":tenant_id,"customer_id":customer_id,
            "period":period,"title":title,"description":description,"evidence_ids":evidence_ids,
            "estimated_impact":estimated_impact,"confidence":confidence,"limitations":limitations,
            "owner":owner,"status":"PENDING","created_at":now,"updated_at":now,
            "source":{"system":"margin_guard_action_centre","record_id":action_id}}
        try:
            audit = self._audit_record(tenant_id, action_id, actor_sub, "CREATED", {"status":"PENDING"}, now)
            self.repository.put_many_atomic(tenant_id,[{"_entity_type":"recommendation",**record}, audit])
        except Exception as exc:
            raise RepositoryError("recommendation could not be persisted") from exc
        return record

    def decide(self, *, tenant_id: str, action_id: str, decision: str, actor_sub: str, reason: str) -> dict[str, Any]:
        if decision not in {"APPROVED","REJECTED"} or not isinstance(reason,str) or not reason.strip() or not actor_sub:
            raise ActionError("decision must be APPROVED or REJECTED with actor and reason")
        current = self.repository.get(tenant_id, "recommendation", action_id)
        if current is None:
            raise ActionError("recommendation does not exist in this tenant")
        decisions = [row for row in self.repository.list(tenant_id, "recommendation_decision")
                     if row.get("action_id") == action_id]
        if decisions:
            raise ActionError("recommendation already has an immutable decision")
        now = self._now()
        # A stable source key makes concurrent conflicting decisions race-safe: only one
        # decision record can be committed for this recommendation.
        decision_id = hashlib.sha256(f"{tenant_id}:{action_id}:decision".encode()).hexdigest()[:32]
        decision_record = {"_entity_type":"recommendation_decision","schema_version":"1.0",
            "id":decision_id,"tenant_id":tenant_id,"action_id":action_id,"decision":decision,
            "decision_reason":reason,"decided_by":actor_sub,"created_at":now,
            "source":{"system":"margin_guard_action_centre_decision","record_id":action_id}}
        audit = self._audit_record(tenant_id, action_id, actor_sub, decision, {"reason":reason}, now)
        try:
            self.repository.put_many_atomic(tenant_id,[decision_record,audit])
        except Exception as exc:
            raise RepositoryError("recommendation decision could not be persisted") from exc
        return {**current,"status":decision,"decision_reason":reason,"decided_by":actor_sub,"updated_at":now}

    def _audit_record(self, tenant_id: str, action_id: str, actor: str, event: str,
                      details: dict[str, Any], now: str) -> dict[str, Any]:
        event_id = hashlib.sha256(f"{tenant_id}:{action_id}:{actor}:{event}:{now}".encode()).hexdigest()[:32]
        return {"_entity_type":"audit_event","schema_version":"1.0","id":event_id,"tenant_id":tenant_id,
            "action_id":action_id,"actor_sub":actor,"event":event,"details":details,"created_at":now,
            "source":{"system":"margin_guard_audit","record_id":event_id}}
