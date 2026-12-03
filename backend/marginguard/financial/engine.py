"""Deterministic financial engine (calc_version 2). No I/O. No LLM.

All calculation outputs retain Decimal precision. Rounding belongs to the
presentation boundary and is performed explicitly with round_for_presentation.
Missing components remain unknown (None), never silently zero.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from decimal import ROUND_HALF_UP, Context, Decimal, localcontext
from enum import Enum
from typing import Final

CALC_VERSION: Final = 2
CALC_PRECISION: Final = 34
SUPPORTED_CURRENCIES: Final = frozenset({"INR", "USD", "EUR", "GBP"})
_CURRENCY_RE: Final = re.compile(r"^[A-Z]{3}$")
_PERIOD_RE: Final = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


class Completeness(str, Enum):
    COMPLETE = "COMPLETE"
    INCOMPLETE = "INCOMPLETE"


@dataclass(frozen=True)
class MarginInput:
    tenant_id: str
    customer_id: str
    period: str  # YYYY-MM
    currency: str  # uppercase ISO-4217-shaped code; authoritative code-list validation at ingestion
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
    input_fingerprint: str = ""


def round_for_presentation(value: Decimal, places: int = 2) -> Decimal:
    """Round a finite Decimal for display only; never feed this value back into calculations."""
    _require_decimal(value, "value")
    if isinstance(places, bool) or not isinstance(places, int) or places < 0 or places > 8:
        raise ValueError("places must be an integer between 0 and 8")
    quantum = Decimal(1).scaleb(-places)
    return value.quantize(quantum, rounding=ROUND_HALF_UP)


def _require_decimal(value: object, name: str) -> None:
    if not isinstance(value, Decimal):
        raise TypeError(f"{name} must be Decimal (int/float inputs are not accepted)")
    if not value.is_finite():
        raise ValueError(f"{name} must be finite")


def _validate_input(inp: MarginInput) -> None:
    for name in ("tenant_id", "customer_id"):
        value = getattr(inp, name)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{name} must be a non-empty string")
        if value != value.strip():
            raise ValueError(f"{name} must not contain leading or trailing whitespace")

    if not isinstance(inp.period, str) or not _PERIOD_RE.fullmatch(inp.period):
        raise ValueError("period must be a valid YYYY-MM month")
    # The regex validates month bounds; strptime also rejects malformed year values.
    try:
        datetime.strptime(inp.period, "%Y-%m")
    except ValueError as exc:
        raise ValueError("period must be a valid YYYY-MM month") from exc

    if not isinstance(inp.currency, str) or not _CURRENCY_RE.fullmatch(inp.currency):
        raise ValueError("currency must be a three-letter uppercase currency code")
    if inp.currency not in SUPPORTED_CURRENCIES:
        raise ValueError(f"currency {inp.currency!r} is not enabled for v1 reporting")

    for name in ("revenue", "cloud_cost", "labour_cost", "other_direct_cost"):
        value = getattr(inp, name)
        if value is not None:
            _require_decimal(value, name)

    if inp.revenue is not None and inp.revenue < 0:
        raise ValueError("revenue must be non-negative; credits/refunds belong in cost components")

    if not isinstance(inp.sources, tuple):
        raise TypeError("sources must be a tuple of non-empty strings")
    for source in inp.sources:
        if not isinstance(source, str) or not source.strip() or source != source.strip():
            raise ValueError("each source must be a non-empty string without surrounding whitespace")


def compute_labour_cost(entries: list[tuple[Decimal, Decimal]] | None) -> Decimal | None:
    """Sum hours × rate. None = unknown timesheets; [] = verified zero hours.

    Hours and rates are non-negative. Credits/refunds are represented by negative
    cost lines in other cost components, not by negative hours or wage rates.
    """
    if entries is None:
        return None
    if not isinstance(entries, list):
        raise TypeError("entries must be a list of (hours, rate) Decimal pairs or None")

    with localcontext(Context(prec=CALC_PRECISION)):
        total = Decimal(0)
        for index, entry in enumerate(entries):
            if not isinstance(entry, tuple) or len(entry) != 2:
                raise TypeError(f"entry {index} must be a two-item tuple (hours, rate)")
            hours, rate = entry
            _require_decimal(hours, f"entries[{index}].hours")
            _require_decimal(rate, f"entries[{index}].rate")
            if hours < 0 or rate < 0:
                raise ValueError("hours and rate must be non-negative")
            total += hours * rate
        return total


def compute_margin(inp: MarginInput) -> MarginResult:
    """Calculate gross margin without rounding any returned financial value.

    A complete zero-revenue period has undefined gross-margin percentage.
    Negative cost components are allowed for explicit credits/refunds.
    """
    if not isinstance(inp, MarginInput):
        raise TypeError("inp must be a MarginInput")
    _validate_input(inp)

    components = {
        "revenue": inp.revenue,
        "cloud_cost": inp.cloud_cost,
        "labour_cost": inp.labour_cost,
        "other_direct_cost": inp.other_direct_cost,
    }
    missing = tuple(name for name, value in components.items() if value is None)
    fingerprint_payload = {
        "tenant_id": inp.tenant_id, "customer_id": inp.customer_id,
        "period": inp.period, "currency": inp.currency,
        "components": {key: (str(value) if value is not None else None) for key, value in components.items()},
        "sources": sorted(inp.sources), "calc_version": CALC_VERSION,
    }
    input_fingerprint = hashlib.sha256(
        json.dumps(fingerprint_payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()

    if missing:
        return MarginResult(
            tenant_id=inp.tenant_id,
            customer_id=inp.customer_id,
            period=inp.period,
            currency=inp.currency,
            revenue=inp.revenue,
            direct_costs=None,
            gross_profit=None,
            gross_margin_pct=None,
            completeness=Completeness.INCOMPLETE,
            missing=missing,
            sources=inp.sources,
            input_fingerprint=input_fingerprint,
        )

    # Narrowing after the missing-data guard; values are all finite Decimals here.
    revenue = inp.revenue
    cloud_cost = inp.cloud_cost
    labour_cost = inp.labour_cost
    other_cost = inp.other_direct_cost
    if any(value is None for value in (revenue, cloud_cost, labour_cost, other_cost)):
        raise ValueError("complete financial components are required after completeness validation")

    with localcontext(Context(prec=CALC_PRECISION)):
        direct_costs = cloud_cost + labour_cost + other_cost
        gross_profit = revenue - direct_costs
        gross_margin_pct = None if revenue == 0 else (gross_profit / revenue) * Decimal(100)

    return MarginResult(
        tenant_id=inp.tenant_id,
        customer_id=inp.customer_id,
        period=inp.period,
        currency=inp.currency,
        revenue=revenue,
        direct_costs=direct_costs,
        gross_profit=gross_profit,
        gross_margin_pct=gross_margin_pct,
        completeness=Completeness.COMPLETE,
        missing=(),
        sources=inp.sources,
        input_fingerprint=input_fingerprint,
    )
