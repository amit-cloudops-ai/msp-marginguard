"""Generate deterministic, schema-validated MSP MarginGuard demo records.

Every emitted record is synthetic. No AWS calls, credentials, or external services.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
from datetime import date
from decimal import Context, Decimal, ROUND_HALF_UP, localcontext
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SCHEMA = ROOT / "schemas" / "canonical-v1.schema.json"
DEFAULT_OUTPUT = ROOT / "data" / "synthetic"
GENERATOR_VERSION = "1.0.0"
TENANT_ID = "demo-tenant-synthetic"
LABEL = "SYNTHETIC"
SYSTEM = "marginguard_synthetic_v1"
PERIODS = ("2026-06", "2026-07", "2026-08", "2026-09", "2026-10", "2026-11")
DEMO_TIME = "2026-12-01T00:00:00Z"
CENT = Decimal("0.01")


def _money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def _decimal(value: Decimal) -> str:
    return format(value, "f")


def _period_timestamp(period: str, day: int = 15) -> str:
    return f"{period}-{day:02d}T10:00:00Z"


def _base(entity: str, record_id: str, period: str, fields: dict[str, Any]) -> dict[str, Any]:
    timestamp = _period_timestamp(period)
    return {
        "schema_version": "1.0",
        "tenant_id": TENANT_ID,
        "id": record_id,
        "created_at": timestamp,
        "updated_at": timestamp,
        "source": {
            "system": SYSTEM,
            "record_id": record_id,
            "retrieved_at": timestamp,
        },
        **fields,
    }


def _entity_validator(schema: dict[str, Any], entity: str) -> Draft202012Validator:
    scoped = {
        "$schema": schema["$schema"],
        "$defs": schema["$defs"],
        "$ref": f"#/$defs/{entity}",
    }
    return Draft202012Validator(scoped, format_checker=FormatChecker())


def _scenario_multiplier(scenario_id: str, period_index: int, component: str) -> Decimal:
    target = period_index == 5
    if scenario_id == "S01" and target and component == "cloud":
        return Decimal("1.8")
    if scenario_id == "S02" and target and component == "labour":
        return Decimal("2.2")
    if scenario_id == "S04" and target and component == "labour":
        return Decimal("1.6")
    if scenario_id == "S07" and period_index in {4, 5} and component == "cloud":
        return Decimal("1.7")
    if scenario_id == "S07" and period_index in {4, 5} and component == "labour":
        return Decimal("1.4")
    if scenario_id == "S08" and period_index in {4, 5} and component == "cloud":
        return Decimal("3.5")
    if scenario_id == "S08" and period_index in {4, 5} and component == "labour":
        return Decimal("3.0")
    return Decimal("1")


def _expected_rules() -> dict[str, list[str]]:
    return {
        "S01": ["AWS_COST_SPIKE", "UNALLOCATED_SHARED_COST"],
        "S02": ["CONTRACT_WORKLOAD_MISMATCH", "LABOUR_HOURS_SPIKE", "UNALLOCATED_SHARED_COST"],
        "S03": ["CONTRACT_WORKLOAD_MISMATCH", "TICKET_VOLUME_GROWTH", "UNALLOCATED_SHARED_COST"],
        "S04": ["CONTRACT_WORKLOAD_MISMATCH", "LABOUR_HOURS_SPIKE", "REPEATED_MAJOR_INCIDENTS",
                "SLA_BREACH_CLUSTER", "SLA_WORKLOAD_GROWTH", "TICKET_VOLUME_GROWTH",
                "UNALLOCATED_SHARED_COST"],
        "S05": ["AWS_COST_SPIKE", "CONTRACT_WORKLOAD_MISMATCH", "UNALLOCATED_SHARED_COST"],
        "S06": ["CONTRACT_WORKLOAD_MISMATCH", "UNALLOCATED_SHARED_COST"],
        "S07": ["AWS_COST_SPIKE", "CONTRACT_WORKLOAD_MISMATCH", "LABOUR_HOURS_SPIKE"],
        "S08": ["AWS_COST_SPIKE", "CONTRACT_WORKLOAD_MISMATCH", "LABOUR_HOURS_SPIKE"],
    }


def generate_dataset(seed: int = 20261202, schema_path: Path = DEFAULT_SCHEMA) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Return canonical record envelopes and independently computed ground truth."""
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise TypeError("seed must be an integer")
    for period in PERIODS:
        date.fromisoformat(f"{period}-01")
    schema = json.loads(Path(schema_path).read_text(encoding="utf-8"))
    validators = {name: _entity_validator(schema, name) for name in schema["$defs"]
                  if name in {"customer", "contract", "revenue", "cost", "labour", "ticket",
                              "sla_policy", "sla_measurement", "evidence"}}
    rng = random.Random(seed)
    records: list[dict[str, Any]] = []
    expected_financials: list[dict[str, Any]] = []
    scenario_rules = _expected_rules()
    scenarios = [
        ("S01", "cust-01", "AWS spend rises while recurring revenue stays flat", 5),
        ("S02", "cust-02", "Fixed-price account burns excess engineering hours", 5),
        ("S03", "cust-03", "Ticket volume spikes", 5),
        ("S04", "cust-04", "Repeated incidents increase delivery effort and breach SLAs", 5),
        ("S05", "cust-05", "AI inference workload raises cloud cost to serve", 5),
        ("S06", "cust-06", "Shared infrastructure remains unallocated", 5),
        ("S07", "cust-07", "Healthy revenue with shrinking gross margin", 4),
        ("S08", "cust-08", "Cloud and labour costs push the account below zero margin", 4),
    ]
    scenario_by_customer = {customer_id: scenario_id for scenario_id, customer_id, _, _ in scenarios}

    customers: dict[str, dict[str, Any]] = {}
    contracts: dict[str, dict[str, Any]] = {}
    policies: dict[str, dict[str, Any]] = {}
    base_cloud: dict[str, Decimal] = {}
    base_hours: dict[str, Decimal] = {}
    rates: dict[str, Decimal] = {}
    recurring: dict[str, Decimal] = {}

    def add(entity: str, record: dict[str, Any]) -> None:
        errors = sorted(validators[entity].iter_errors(record), key=lambda error: list(error.path))
        if errors:
            detail = "; ".join(f"{list(error.path)}: {error.message}" for error in errors[:5])
            raise ValueError(f"generated {entity} record {record.get('id')} failed canonical schema: {detail}")
        records.append({"label": LABEL, "entity_type": entity, "record": record})

    for index in range(1, 11):
        customer_id = f"cust-{index:02d}"
        contract_id = f"contract-{index:02d}"
        policy_id = f"sla-policy-{index:02d}"
        period = PERIODS[0]
        customer = _base("customer", customer_id, period, {
            "customer_code": f"SYN-CUST-{index:02d}",
            "legal_name": f"Example Synthetic Customer {index:02d} Private Limited",
            "display_name": f"Synthetic Customer {index:02d}",
            "status": "active",
            "billing_currency": "INR",
            "timezone": "Asia/Kolkata",
            "industry": ("healthcare", "education", "retail", "technology", "manufacturing")[((index - 1) % 5)],
            "country_code": "IN",
            "tags": [LABEL.lower(), "phase-d"],
            "notes": f"{LABEL}: fictional customer; not a real organisation.",
        })
        contract_revenue = Decimal(45000 + index * 2500)
        contract = _base("contract", contract_id, period, {
            "customer_id": customer_id,
            "contract_number": f"SYN-CON-{index:02d}",
            "status": "active",
            "service_start": "2026-01-01",
            "service_end": None,
            "billing_model": "fixed",
            "currency": "INR",
            "recurring_revenue": _decimal(contract_revenue),
            "revenue_period": "monthly",
            "services": [{"service_code": "MANAGED-CLOUD", "name": "Managed cloud operations"}],
            "cost_allocation_policy": "direct_only",
            "included_hours_per_period": "12",
            "included_hours_period": "monthly",
            "overage_rate": "1500",
            "sla_policy_ids": [policy_id],
            "renewal_notice_days": 30,
        })
        policy = _base("sla_policy", policy_id, period, {
            "customer_id": customer_id,
            "contract_id": contract_id,
            "policy_name": f"Synthetic resolution SLA {index:02d}",
            "metric": "resolution_time",
            "target_value": "240",
            "unit": "minutes",
            "measurement_window": "per_ticket",
            "business_calendar": "India business days",
            "timezone": "Asia/Kolkata",
            "effective_from": "2026-01-01",
            "effective_to": None,
            "comparison": "lte",
        })
        customers[customer_id] = customer
        contracts[customer_id] = contract
        policies[customer_id] = policy
        recurring[customer_id] = contract_revenue
        base_cloud[customer_id] = Decimal(5000 + index * 350 + rng.randint(0, 700))
        base_hours[customer_id] = Decimal(8 + index + rng.randint(0, 2))
        rates[customer_id] = Decimal(900 + index * 20)
        add("customer", customer)
        add("contract", contract)
        add("sla_policy", policy)

    for index in range(1, 11):
        customer_id = f"cust-{index:02d}"
        scenario_id = scenario_by_customer.get(customer_id, "")
        contract_id = contracts[customer_id]["id"]
        policy_id = policies[customer_id]["id"]
        for period_index, period in enumerate(PERIODS):
            revenue_id = f"revenue-{index:02d}-{period_index + 1:02d}"
            add("revenue", _base("revenue", revenue_id, period, {
                "customer_id": customer_id,
                "contract_id": contract_id,
                "period": period,
                "occurred_at": _period_timestamp(period, 20),
                "revenue_type": "usage",
                "amount": "1000.00",
                "currency": "INR",
                "description": f"{LABEL}: fixed synthetic usage revenue.",
                "invoice_reference": f"SYN-INV-{index:02d}-{period_index + 1:02d}",
            }))

            cloud_multiplier = _scenario_multiplier(scenario_id, period_index, "cloud")
            cloud_total = _money(base_cloud[customer_id] * cloud_multiplier)
            components = {
                "aws_compute": _money(cloud_total * Decimal("0.55")),
                "aws_storage": _money(cloud_total * Decimal("0.20")),
                "aws_database": _money(cloud_total * Decimal("0.15")),
            }
            components["aws_network"] = cloud_total - sum(components.values(), Decimal(0))
            for category, amount in components.items():
                cost_id = f"cost-{index:02d}-{period_index + 1:02d}-{category}"
                add("cost", _base("cost", cost_id, period, {
                    "customer_id": customer_id,
                    "period": period,
                    "occurred_at": _period_timestamp(period, 18),
                    "cost_category": category,
                    "amount": _decimal(amount),
                    "currency": "INR",
                    "allocation_scope": "customer",
                    "allocation_method": "direct",
                    "allocation_policy": "direct",
                    "cost_basis": "UnblendedCost",
                    "source_estimated": True,
                    "aws_account_id": "000000000001",
                    "aws_service": {
                        "aws_compute": "Amazon EC2",
                        "aws_storage": "Amazon S3",
                        "aws_database": "Amazon RDS",
                        "aws_network": "AWS Data Transfer",
                    }[category],
                    "aws_region": "ap-south-1",
                    "usage_type": f"SYNTHETIC-{category.upper()}",
                    "description": f"{LABEL}: generated {category} cost; not an AWS bill.",
                }))

            if scenario_id == "S05" and period_index in {4, 5}:
                ai_cost = Decimal("8500.00")
                add("cost", _base("cost", f"cost-{index:02d}-{period_index + 1:02d}-ai", period, {
                    "customer_id": customer_id, "period": period, "occurred_at": _period_timestamp(period, 18),
                    "cost_category": "aws_ai_inference", "amount": _decimal(ai_cost), "currency": "INR",
                    "allocation_scope": "customer", "allocation_method": "direct", "allocation_policy": "direct",
                    "cost_basis": "UnblendedCost", "source_estimated": True, "aws_account_id": "000000000001",
                    "aws_service": "Amazon Bedrock", "aws_region": "ap-south-1",
                    "usage_type": "SYNTHETIC-AI-INFERENCE",
                    "description": f"{LABEL}: synthetic AI inference workload cost.",
                }))
                cloud_total += ai_cost

            add("cost", _base("cost", f"cost-{index:02d}-{period_index + 1:02d}-software", period, {
                "customer_id": customer_id, "period": period, "occurred_at": _period_timestamp(period, 19),
                "cost_category": "software", "amount": "750.00", "currency": "INR",
                "allocation_scope": "customer", "allocation_method": "direct", "allocation_policy": "direct",
                "description": f"{LABEL}: synthetic monitoring software allocation.",
            }))

            labour_multiplier = _scenario_multiplier(scenario_id, period_index, "labour")
            total_hours = _money(base_hours[customer_id] * labour_multiplier)
            first_hours = _money(total_hours * Decimal("0.70"))
            hour_parts = (first_hours, total_hours - first_hours)
            labour_cost = Decimal(0)
            for part_index, hours in enumerate(hour_parts, start=1):
                labour_id = f"labour-{index:02d}-{period_index + 1:02d}-{part_index}"
                rate = rates[customer_id]
                labour_cost += hours * rate
                add("labour", _base("labour", labour_id, period, {
                    "customer_id": customer_id,
                    "worker_ref": f"synthetic-worker-{part_index}",
                    "work_date": f"{period}-15",
                    "period": period,
                    "work_type": "incident" if scenario_id == "S04" and period_index == 5 else "engineering",
                    "hours": _decimal(hours),
                    "hourly_rate": _decimal(rate),
                    "currency": "INR",
                    "billable": False,
                    "approval_status": "approved",
                    "contract_id": contract_id,
                    "notes": f"{LABEL}: pseudonymous synthetic labour record.",
                }))

            if customer_id == "cust-10" and period_index == 5:
                add("labour", _base("labour", "labour-10-06-pending", period, {
                    "customer_id": customer_id, "worker_ref": "synthetic-worker-pending",
                    "work_date": f"{period}-22", "period": period, "work_type": "support",
                    "hours": "1.50", "hourly_rate": _decimal(rates[customer_id]), "currency": "INR",
                    "billable": False, "approval_status": "submitted", "contract_id": contract_id,
                    "notes": f"{LABEL}: intentionally pending timesheet; excluded from approved labour.",
                }))

            ticket_count = 3
            if scenario_id == "S03" and period_index == 5:
                ticket_count = 12
            if scenario_id == "S04" and period_index == 5:
                ticket_count = 6
            ticket_ids: list[str] = []
            for ticket_index in range(1, ticket_count + 1):
                ticket_id = f"ticket-{index:02d}-{period_index + 1:02d}-{ticket_index:02d}"
                ticket_ids.append(ticket_id)
                major = scenario_id == "S04" and period_index == 5 and ticket_index <= 4
                add("ticket", _base("ticket", ticket_id, period, {
                    "customer_id": customer_id,
                    "contract_id": contract_id,
                    "ticket_number": f"SYN-{index:02d}-{period_index + 1:02d}-{ticket_index:02d}",
                    "status": "resolved",
                    "priority": "P1" if major and ticket_index <= 3 else "P2" if major else "P3",
                    "category": "incident" if major else "service_request",
                    "created_at_source": _period_timestamp(period, 8 + ticket_index),
                    "updated_at_source": _period_timestamp(period, 12 + ticket_index),
                    "first_response_at": _period_timestamp(period, 8 + ticket_index) ,
                    "resolved_at": _period_timestamp(period, 12 + ticket_index),
                    "is_billable": False,
                    "estimated_effort_hours": "1.00",
                    "actual_effort_hours": "1.50" if major else "0.50",
                    "summary": f"{LABEL}: synthetic {'major incident' if major else 'service request'}.",
                }))

            measurement_count = 2
            if scenario_id == "S04" and period_index == 5:
                measurement_count = 6
            for measurement_index in range(1, measurement_count + 1):
                breached = scenario_id == "S04" and period_index == 5 and measurement_index <= 4
                ticket_id = ticket_ids[(measurement_index - 1) % len(ticket_ids)]
                measurement_id = f"sla-measurement-{index:02d}-{period_index + 1:02d}-{measurement_index:02d}"
                add("sla_measurement", _base("sla_measurement", measurement_id, period, {
                    "customer_id": customer_id,
                    "policy_id": policy_id,
                    "ticket_id": ticket_id,
                    "metric": "resolution_time",
                    "period": period,
                    "measured_value": "360" if breached else "180",
                    "unit": "minutes",
                    "result": "breached" if breached else "met",
                    "measured_at": _period_timestamp(period, 25),
                    "breach_duration": "120" if breached else "0",
                }))

            evidence_id = f"evidence-import-{index:02d}-{period_index + 1:02d}"
            add("evidence", _base("evidence", evidence_id, period, {
                "evidence_type": "import_file",
                "subject_type": "customer",
                "subject_id": customer_id,
                "observed_at": _period_timestamp(period, 28),
                "captured_at": _period_timestamp(period, 28),
                "source_system": SYSTEM,
                "source_record_id": f"batch-{customer_id}-{period}",
                "integrity_status": "transformed",
                "visibility": "tenant",
                "summary": f"{LABEL}: deterministic synthetic import batch for {customer_id} / {period}.",
                "extracted_fields": {"period": period, "label": LABEL, "seed": str(seed)},
                "retention_class": "financial",
            }))

            revenue = recurring[customer_id] + Decimal("1000.00")
            expected_missing: list[str] = []
            if period_index == 5:
                expected_missing.extend(["cloud_cost", "other_direct_cost"])
            if customer_id == "cust-10" and period_index == 5:
                expected_missing.append("labour_cost")
            complete = not expected_missing
            gross_profit = revenue - cloud_total - labour_cost - Decimal("750.00") if complete else None
            with localcontext(Context(prec=34)):
                margin_pct = (gross_profit / revenue * Decimal(100)) if gross_profit is not None else None
            expected_financials.append({
                "customer_id": customer_id,
                "period": period,
                "currency": "INR",
                "revenue": _decimal(revenue),
                "aws_direct_cost": _decimal(cloud_total),
                "labour_cost": _decimal(labour_cost) if "labour_cost" not in expected_missing else None,
                "other_direct_cost": "750.00" if "other_direct_cost" not in expected_missing else None,
                "gross_profit": _decimal(gross_profit) if gross_profit is not None else None,
                "gross_margin_pct": _decimal(margin_pct) if margin_pct is not None else None,
                "completeness": "COMPLETE" if complete else "INCOMPLETE",
                "missing_components": sorted(expected_missing),
            })

    # A tenant-level shared charge is deliberately left unresolved in the final month.
    shared_period = PERIODS[5]
    add("cost", _base("cost", "cost-shared-unallocated-2026-11", shared_period, {
        "customer_id": None, "period": shared_period, "occurred_at": _period_timestamp(shared_period, 18),
        "cost_category": "aws_storage", "amount": "12000.00", "currency": "INR",
        "allocation_scope": "unallocated", "allocation_method": "unallocated",
        "allocation_policy": "unallocated", "cost_basis": "UnblendedCost",
        "source_estimated": True, "aws_account_id": "000000000001", "aws_service": "Amazon S3",
        "aws_region": "ap-south-1", "usage_type": "SYNTHETIC-SHARED-STORAGE",
        "description": f"{LABEL}: intentionally unresolved tenant-level shared infrastructure cost.",
    }))

    scenario_truth = []
    for scenario_id, customer_id, title, target_index in scenarios:
        target_period = PERIODS[target_index]
        financial = next(row for row in expected_financials
                         if row["customer_id"] == customer_id and row["period"] == target_period)
        scenario_truth.append({
            "scenario_id": scenario_id,
            "customer_id": customer_id,
            "title": title,
            "target_period": target_period,
            "expected_rule_ids": scenario_rules[scenario_id],
            "expected_financials": financial,
            "notes": (
                "Shared cost is intentionally unallocated; customer-level margin must remain incomplete."
                if scenario_id == "S06" else
                "The target period is complete and has independently computed expected financial values."
                if financial["completeness"] == "COMPLETE" else
                "The target period is intentionally incomplete; do not infer missing components as zero."
            ),
        })

    ground_truth = {
        "label": LABEL,
        "schema_version": "1.0",
        "generator_version": GENERATOR_VERSION,
        "seed": seed,
        "tenant_id": TENANT_ID,
        "periods": list(PERIODS),
        "customer_count": 10,
        "month_count": 6,
        "scenario_count": len(scenario_truth),
        "scenarios": scenario_truth,
        "expected_financials": expected_financials,
        "independent_calculation": "contract monthly recurring revenue + revenue ledger; AWS direct cost + approved hours × rate + other direct cost; Decimal only",
        "limitations": [
            "All customer, contract, AWS, labour, ticket and SLA records are fictional.",
            "The AWS account ID and service/region values are synthetic labels, not a real account or Cost Explorer response.",
            "The final-month shared cost is intentionally unallocated and must not be attributed to customers.",
            "Customer 10 has a submitted, unapproved timesheet in the final month; approved labour completeness is therefore unknown.",
        ],
    }
    return records, ground_truth


def write_dataset(output_dir: Path, records: list[dict[str, Any]], ground_truth: dict[str, Any]) -> dict[str, Any]:
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    records_bytes = "".join(
        json.dumps(row, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n"
        for row in records
    ).encode("utf-8")
    truth_bytes = (json.dumps(ground_truth, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    (output_dir / "records.jsonl").write_bytes(records_bytes)
    (output_dir / "ground_truth.json").write_bytes(truth_bytes)
    manifest = {
        "label": LABEL,
        "generator_version": GENERATOR_VERSION,
        "seed": ground_truth["seed"],
        "tenant_id": TENANT_ID,
        "record_count": len(records),
        "entity_counts": {
            entity: sum(1 for row in records if row["entity_type"] == entity)
            for entity in sorted({row["entity_type"] for row in records})
        },
        "records_sha256": hashlib.sha256(records_bytes).hexdigest(),
        "ground_truth_sha256": hashlib.sha256(truth_bytes).hexdigest(),
    }
    (output_dir / "manifest.json").write_text(
        json.dumps(manifest, sort_keys=True, indent=2) + "\n", encoding="utf-8"
    )
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate deterministic SYNTHETIC MarginGuard demo data.")
    parser.add_argument("--seed", type=int, default=20261202)
    parser.add_argument("--schema", type=Path, default=DEFAULT_SCHEMA)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    records, ground_truth = generate_dataset(args.seed, args.schema)
    manifest = write_dataset(args.output_dir, records, ground_truth)
    print(json.dumps({"label": LABEL, "output_dir": str(args.output_dir), **manifest}, indent=2))


if __name__ == "__main__":
    main()
