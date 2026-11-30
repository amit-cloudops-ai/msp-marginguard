"""Append-only, auditable cost correction and shared-cost allocation services."""
from __future__ import annotations

import hashlib
import json
import re
from datetime import UTC, datetime
from decimal import Context, Decimal, InvalidOperation, localcontext
from typing import Any

D = Decimal


def _stable(prefix: str, *parts: str) -> str:
    raw = "|".join(parts)
    return f"{prefix}_{hashlib.sha256(raw.encode()).hexdigest()[:40]}"


def _now(clock: Any = None) -> str:
    value = (clock or (lambda: datetime.now(UTC)))()
    if value.tzinfo is None:
        raise ValueError("clock must return an offset-aware datetime")
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


class CostCorrectionService:
    """Correct a changed cost by appending reversal + replacement + evidence.

    The original record is never updated/deleted. The three records are committed
    atomically through the repository's transaction boundary.
    """

    def __init__(self, repository: Any, clock: Any = None) -> None:
        self._repository = repository
        self._clock = clock

    def correct(
        self, *, tenant_id: str, original_cost_id: str, replacement_amount: str,
        reason: str, actor_sub: str, correction_id: str,
    ) -> dict[str, str]:
        if not all(isinstance(v, str) and v.strip() for v in (
            tenant_id, original_cost_id, reason, actor_sub, correction_id
        )):
            raise ValueError("tenant, source cost, reason, actor and correction ID are required")
        if len(reason) > 250 or len(correction_id) > 48 or len(actor_sub) > 128:
            raise ValueError("correction reason, ID or actor exceeds its limit")
        original = self._repository.get(tenant_id, "cost", original_cost_id)
        if original is None:
            raise ValueError("original cost does not exist in this tenant")
        if original.get("allocation_scope") not in {"customer", "shared", "unallocated"}:
            raise ValueError("original cost has an unsupported allocation scope")
        if not isinstance(replacement_amount, str):
            raise TypeError("replacement_amount must be a decimal string")
        if not re.fullmatch(r"-?(0|[1-9][0-9]*)(\.[0-9]+)?", replacement_amount):
            raise ValueError("replacement_amount must use canonical decimal-string notation")
        try:
            amount = D(replacement_amount)
        except InvalidOperation as exc:
            raise ValueError("replacement_amount must be a valid decimal string") from exc
        if not amount.is_finite():
            raise ValueError("replacement amount must be finite")
        reversal_id = _stable("costrev", original_cost_id, correction_id)
        replacement_id = _stable("costfix", original_cost_id, correction_id)
        evidence_id = _stable("evidence", original_cost_id, correction_id)
        existing_evidence = self._repository.get(tenant_id, "evidence", evidence_id)
        if existing_evidence is not None:
            fields = existing_evidence.get("extracted_fields", {})
            if fields.get("new_amount") != format(amount, "f"):
                raise ValueError("correction ID already exists with different correction values")
            return {
                "correction_id": correction_id, "reversal_cost_id": reversal_id,
                "replacement_cost_id": replacement_id, "evidence_id": evidence_id,
                "status": "already_applied",
            }
        prior_corrections = [
            item for item in self._repository.list(tenant_id, "evidence")
            if item.get("evidence_type") == "calculation"
            and item.get("extracted_fields", {}).get("original_cost_id") == original_cost_id
        ]
        current_cost = original
        if prior_corrections:
            latest = max(prior_corrections, key=lambda item: (item.get("created_at", ""), item.get("source_record_id", "")))
            current_id = latest.get("extracted_fields", {}).get("replacement_cost_id")
            current_cost = self._repository.get(tenant_id, "cost", current_id) if current_id else None
            if current_cost is None:
                raise ValueError("latest corrected cost record is missing; manual ledger review is required")
        old_amount = D(current_cost["amount"])
        if amount == old_amount:
            raise ValueError("replacement amount is unchanged")
        now = _now(self._clock)
        common = {
            "schema_version": "1.0", "tenant_id": tenant_id,
            "created_at": now, "updated_at": now,
            "customer_id": current_cost["customer_id"], "period": current_cost["period"],
            "occurred_at": current_cost["occurred_at"], "cost_category": current_cost["cost_category"],
            "currency": current_cost["currency"], "allocation_scope": current_cost["allocation_scope"],
            "allocation_method": current_cost["allocation_method"], "allocation_version": f"correction:{correction_id}",
            "original_cost_id": original_cost_id,
            "description": f"Audited correction {correction_id}: {reason}",
        }
        def cost_record(record_id: str, amount_value: Decimal, source_record_id: str, label: str) -> dict[str, Any]:
            record = {
                **common, "id": record_id, "amount": format(amount_value, "f"),
                "source": {"system": "margin_guard_cost_correction", "record_id": source_record_id, "retrieved_at": now},
                "external_refs": [{"system": "margin_guard_original_cost", "id": original_cost_id}],
                "description": f"{label} for {original_cost_id}; correction {correction_id}: {reason}",
                "_entity_type": "cost",
            }
            for field in ("cost_basis", "allocation_policy", "source_estimated", "aws_account_id", "aws_service", "aws_region", "usage_type", "resource_arn", "credit_reason"):
                if field in current_cost:
                    record[field] = current_cost[field]
            return record
        reversal = cost_record(reversal_id, -old_amount, f"{original_cost_id}:{correction_id}:reversal", "Reversal")
        replacement = cost_record(replacement_id, amount, f"{original_cost_id}:{correction_id}:replacement", "Replacement")
        evidence = {
            "schema_version": "1.0", "tenant_id": tenant_id, "id": evidence_id,
            "created_at": now, "updated_at": now,
            "source": {"system": "margin_guard_cost_correction", "record_id": f"{original_cost_id}:{correction_id}", "retrieved_at": now},
            "evidence_type": "calculation", "subject_type": "cost", "subject_id": replacement_id,
            "observed_at": now, "captured_at": now, "source_system": "margin_guard_cost_correction",
            "source_record_id": f"{original_cost_id}:{correction_id}", "integrity_status": "verified", "visibility": "tenant",
            "summary": f"Actor {actor_sub} corrected cost {original_cost_id} from {old_amount} to {amount}. Reason: {reason}",
            "extracted_fields": {
                "original_cost_id": original_cost_id, "reversed_cost_id": current_cost["id"],
                "reversal_cost_id": reversal_id, "replacement_cost_id": replacement_id,
                "old_amount": format(old_amount, "f"),
                "new_amount": format(amount, "f"), "actor_sub": actor_sub,
            },
            "_entity_type": "evidence",
        }
        result = self._repository.put_many_atomic(tenant_id, [reversal, replacement, evidence])
        return {
            "correction_id": correction_id, "reversal_cost_id": reversal_id,
            "replacement_cost_id": replacement_id, "evidence_id": evidence_id,
            "status": "applied" if result["inserted"] == 3 else "already_applied",
        }


class SharedCostAllocationService:
    """Materialize explicit, immutable allocations for a shared cost record."""

    def __init__(self, repository: Any, clock: Any = None) -> None:
        self._repository = repository
        self._clock = clock

    def allocate(
        self, *, tenant_id: str, shared_cost_id: str, allocation_version: str,
        weights: dict[str, str], actor_sub: str, allocation_method: str = "manual",
    ) -> dict[str, Any]:
        if not isinstance(weights, dict) or not weights or not isinstance(allocation_version, str) or not allocation_version or len(allocation_version) > 64 or not isinstance(actor_sub, str) or not actor_sub or len(actor_sub) > 128:
            raise ValueError("allocation version, actor and customer allocation inputs are required")
        if not isinstance(allocation_method, str) or allocation_method not in {"manual", "equal_share", "usage_weighted", "revenue_weighted"}:
            raise ValueError("unsupported shared-cost allocation method")
        source = self._repository.get(tenant_id, "cost", shared_cost_id)
        if source is None or source.get("allocation_scope") not in {"shared", "unallocated"}:
            raise ValueError("source must be an existing shared or unallocated cost in this tenant")
        amount = D(source["amount"])
        if any(not isinstance(key, str) or not isinstance(value, str) for key, value in weights.items()):
            raise TypeError("allocation weights must map string customer IDs to decimal strings")
        try:
            parsed = {key: D(value) for key, value in weights.items()}
        except (InvalidOperation, TypeError) as exc:
            raise ValueError("allocation values must be decimal strings") from exc
        if any(not value.is_finite() for value in parsed.values()):
            raise ValueError("allocation inputs must be finite")
        if allocation_method == "manual":
            if amount >= 0 and any(value < 0 for value in parsed.values()):
                raise ValueError("positive cost allocations cannot contain negative shares")
            if amount < 0 and any(value > 0 for value in parsed.values()):
                raise ValueError("negative credit allocations cannot contain positive shares")
        elif any(value < 0 for value in parsed.values()):
            raise ValueError("allocation weights must be non-negative")
        if allocation_method == "manual" and sum(parsed.values(), D(0)) != amount:
            raise ValueError("manual allocations must sum exactly to the shared cost amount")
        if allocation_method != "manual" and sum(parsed.values(), D(0)) <= 0:
            raise ValueError("allocation weights must have a positive total")
        customers = {row["id"] for row in self._repository.list(tenant_id, "customer")}
        if not set(parsed).issubset(customers):
            raise ValueError("every allocation recipient must be a customer in this tenant")
        evidence_id = _stable("evidence", shared_cost_id, allocation_version)
        existing_evidence = self._repository.get(tenant_id, "evidence", evidence_id)
        if existing_evidence is not None:
            fields = existing_evidence.get("extracted_fields", {})
            expected_weights = json.dumps({key: format(value, "f") for key, value in sorted(parsed.items())}, sort_keys=True)
            if fields.get("allocation_method") != allocation_method or fields.get("weights_json") != expected_weights:
                raise ValueError("allocation version already exists with different method or weights")
            return {
                "shared_cost_id": shared_cost_id, "allocation_version": allocation_version,
                "records": len(fields.get("customer_ids", "").split(",")),
                "evidence_id": evidence_id, "inserted": 0, "duplicates": 0,
                "allocated_amount": fields.get("allocated_amount"), "currency": source["currency"],
            }
        now = _now(self._clock)
        total_weight = sum(parsed.values(), D(0))
        ordered = sorted(parsed.items())
        allocated = D(0)
        records = []
        for index, (customer_id, weight) in enumerate(ordered):
            with localcontext(Context(prec=34)):
                if allocation_method == "manual":
                    share = weight
                elif allocation_method == "equal_share":
                    share = amount / D(len(ordered))
                else:
                    share = amount - allocated if index == len(ordered) - 1 else amount * weight / total_weight
                if index == len(ordered) - 1 and allocation_method != "manual":
                    share = amount - allocated
                allocated += share
            record_id = _stable("alloc", shared_cost_id, allocation_version, customer_id)
            records.append({
                "schema_version": "1.0", "tenant_id": tenant_id, "id": record_id,
                "created_at": now, "updated_at": now,
                "source": {
                    "system": "margin_guard_cost_allocation",
                    "record_id": f"{shared_cost_id}:{allocation_version}:{customer_id}",
                    "retrieved_at": now,
                },
                "customer_id": customer_id, "period": source["period"],
                "occurred_at": source["occurred_at"], "cost_category": source["cost_category"],
                "amount": format(share, "f"), "currency": source["currency"],
                "allocation_scope": "customer", "allocation_method": "manual",
                "allocation_policy": allocation_method, "allocation_version": allocation_version,
                "original_cost_id": shared_cost_id,
                "description": f"Allocated from shared cost {shared_cost_id} using approved weights; version {allocation_version}; actor {actor_sub}",
                "external_refs": [{"system": "margin_guard_shared_cost", "id": shared_cost_id}],
                "_entity_type": "cost",
            })
            for field in ("cost_basis", "source_estimated", "aws_account_id", "aws_service", "aws_region", "usage_type", "resource_arn", "credit_reason"):
                if field in source:
                    records[-1][field] = source[field]
        if len(records) > 32:
            raise ValueError("allocation exceeds atomic transaction limit of 32 customers plus audit evidence")
        evidence = {
            "schema_version": "1.0", "tenant_id": tenant_id, "id": evidence_id,
            "created_at": now, "updated_at": now,
            "source": {"system": "margin_guard_cost_allocation", "record_id": f"{shared_cost_id}:{allocation_version}", "retrieved_at": now},
            "evidence_type": "calculation", "subject_type": "cost", "subject_id": shared_cost_id,
            "observed_at": now, "captured_at": now,
            "source_system": "margin_guard_cost_allocation",
            "source_record_id": f"{shared_cost_id}:{allocation_version}",
            "integrity_status": "verified", "visibility": "tenant",
            "summary": f"Shared cost {shared_cost_id} allocated using {allocation_method}; version {allocation_version}; actor {actor_sub}",
            "extracted_fields": {
                "shared_cost_id": shared_cost_id, "allocation_version": allocation_version,
                "allocation_method": allocation_method, "actor_sub": actor_sub,
                "allocated_amount": format(allocated, "f"),
                "customer_ids": ",".join(customer_id for customer_id, _ in ordered),
                "weights_json": json.dumps({customer_id: format(weight, "f") for customer_id, weight in ordered}, sort_keys=True),
                "allocation_amounts_json": json.dumps({row["customer_id"]: row["amount"] for row in records}, sort_keys=True),
            },
            "_entity_type": "evidence",
        }
        records.append(evidence)
        result = self._repository.put_many_atomic(tenant_id, records)
        return {
            "shared_cost_id": shared_cost_id, "allocation_version": allocation_version,
            "records": len(records) - 1, "evidence_id": evidence_id, "inserted": result["inserted"],
            "duplicates": result["duplicates"], "allocated_amount": format(allocated, "f"),
            "currency": source["currency"],
        }
