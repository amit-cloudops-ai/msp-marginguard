"""Deterministic scenario modelling; no model-generated arithmetic."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from decimal import Context, Decimal, InvalidOperation, localcontext
from typing import Any

D = Decimal


@dataclass(frozen=True)
class RecoveryScenario:
    cloud_cost_reduction_pct: Decimal = field(default_factory=lambda: D(0))
    labour_hours_reduction_pct: Decimal = field(default_factory=lambda: D(0))
    contract_repricing: Decimal = field(default_factory=lambda: D(0))
    service_tier_revenue_delta: Decimal = field(default_factory=lambda: D(0))
    shared_cost_reallocation_delta: Decimal = field(default_factory=lambda: D(0))


@dataclass(frozen=True)
class SimulationResult:
    currency: str
    baseline_revenue: str
    baseline_direct_costs: str
    baseline_gross_profit: str
    baseline_gross_margin_pct: str | None
    scenario_revenue: str
    scenario_direct_costs: str
    scenario_gross_profit: str
    scenario_gross_margin_pct: str | None
    gross_profit_delta: str
    gross_margin_delta_pp: str | None
    assumptions: dict[str, str]
    input_fingerprint: str
    calculation_version: int = 1


def _d(v: Any, name: str) -> Decimal:
    if isinstance(v, bool) or not isinstance(v, (str, int, Decimal)):
        raise TypeError(f"{name} must be a decimal string")
    try:
        n = D(str(v))
    except InvalidOperation as exc:
        raise ValueError(f"{name} must be numeric") from exc
    if not n.is_finite():
        raise ValueError(f"{name} must be finite")
    return n


class MarginRecoverySimulator:
    """Simulate only complete deterministic baseline financials."""

    def simulate(self, *, currency: str, revenue: Any, cloud_cost: Any, labour_cost: Any,
                 other_direct_cost: Any, scenario: RecoveryScenario) -> SimulationResult:
        if currency not in {"INR", "USD", "EUR", "GBP"}:
            raise ValueError("unsupported reporting currency")
        if not isinstance(scenario, RecoveryScenario):
            raise TypeError("scenario must be a RecoveryScenario")
        rev, cloud, labour, other = (_d(v, n) for v, n in [
            (revenue, "revenue"), (cloud_cost, "cloud_cost"), (labour_cost, "labour_cost"),
            (other_direct_cost, "other_direct_cost")])
        for name in ("cloud_cost_reduction_pct", "labour_hours_reduction_pct"):
            pct = _d(getattr(scenario, name), name)
            if pct < 0 or pct > 100:
                raise ValueError(f"{name} must be between 0 and 100")
        cloud_pct = _d(scenario.cloud_cost_reduction_pct, "cloud_cost_reduction_pct")
        labour_pct = _d(scenario.labour_hours_reduction_pct, "labour_hours_reduction_pct")
        repricing = _d(scenario.contract_repricing, "contract_repricing")
        tier_delta = _d(scenario.service_tier_revenue_delta, "service_tier_revenue_delta")
        allocation_delta = _d(scenario.shared_cost_reallocation_delta, "shared_cost_reallocation_delta")
        if labour < 0:
            raise ValueError("baseline labour cost cannot be negative")
        if cloud < 0 and _d(scenario.cloud_cost_reduction_pct, "cloud_cost_reduction_pct") != 0:
            raise ValueError("cloud savings percentage requires a non-negative net cloud-cost baseline; separate credits first")
        if rev < 0:
            raise ValueError("baseline revenue cannot be negative")
        with localcontext(Context(prec=34)):
            base_cost = cloud + labour + other
            base_gp = rev - base_cost
            scenario_rev = rev + repricing + tier_delta
            scenario_cloud = cloud * (D(1) - cloud_pct / D(100))
            scenario_labour = labour * (D(1) - labour_pct / D(100))
            scenario_cost = scenario_cloud + scenario_labour + other + allocation_delta
            if scenario_rev < 0:
                raise ValueError("scenario cannot produce negative revenue; signed cost credits remain valid")
            gp = scenario_rev - scenario_cost
            base_margin = None if rev == 0 else base_gp / rev * D(100)
            margin = None if scenario_rev == 0 else gp / scenario_rev * D(100)
            delta_pp = None if base_margin is None or margin is None else margin - base_margin
            assumptions = {
                "cloud_cost_reduction_pct": str(cloud_pct),
                "labour_hours_reduction_pct": str(labour_pct),
                "contract_repricing": str(repricing),
                "service_tier_revenue_delta": str(tier_delta),
                "shared_cost_reallocation_delta": str(allocation_delta),
            }
            payload = {"currency":currency,"baseline":[str(rev),str(cloud),str(labour),str(other)],"scenario":assumptions}
            fingerprint = hashlib.sha256(json.dumps(payload,sort_keys=True,separators=(",",":")).encode()).hexdigest()
            return SimulationResult(currency,str(rev),str(base_cost),str(base_gp),str(base_margin) if base_margin is not None else None,
                str(scenario_rev),str(scenario_cost),str(gp),str(margin) if margin is not None else None,
                str(gp-base_gp),str(delta_pp) if delta_pp is not None else None,assumptions,fingerprint)
