"""Tenant-scoped deterministic customer profitability aggregation.

No I/O beyond the repository protocol, no LLM, no FX conversion. A period
completeness manifest is mandatory: an empty query is not proof of zero cost.
"""
from __future__ import annotations

import calendar
import hashlib
import json
from dataclasses import asdict, dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from marginguard.financial.engine import CALC_VERSION, Completeness, MarginInput, compute_margin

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
            raise ValueError(f"{field} must be a decimal string in canonical records")
        amount = D(value)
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
        first, last, days = self._month_bounds(period)
        customer = self._repository.get(tenant_id, "customer", customer_id)
        if customer is None:
            raise ValueError("customer does not exist in this tenant")
        currency = customer["billing_currency"]

        contracts = [
            row for row in self._repository.list(tenant_id, "contract")
            if row.get("customer_id") == customer_id and row.get("status") != "draft"
        ]
        revenue = D(0)
        contract_value = D(0)
        revenue_missing = not completeness.revenue
        source_ids: set[str] = {customer_id}
        for contract in contracts:
            source_ids.add(contract["id"])
            if contract.get("currency") != currency:
                revenue_missing = True
                continue
            try:
                value = self._month_revenue(contract, first, last, days)
            except (ValueError, KeyError):
                revenue_missing = True
                continue
            revenue += value
            if contract.get("status") == "active":
                contract_value += self._amount(contract, "recurring_revenue")

        costs = [
            row for row in self._repository.list(tenant_id, "cost")
            if row.get("period") == period and row.get("currency") == currency
        ]
        customer_costs = D(0)
        aws_direct = D(0)
        aws_allocated = D(0)
        other_cost = D(0)
        allocation_methods: set[str] = set()
        unallocated_exists = False
        active_customers = [
            row for row in self._repository.list(tenant_id, "customer")
            if row.get("status") == "active" and row.get("billing_currency") == currency
        ]
        for cost in costs:
            source_ids.add(cost["id"])
            scope = cost.get("allocation_scope")
            amount = self._amount(cost, "amount")
            category = cost.get("cost_category")
            attributed: Decimal | None = None
            allocated = False
            if scope == "customer" and cost.get("customer_id") == customer_id:
                attributed = amount
            elif scope == "shared":
                method = cost.get("allocation_method")
                allocation_methods.add(str(method))
                if method == "equal_share" and active_customers:
                    attributed = amount / D(len(active_customers))
                    allocated = True
                elif method == "revenue_weighted" and not revenue_missing:
                    revenues: dict[str, Decimal] = {}
                    for item in active_customers:
                        service = ProfitabilityService(self._repository)
                        candidate_contracts = [
                            c for c in contracts if c.get("customer_id") == item["id"]
                        ] if item["id"] == customer_id else [
                            c for c in self._repository.list(tenant_id, "contract")
                            if c.get("customer_id") == item["id"] and c.get("status") != "draft"
                        ]
                        try:
                            revenues[item["id"]] = sum(
                                (service._month_revenue(c, first, last, days) for c in candidate_contracts),
                                D(0),
                            )
                        except (ValueError, KeyError):
                            revenues[item["id"]] = D(0)
                    total_revenue = sum(revenues.values(), D(0))
                    if total_revenue > 0:
                        attributed = amount * revenues.get(customer_id, D(0)) / total_revenue
                        allocated = True
                # usage_weighted/manual require explicit customer allocation
                # records; they are never guessed by this service.
            elif scope == "unallocated":
                unallocated_exists = True
            if attributed is None:
                continue
            customer_costs += attributed
            if category in CLOUD_CATEGORIES:
                if allocated:
                    aws_allocated += attributed
                else:
                    aws_direct += attributed
            elif category in OTHER_CATEGORIES:
                other_cost += attributed
            else:
                other_cost += attributed

        labour_rows = [
            row for row in self._repository.list(tenant_id, "labour")
            if row.get("customer_id") == customer_id and row.get("period") == period
        ]
        labour = D(0)
        labour_missing = not completeness.labour or not labour_rows
        for entry in labour_rows:
            source_ids.add(entry["id"])
            if entry.get("currency") != currency:
                labour_missing = True
                continue
            if entry.get("approval_status") != APPROVED:
                labour_missing = True
                continue
            hours, rate = self._amount(entry, "hours"), self._amount(entry, "hourly_rate")
            labour += hours * rate

        missing: list[str] = []
        if revenue_missing:
            missing.append("revenue")
        if not completeness.cloud_cost or unallocated_exists:
            missing.append("cloud_cost")
        if labour_missing:
            missing.append("labour_cost")
        if not completeness.other_direct_cost:
            missing.append("other_direct_cost")

        # Missing components remain None; verified empty components are zero.
        cloud_value = customer_costs - other_cost if completeness.cloud_cost and not unallocated_exists else None
        labour_value = labour if not labour_missing else None
        other_value = other_cost if completeness.other_direct_cost else None
        revenue_value = revenue if not revenue_missing else None

        margin = compute_margin(MarginInput(
            tenant_id=tenant_id,
            customer_id=customer_id,
            period=period,
            currency=currency,
            revenue=revenue_value,
            cloud_cost=cloud_value,
            labour_cost=labour_value,
            other_direct_cost=other_value,
            sources=tuple(sorted(source_ids)),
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
            contract_value=contract_value if completeness.revenue else None,
            revenue=margin.revenue, aws_direct_cost=aws_direct if cloud_value is not None else None,
            aws_allocated_cost=aws_allocated if cloud_value is not None else None,
            cloud_cost=cloud_value, labour_cost=margin.gross_profit * D(0) + labour_value if labour_value is not None and margin.gross_profit is not None else labour_value,
            other_direct_cost=other_value, direct_costs=margin.direct_costs,
            gross_profit=margin.gross_profit, gross_margin_pct=margin.gross_margin_pct,
            cost_to_serve=margin.direct_costs, completeness=margin.completeness,
            missing=tuple(missing), allocation_methods=tuple(sorted(allocation_methods)),
            source_record_ids=tuple(sorted(source_ids)), calc_version=CALC_VERSION,
            input_fingerprint=fingerprint,
        )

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
