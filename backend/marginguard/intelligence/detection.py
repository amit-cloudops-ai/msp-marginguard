"""Deterministic, source-backed MSP margin deterioration rules.

The detector never invents zeroes: it requires enough prior observations for a
baseline and emits explicit data-gap findings when a comparison is not possible.
"""
from __future__ import annotations

import hashlib
import json
from calendar import monthrange
from dataclasses import asdict, dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from statistics import median
from typing import Any

from marginguard.financial.profitability import CLOUD_CATEGORIES

D = Decimal


@dataclass(frozen=True)
class DetectionPolicy:
    aws_spike_ratio: Decimal = field(default_factory=lambda: D("0.30"))
    labour_hours_spike_ratio: Decimal = field(default_factory=lambda: D("0.30"))
    ticket_growth_ratio: Decimal = field(default_factory=lambda: D("0.30"))
    min_absolute_change: Decimal = field(default_factory=lambda: D("1"))
    min_baseline_periods: int = 2
    critical_sla_breaches: int = 3
    repeated_incident_count: int = 3


@dataclass(frozen=True)
class Finding:
    finding_id: str
    tenant_id: str
    customer_id: str
    period: str
    rule_id: str
    severity: str
    title: str
    summary: str
    metric: str
    current_value: str | None
    baseline_value: str | None
    delta_value: str | None
    delta_ratio: str | None
    calculation: dict[str, str]
    source_record_ids: tuple[str, ...]
    data_gaps: tuple[str, ...]

    def to_record(self, *, created_at: str) -> dict[str, Any]:
        value = asdict(self)
        value.update({
            "schema_version": "1.0", "id": self.finding_id,
            "created_at": created_at, "updated_at": created_at,
            "source": {"system": "margin_guard_detection", "record_id": self.finding_id},
            "status": "open",
        })
        value["source_record_ids"] = list(self.source_record_ids)
        value["data_gaps"] = list(self.data_gaps)
        return value


class DetectionError(ValueError):
    pass


def _decimal(value: Any) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (str, int, Decimal)):
        raise DetectionError("financial and workload values must be decimal strings or integers")
    try:
        result = D(str(value))
    except InvalidOperation as exc:
        raise DetectionError("invalid decimal value in source record") from exc
    if not result.is_finite():
        raise DetectionError("non-finite source value")
    return result


def _month(period: str, offset: int) -> str:
    year, month = map(int, period.split("-"))
    index = year * 12 + month - 1 + offset
    return f"{index // 12:04d}-{index % 12 + 1:02d}"


def _id(rule: str, tenant: str, customer: str, period: str, sources: list[str],
        metric: str, signature: dict[str, Any]) -> str:
    raw = json.dumps([rule, tenant, customer, period, sorted(sources), metric, signature],
        sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()[:32]


def _finding(*, tenant: str, customer: str, period: str, rule: str, severity: str,
             title: str, summary: str, metric: str, current: Decimal | None,
             baseline: Decimal | None, sources: set[str], gaps: list[str],
             calculation: dict[str, str], ratio: Decimal | None = None) -> Finding:
    delta = current - baseline if current is not None and baseline is not None else None
    return Finding(
        finding_id=_id(rule, tenant, customer, period, list(sources), metric, {
            "severity":severity,"current":str(current) if current is not None else None,
            "baseline":str(baseline) if baseline is not None else None,
            "ratio":str(ratio) if ratio is not None else None,"calculation":calculation,
        }),
        tenant_id=tenant, customer_id=customer, period=period, rule_id=rule,
        severity=severity, title=title, summary=summary, metric=metric,
        current_value=str(current) if current is not None else None,
        baseline_value=str(baseline) if baseline is not None else None,
        delta_value=str(delta) if delta is not None else None,
        delta_ratio=str(ratio) if ratio is not None else None,
        calculation=calculation, source_record_ids=tuple(sorted(sources)), data_gaps=tuple(sorted(set(gaps))),
    )


class MarginDeteriorationDetector:
    """Evaluate customer workload/cost signals against prior closed calendar months."""

    def __init__(self, repository: Any, policy: DetectionPolicy | None = None) -> None:
        self.repository = repository
        self.policy = policy or DetectionPolicy()

    def detect(self, *, tenant_id: str, customer_id: str, period: str) -> list[Finding]:
        if not tenant_id or not customer_id or len(period) != 7:
            raise DetectionError("tenant, customer and YYYY-MM period are required")
        try:
            date.fromisoformat(period + "-01")
        except ValueError as exc:
            raise DetectionError("period must be a valid YYYY-MM month") from exc
        if self.repository.get(tenant_id,"customer",customer_id) is None:
            raise DetectionError("customer does not exist in this tenant")
        months = [_month(period, -i) for i in range(1, 7)]
        costs = self.repository.list(tenant_id, "cost")
        labour = self.repository.list(tenant_id, "labour")
        tickets = self.repository.list(tenant_id, "ticket")
        sla = self.repository.list(tenant_id, "sla_measurement")
        contracts = self.repository.list(tenant_id, "contract")
        customer_costs = [r for r in costs if r.get("period") in [period, *months] and
                          ((r.get("allocation_scope") == "customer" and r.get("customer_id") == customer_id) or
                           r.get("allocation_scope") in {"shared", "unallocated"})]
        customer_labour = [r for r in labour if r.get("customer_id") == customer_id and r.get("period") in [period, *months]]
        customer_tickets = [r for r in tickets if r.get("customer_id") == customer_id and
                            str(r.get("created_at_source", ""))[:7] in [period, *months]]
        customer_sla = [r for r in sla if r.get("customer_id") == customer_id and r.get("period") in [period, *months]]
        period_start = date.fromisoformat(period + "-01")
        period_end = date(period_start.year,period_start.month,monthrange(period_start.year,period_start.month)[1])
        customer_contracts = []
        for contract in contracts:
            if contract.get("customer_id") != customer_id or contract.get("status") != "active":
                continue
            service_start = date.fromisoformat(contract["service_start"])
            service_end = date.fromisoformat(contract["service_end"]) if contract.get("service_end") else date.max
            if service_start <= period_end and service_end >= period_start:
                customer_contracts.append(contract)
        findings: list[Finding] = []

        def monthly_sum(rows: list[dict[str, Any]], month: str, field: str, predicate=lambda r: True) -> tuple[Decimal, set[str]]:
            selected = [r for r in rows if r.get("period") == month and predicate(r)]
            return sum((_decimal(r[field]) for r in selected), D(0)), {r["id"] for r in selected}

        # AWS spend spike: direct + already materialized allocated spend only.
        def aws_row(row: dict[str, Any]) -> bool:
            return row.get("allocation_scope") == "customer" and (
                row.get("cost_category") in CLOUD_CATEGORIES or row.get("aws_account_id") or row.get("cost_basis")
            )
        aws_current, aws_sources = monthly_sum(customer_costs, period, "amount", aws_row)
        aws_hist = [monthly_sum(customer_costs, m, "amount", aws_row)[0] for m in months]
        aws_valid = [v for v in aws_hist if v > 0]
        if len(aws_valid) >= self.policy.min_baseline_periods:
            baseline = D(str(median(aws_valid)))
            ratio = (aws_current - baseline) / baseline if baseline else None
            if ratio is not None and aws_current - baseline >= self.policy.min_absolute_change and ratio >= self.policy.aws_spike_ratio:
                source_set = set(aws_sources)
                for m in months:
                    _, ids = monthly_sum(customer_costs, m, "amount", aws_row)
                    source_set.update(ids)
                severity = "critical" if ratio >= D("1") else "high" if ratio >= D("0.5") else "medium"
                findings.append(_finding(tenant=tenant_id, customer=customer_id, period=period,
                    rule="AWS_COST_SPIKE", severity=severity, title="AWS spend increased materially",
                    summary="Customer-attributed AWS cost is above its trailing monthly median.", metric="aws_cost",
                    current=aws_current, baseline=baseline, sources=source_set, gaps=[], ratio=ratio,
                    calculation={"formula":"(current - median(previous_6_months)) / median(previous_6_months)",
                                 "baseline_periods":str(len(aws_valid)), "threshold":str(self.policy.aws_spike_ratio)}))

        # Labour-hour increase, only approved timesheets.
        approved = lambda r: r.get("approval_status") == "approved"
        hours_current, labour_sources = monthly_sum(customer_labour, period, "hours", approved)
        hours_hist = [monthly_sum(customer_labour, m, "hours", approved)[0] for m in months]
        hours_valid = [v for v in hours_hist if v > 0]
        if len(hours_valid) >= self.policy.min_baseline_periods:
            baseline = D(str(median(hours_valid)))
            ratio = (hours_current - baseline) / baseline if baseline else None
            if ratio is not None and hours_current - baseline >= self.policy.min_absolute_change and ratio >= self.policy.labour_hours_spike_ratio:
                source_set = set(labour_sources)
                for m in months:
                    _, ids = monthly_sum(customer_labour, m, "hours", approved)
                    source_set.update(ids)
                findings.append(_finding(tenant=tenant_id, customer=customer_id, period=period,
                    rule="LABOUR_HOURS_SPIKE", severity="high" if ratio >= D("0.75") else "medium",
                    title="Engineering effort increased", summary="Approved engineering/support hours exceed the trailing median.",
                    metric="labour_hours", current=hours_current, baseline=baseline, sources=source_set, gaps=[], ratio=ratio,
                    calculation={"formula":"(current approved hours - trailing median) / trailing median",
                                 "threshold":str(self.policy.labour_hours_spike_ratio)}))

        # Ticket volume and repeated P1/P2 incidents.
        ticket_counts = {m: [r for r in customer_tickets if str(r.get("created_at_source", ""))[:7] == m] for m in [period, *months]}
        current_tickets = ticket_counts[period]
        hist_counts = [D(len(ticket_counts[m])) for m in months]
        hist_nonzero = [v for v in hist_counts if v > 0]
        if len(hist_nonzero) >= self.policy.min_baseline_periods:
            baseline = D(str(median(hist_nonzero)))
            current = D(len(current_tickets))
            ratio = (current - baseline) / baseline if baseline else None
            if ratio is not None and current - baseline >= 2 and ratio >= self.policy.ticket_growth_ratio:
                source_set = {r["id"] for m in [period, *months] for r in ticket_counts[m]}
                findings.append(_finding(tenant=tenant_id, customer=customer_id, period=period,
                    rule="TICKET_VOLUME_GROWTH", severity="high" if ratio >= D("1") else "medium",
                    title="Ticket volume increased", summary="New ticket volume is above its trailing monthly median.",
                    metric="ticket_count", current=current, baseline=baseline, sources=source_set, gaps=[], ratio=ratio,
                    calculation={"formula":"(current ticket count - trailing median) / trailing median",
                                 "threshold":str(self.policy.ticket_growth_ratio)}))
        incidents = [r for r in current_tickets if r.get("priority") in {"P1", "P2"} and r.get("status") not in {"cancelled"}]
        if len(incidents) >= self.policy.repeated_incident_count:
            findings.append(_finding(tenant=tenant_id, customer=customer_id, period=period,
                rule="REPEATED_MAJOR_INCIDENTS", severity="critical" if len(incidents) >= 5 else "high",
                title="Repeated major incidents", summary="Multiple P1/P2 incidents were opened during this period.",
                metric="major_incident_count", current=D(len(incidents)), baseline=None,
                sources={r["id"] for r in incidents}, gaps=[],
                calculation={"formula":"count(P1 or P2 tickets created in period)",
                             "threshold":str(self.policy.repeated_incident_count)}))

        # SLA breaches and measured workload.
        breaches = [r for r in customer_sla if r.get("period") == period and r.get("result") == "breached"]
        if len(breaches) >= self.policy.critical_sla_breaches:
            findings.append(_finding(tenant=tenant_id, customer=customer_id, period=period,
                rule="SLA_BREACH_CLUSTER", severity="critical" if len(breaches) >= 5 else "high",
                title="SLA breaches clustered", summary="Multiple SLA measurements breached during this period.",
                metric="sla_breach_count", current=D(len(breaches)), baseline=None,
                sources={r["id"] for r in breaches} | {r.get("ticket_id") for r in breaches if r.get("ticket_id")}, gaps=[],
                calculation={"formula":"count(SLA measurements with result=breached)",
                             "threshold":str(self.policy.critical_sla_breaches)}))
        sla_counts = {m: D(sum(1 for r in customer_sla if r.get("period") == m)) for m in [period, *months]}
        sla_hist = [sla_counts[m] for m in months if sla_counts[m] > 0]
        if len(sla_hist) >= self.policy.min_baseline_periods:
            baseline = D(str(median(sla_hist)))
            current = sla_counts[period]
            ratio = (current - baseline) / baseline if baseline else None
            if ratio is not None and current > baseline and ratio >= self.policy.ticket_growth_ratio:
                source_set = {r["id"] for r in customer_sla if r.get("period") in [period, *months]}
                findings.append(_finding(tenant=tenant_id, customer=customer_id, period=period,
                    rule="SLA_WORKLOAD_GROWTH", severity="medium", title="SLA measurement workload increased",
                    summary="SLA measurement volume increased against the trailing median.", metric="sla_measurement_count",
                    current=current, baseline=baseline, sources=source_set, gaps=[], ratio=ratio,
                    calculation={"formula":"(current SLA measurement count - trailing median) / trailing median"}))

        # Contract included-hour mismatch: compare approved time with normalized included hours.
        included = D(0)
        for contract in customer_contracts:
            if contract.get("included_hours_per_period") is None:
                continue
            amount = _decimal(contract["included_hours_per_period"])
            period_type = contract.get("included_hours_period", "monthly")
            monthly_allowance = amount / {"monthly": D(1), "quarterly": D(3), "annual": D(12)}[period_type]
            service_start = max(period_start,date.fromisoformat(contract["service_start"]))
            service_end = min(period_end,date.fromisoformat(contract["service_end"]) if contract.get("service_end") else period_end)
            active_days = D((service_end-service_start).days+1)
            included += monthly_allowance * active_days / D((period_end-period_start).days+1)
        if included > 0 and hours_current > included:
            findings.append(_finding(tenant=tenant_id, customer=customer_id, period=period,
                rule="CONTRACT_WORKLOAD_MISMATCH", severity="high" if hours_current >= included * D("1.5") else "medium",
                title="Delivery effort exceeds included contract hours",
                summary="Approved hours exceed the active contracts' normalized monthly included-hours allowance.",
                metric="approved_hours_vs_included", current=hours_current, baseline=included,
                sources=set(labour_sources) | {r["id"] for r in customer_contracts}, gaps=[],
                calculation={"formula":"approved hours - sum(included contract hours normalized to monthly)",
                             "overage_hours":str(hours_current-included)}))

        # Shared/unallocated cloud cost is a data-quality alert, never attributed to a customer.
        unresolved = [r for r in customer_costs if r.get("period") == period and r.get("allocation_scope") in {"shared", "unallocated"}]
        if unresolved:
            findings.append(_finding(tenant=tenant_id, customer=customer_id, period=period,
                rule="UNALLOCATED_SHARED_COST", severity="high",
                title="Shared AWS spend remains unallocated",
                summary="Tenant-level AWS spend has not been allocated to customers; customer margins may be incomplete.",
                metric="unallocated_cost_count", current=D(len(unresolved)), baseline=None,
                sources={r["id"] for r in unresolved}, gaps=["customer-level cloud margin is incomplete"],
                calculation={"formula":"count(shared or unallocated tenant cost records in period)",
                             "amount_total":str(sum((_decimal(r["amount"]) for r in unresolved), D(0)))}))
        return sorted(findings, key=lambda f: ({"critical":0,"high":1,"medium":2,"low":3}[f.severity], f.rule_id))
