"""Tenant-scoped deterministic customer profitability aggregation.

No I/O beyond the repository protocol, no LLM, no FX conversion. A period
completeness manifest is mandatory: an empty query is not proof of zero cost.
"""
from __future__ import annotations

import calendar
import hashlib
import json
import re
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from decimal import Context, Decimal, InvalidOperation, localcontext
from typing import Any

from marginguard.financial.engine import (
    CALC_VERSION,
    Completeness,
    MarginInput,
    compute_labour_cost,
    compute_margin,
)

D = Decimal
CLOUD_CATEGORIES = frozenset({
    "aws_compute", "aws_storage", "aws_network", "aws_database", "aws_ai_inference",
})
OTHER_CATEGORIES = frozenset({"software", "licence", "vendor", "other_direct", "credit", "refund"})
APPROVED = "approved"


@dataclass(frozen=True)
class PeriodCompleteness:
    """Explicit source-close assertions supplied by a trusted import/close workflow.

    A true flag means the source for that component is complete for the entire
    customer-period. False means unknown/incomplete, never zero.
    """
    revenue: bool = False
    cloud_cost: bool = False
    labour: bool = False
    other_direct_cost: bool = False


@dataclass(frozen=True)
class CustomerProfitability:
    tenant_id: str
    customer_id: str
    period: str
    currency: str
    contract_value: Decimal | None
    revenue: Decimal | None
    aws_direct_cost: Decimal | None
    aws_allocated_cost: Decimal | None
    cloud_cost: Decimal | None
    labour_cost: Decimal | None
    other_direct_cost: Decimal | None
    direct_costs: Decimal | None
    gross_profit: Decimal | None
    gross_margin_pct: Decimal | None
    cost_to_serve: Decimal | None
    completeness: Completeness
    missing: tuple[str, ...]
    allocation_methods: tuple[str, ...]
    source_record_ids: tuple[str, ...]
    calc_version: int
    input_fingerprint: str


class ProfitabilityService:
    """Calculate one customer-period or a chronological margin trend."""

    def __init__(self, repository: Any) -> None:
        self._repository = repository

    @staticmethod
    def _month_bounds(period: str) -> tuple[date, date, int]:
        if not isinstance(period, str) or not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", period):
            raise ValueError("period must be a valid YYYY-MM month")
        try:
            year, month = (int(part) for part in period.split("-"))
            first = date(year, month, 1)
        except (ValueError, TypeError) as exc:
            raise ValueError("period must be a valid YYYY-MM month") from exc
        return first, date(year, month, calendar.monthrange(year, month)[1]), calendar.monthrange(year, month)[1]

    @staticmethod
    def _amount(record: dict[str, Any], field: str) -> Decimal:
        value = record.get(field)
        if not isinstance(value, str):
            raise TypeError(f"{field} must be a decimal string in canonical records")
        try:
            amount = D(value)
        except InvalidOperation as exc:
            raise ValueError(f"{field} must be a valid decimal string") from exc
        if not amount.is_finite():
            raise ValueError(f"{field} must be finite")
        return amount

    @staticmethod
    def _month_revenue(contract: dict[str, Any], first: date, last: date, days: int) -> Decimal:
        start = date.fromisoformat(contract["service_start"])
        end = date.fromisoformat(contract["service_end"]) if contract.get("service_end") else last
        active_start, active_end = max(start, first), min(end, last)
        if active_start > active_end:
            return D(0)
        recurring = ProfitabilityService._amount(contract, "recurring_revenue")
        period = contract["revenue_period"]
        divisor = {"monthly": D(1), "quarterly": D(3), "annual": D(12)}.get(period)
        if divisor is None:
            raise ValueError("one_time and variable contract revenue require explicit revenue ledger records")
        with localcontext(Context(prec=34)):
            monthly = recurring / divisor
            active_days = D((active_end - active_start).days + 1)
            return monthly * active_days / D(days)

    def calculate(
        self,
        *,
        tenant_id: str,
        customer_id: str,
        period: str,
        completeness: PeriodCompleteness,
    ) -> CustomerProfitability:
        if not tenant_id or not customer_id:
            raise ValueError("tenant_id and customer_id are required")
        if not isinstance(completeness, PeriodCompleteness):
            raise TypeError("an explicit PeriodCompleteness manifest is required")
        if any(not isinstance(value, bool) for value in asdict(completeness).values()):
            raise TypeError("period completeness flags must be booleans")
        first, last, days = self._month_bounds(period)
        customer = self._repository.get(tenant_id, "customer", customer_id)
        if customer is None:
            raise ValueError("customer does not exist in this tenant")
        currency = customer["billing_currency"]
        contracts = [
            row for row in self._repository.list(tenant_id, "contract")
            if row.get("customer_id") == customer_id and row.get("status") not in {"draft", "paused"}
        ]
        revenue_values: list[Decimal] = []
        contract_values: list[Decimal] = []
        revenue_missing = not completeness.revenue
        source_ids: set[str] = {customer_id}
        for contract in contracts:
            source_ids.add(contract["id"])
            if contract.get("currency") != currency:
                revenue_missing = True
                continue
            if contract.get("status") in {"expired", "terminated"} and not contract.get("service_end"):
                revenue_missing = True
                continue
            if contract.get("revenue_period") in {"one_time", "variable"}:
                if self._amount(contract, "recurring_revenue") != 0:
                    revenue_missing = True
                continue
            try:
                monthly = self._month_revenue(contract, first, last, days)
                revenue_values.append(monthly)
                if monthly > 0 and contract.get("status") == "active" and contract.get("revenue_period") in {"monthly", "quarterly", "annual"}:
                    divisor = {"monthly": D(1), "quarterly": D(3), "annual": D(12)}[contract["revenue_period"]]
                    with localcontext(Context(prec=34)):
                        contract_values.append(self._amount(contract, "recurring_revenue") / divisor)
            except (ValueError, KeyError):
                revenue_missing = True
        revenue_rows = [
            row for row in self._repository.list(tenant_id, "revenue")
            if row.get("customer_id") == customer_id and row.get("period") == period
        ]
        for row in revenue_rows:
            source_ids.add(row["id"])
            if row.get("currency") != currency:
                revenue_missing = True
                continue
            contract_id = row.get("contract_id")
            if contract_id:
                referenced_contract = self._repository.get(tenant_id, "contract", contract_id)
                if referenced_contract is None or referenced_contract.get("customer_id") != customer_id:
                    revenue_missing = True
                    continue
            revenue_amount = self._amount(row, "amount")
            if revenue_amount < 0 and row.get("revenue_type") != "adjustment":
                raise ValueError("negative revenue is permitted only for explicit adjustment/refund records")
            revenue_values.append(revenue_amount)
        with localcontext(Context(prec=34)):
            revenue = sum(revenue_values, D(0))
            contract_value = sum(contract_values, D(0))

        period_costs = [
            row for row in self._repository.list(tenant_id, "cost")
            if row.get("period") == period
        ]
        cost_currency_mismatch = any(
            row.get("currency") != currency
            and (row.get("customer_id") == customer_id or row.get("allocation_scope") in {"shared", "unallocated"})
            for row in period_costs
        )
        all_costs = [row for row in period_costs if row.get("currency") == currency]
        source_ids.update(
            row["id"] for row in period_costs
            if row.get("currency") != currency
            and (row.get("customer_id") == customer_id or row.get("allocation_scope") in {"shared", "unallocated"})
        )
        evidence_rows = self._repository.list(tenant_id, "evidence")
        correction_rows = [
            row for row in evidence_rows
            if row.get("source_system") == "margin_guard_cost_correction"
            and row.get("extracted_fields", {}).get("original_cost_id")
        ]
        period_cost_ids = {row["id"] for row in period_costs}
        allocation_evidence = [
            row for row in evidence_rows
            if row.get("source_system") == "margin_guard_cost_allocation"
            and row.get("extracted_fields", {}).get("shared_cost_id") in period_cost_ids
        ]
        source_ids.update(row["id"] for row in allocation_evidence)
        superseded_cost_ids: set[str] = set()
        for correction in correction_rows:
            fields = correction.get("extracted_fields", {})
            if fields.get("original_cost_id") in period_cost_ids or fields.get("reversed_cost_id") in period_cost_ids:
                source_ids.add(correction["id"])
            superseded_cost_ids.update(
                value for value in (
                    fields.get("original_cost_id"), fields.get("reversed_cost_id"),
                    fields.get("reversal_cost_id"),
                ) if value
            )
        allocated_from = {
            ref["id"]
            for row in all_costs
            for ref in row.get("external_refs", [])
            if ref.get("system") == "margin_guard_shared_cost" and ref.get("id") not in superseded_cost_ids
        }
        unresolved_shared = any(
            row.get("allocation_scope") in {"shared", "unallocated"}
            and row["id"] not in allocated_from
            and row["id"] not in superseded_cost_ids
            for row in all_costs
        )
        aws_direct_values: list[Decimal] = []
        aws_allocated_values: list[Decimal] = []
        other_values: list[Decimal] = []
        cloud_values: list[Decimal] = []
        allocation_methods: set[str] = set()
        for cost in all_costs:
            if cost.get("allocation_scope") in {"shared", "unallocated"} and cost["id"] in superseded_cost_ids:
                source_ids.add(cost["id"])
                continue
            if cost.get("allocation_scope") in {"shared", "unallocated"} and cost["id"] not in allocated_from:
                source_ids.add(cost["id"])
                continue
            if cost.get("allocation_scope") != "customer" or cost.get("customer_id") != customer_id:
                continue
            if any(
                ref.get("system") == "margin_guard_shared_cost" and ref.get("id") in superseded_cost_ids
                for ref in cost.get("external_refs", [])
            ):
                source_ids.add(cost["id"])
                continue
            source_ids.add(cost["id"])
            amount = self._amount(cost, "amount")
            from_shared = any(ref.get("system") == "margin_guard_shared_cost" for ref in cost.get("external_refs", []))
            if from_shared:
                allocation_methods.add(cost.get("allocation_policy", cost.get("allocation_method", "manual")))
                source_ids.update(
                    ref["id"] for ref in cost.get("external_refs", [])
                    if ref.get("system") == "margin_guard_shared_cost"
                )
            is_aws = bool(cost.get("aws_account_id") or cost.get("aws_service") or cost.get("cost_basis"))
            if cost.get("cost_category") in CLOUD_CATEGORIES or is_aws:
                cloud_values.append(amount)
                if from_shared:
                    aws_allocated_values.append(amount)
                else:
                    aws_direct_values.append(amount)
            else:
                other_values.append(amount)
        with localcontext(Context(prec=34)):
            aws_direct = sum(aws_direct_values, D(0))
            aws_allocated = sum(aws_allocated_values, D(0))
            cloud_total = sum(cloud_values, D(0))
            other_cost = sum(other_values, D(0))

        labour_rows = [
            row for row in self._repository.list(tenant_id, "labour")
            if row.get("customer_id") == customer_id and row.get("period") == period
        ]
        labour_entries: list[tuple[Decimal, Decimal]] = []
        labour_missing = not completeness.labour
        for entry in labour_rows:
            source_ids.add(entry["id"])
            if entry.get("currency") != currency:
                labour_missing = True
                continue
            if entry.get("approval_status") == "rejected":
                continue
            if entry.get("approval_status") != APPROVED:
                labour_missing = True
                continue
            labour_entries.append((self._amount(entry, "hours"), self._amount(entry, "hourly_rate")))
        labour = compute_labour_cost(labour_entries) if not labour_missing else None

        missing: list[str] = []
        if revenue_missing:
            missing.append("revenue")
        if not completeness.cloud_cost or unresolved_shared or cost_currency_mismatch:
            missing.append("cloud_cost")
        if labour_missing:
            missing.append("labour_cost")
        if not completeness.other_direct_cost or unresolved_shared or cost_currency_mismatch:
            missing.append("other_direct_cost")

        revenue_value = revenue if not revenue_missing else None
        cloud_value = cloud_total if completeness.cloud_cost and not unresolved_shared and not cost_currency_mismatch else None
        labour_value = labour if not labour_missing else None
        other_value = other_cost if completeness.other_direct_cost and not unresolved_shared and not cost_currency_mismatch else None
        margin = compute_margin(MarginInput(
            tenant_id=tenant_id, customer_id=customer_id, period=period, currency=currency,
            revenue=revenue_value, cloud_cost=cloud_value, labour_cost=labour_value,
            other_direct_cost=other_value, sources=tuple(sorted(source_ids)),
        ))
        fingerprint_payload = {
            "tenant_id": tenant_id, "customer_id": customer_id, "period": period,
            "currency": currency, "completeness": asdict(completeness),
            "source_ids": sorted(source_ids),
            "amounts": [str(revenue_value), str(cloud_value), str(labour_value), str(other_value)],
            "calc_version": CALC_VERSION,
        }
        fingerprint = hashlib.sha256(json.dumps(fingerprint_payload, sort_keys=True).encode()).hexdigest()
        return CustomerProfitability(
            tenant_id=tenant_id, customer_id=customer_id, period=period, currency=currency,
            contract_value=contract_value if completeness.revenue and not revenue_missing else None,
            revenue=margin.revenue, aws_direct_cost=aws_direct if cloud_value is not None else None,
            aws_allocated_cost=aws_allocated if cloud_value is not None else None,
            cloud_cost=cloud_value, labour_cost=labour_value, other_direct_cost=other_value,
            direct_costs=margin.direct_costs, gross_profit=margin.gross_profit,
            gross_margin_pct=margin.gross_margin_pct, cost_to_serve=margin.direct_costs,
            completeness=margin.completeness, missing=tuple(missing),
            allocation_methods=tuple(sorted(allocation_methods)),
            source_record_ids=tuple(sorted(source_ids)), calc_version=CALC_VERSION,
            input_fingerprint=fingerprint,
        )


    def calculate_and_record(
        self, *, tenant_id: str, customer_id: str, period: str,
        completeness: PeriodCompleteness, actor_sub: str,
    ) -> CustomerProfitability:
        """Calculate and persist an immutable, idempotent calculation evidence record."""
        if not actor_sub or not actor_sub.strip():
            raise ValueError("actor_sub is required for an auditable calculation")
        result = self.calculate(
            tenant_id=tenant_id, customer_id=customer_id, period=period,
            completeness=completeness,
        )
        evidence_id = "margin_" + result.input_fingerprint[:40]
        now = datetime.now(UTC).isoformat().replace("+00:00", "Z")
        evidence = {
            "schema_version": "1.0", "tenant_id": tenant_id, "id": evidence_id,
            "created_at": now, "updated_at": now,
            "source": {"system": "margin_guard_financial_engine",
                       "record_id": result.input_fingerprint, "retrieved_at": now},
            "evidence_type": "calculation", "subject_type": "margin_result",
            "subject_id": evidence_id, "observed_at": now, "captured_at": now,
            "source_system": "margin_guard_financial_engine",
            "source_record_id": result.input_fingerprint,
            "integrity_status": "verified", "visibility": "tenant",
            "summary": (f"Customer profitability {customer_id} for {period}; "
                        f"calc_version={result.calc_version}; "
                        f"completeness={result.completeness.value}; actor={actor_sub}"),
            "extracted_fields": {
                "calc_version": str(result.calc_version),
                "input_fingerprint": result.input_fingerprint,
                "revenue": str(result.revenue) if result.revenue is not None else None,
                "cloud_cost": str(result.cloud_cost) if result.cloud_cost is not None else None,
                "labour_cost": str(result.labour_cost) if result.labour_cost is not None else None,
                "other_direct_cost": str(result.other_direct_cost) if result.other_direct_cost is not None else None,
                "direct_costs": str(result.direct_costs) if result.direct_costs is not None else None,
                "gross_profit": str(result.gross_profit) if result.gross_profit is not None else None,
                "gross_margin_pct": str(result.gross_margin_pct) if result.gross_margin_pct is not None else None,
                "completeness": result.completeness.value,
                "missing_components": ",".join(result.missing),
                "allocation_methods": ",".join(result.allocation_methods),
                "source_record_ids_json": json.dumps(list(result.source_record_ids), separators=(",", ":")),
                "currency": result.currency, "period": period, "actor_sub": actor_sub,
                "revenue_complete": completeness.revenue,
                "cloud_cost_complete": completeness.cloud_cost,
                "labour_complete": completeness.labour,
                "other_direct_cost_complete": completeness.other_direct_cost,
            },
            "_entity_type": "evidence",
        }
        existing = self._repository.get(tenant_id, "evidence", evidence_id)
        if existing is None:
            self._repository.put_many_atomic(tenant_id, [evidence])
        elif existing.get("source_record_id") != result.input_fingerprint:
            raise ValueError("immutable calculation evidence ID conflicts with different inputs")
        return result

    def trend(
        self, *, tenant_id: str, customer_id: str, periods: tuple[str, ...],
        completeness_by_period: dict[str, PeriodCompleteness],
    ) -> list[CustomerProfitability]:
        if not periods or len(periods) > 24 or len(set(periods)) != len(periods):
            raise ValueError("trend requires 1 to 24 unique periods")
        return [
            self.calculate(
                tenant_id=tenant_id, customer_id=customer_id, period=period,
                completeness=completeness_by_period.get(period, PeriodCompleteness()),
            )
            for period in sorted(periods)
        ]
