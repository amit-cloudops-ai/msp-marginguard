"""Deterministic financial engine (calc_version 1). No I/O. No LLM.

Rules (see docs/architecture/financial-model.md):
- Decimal only. Round only at presentation.
- Missing data is None, never 0 -> result is INCOMPLETE.
- Gross margin only (not net profit / EBITDA).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from enum import Enum

CALC_VERSION = 1
_TWO = Decimal("0.01")


class Completeness(str, Enum):
    COMPLETE = "COMPLETE"
    INCOMPLETE = "INCOMPLETE"


@dataclass(frozen=True)
class MarginInput:
    tenant_id: str
    customer_id: str
    period: str  # YYYY-MM
    currency: str
    revenue: Decimal | None
    cloud_cost: Decimal | None
    labour_cost: Decimal | None
    other_direct_cost: Decimal | None
    sources: tuple[str, ...] = ()


@dataclass(frozen=True)
class MarginResult:
    tenant_id: str
    customer_id: str
    period: str
    currency: str
    revenue: Decimal | None
    direct_costs: Decimal | None
    gross_profit: Decimal | None
    gross_margin_pct: Decimal | None
    completeness: Completeness
    missing: tuple[str, ...] = field(default_factory=tuple)
    sources: tuple[str, ...] = ()
    calc_version: int = CALC_VERSION


def _q(value: Decimal) -> Decimal:
    return value.quantize(_TWO, rounding=ROUND_HALF_UP)


def compute_labour_cost(entries: list[tuple[Decimal, Decimal]] | None) -> Decimal | None:
    """entries = [(hours, hourly_cost_rate)]. None means no timesheet data (unknown), [] means zero hours."""
    if entries is None:
        return None
    total = Decimal(0)
    for hours, rate in entries:
        if hours < 0 or rate < 0:
            raise ValueError("hours and rate must be non-negative")
        total += hours * rate
    return total


def compute_margin(inp: MarginInput) -> MarginResult:
    components = {
        "revenue": inp.revenue,
        "cloud_cost": inp.cloud_cost,
        "labour_cost": inp.labour_cost,
        "other_direct_cost": inp.other_direct_cost,
    }
    missing = tuple(name for name, v in components.items() if v is None)
    if inp.revenue is not None and inp.revenue < 0:
        raise ValueError("revenue must be non-negative")

    if missing:
        return MarginResult(
            tenant_id=inp.tenant_id, customer_id=inp.customer_id, period=inp.period,
            currency=inp.currency, revenue=inp.revenue, direct_costs=None,
            gross_profit=None, gross_margin_pct=None,
            completeness=Completeness.INCOMPLETE, missing=missing, sources=inp.sources,
        )

    direct = inp.cloud_cost + inp.labour_cost + inp.other_direct_cost  # type: ignore[operator]
    profit = inp.revenue - direct  # type: ignore[operator]
    pct = None if inp.revenue == 0 else (profit / inp.revenue) * Decimal(100)  # type: ignore[operator]
    return MarginResult(
        tenant_id=inp.tenant_id, customer_id=inp.customer_id, period=inp.period,
        currency=inp.currency, revenue=_q(inp.revenue), direct_costs=_q(direct),  # type: ignore[arg-type]
        gross_profit=_q(profit), gross_margin_pct=None if pct is None else _q(pct),
        completeness=Completeness.COMPLETE, missing=(), sources=inp.sources,
    )
