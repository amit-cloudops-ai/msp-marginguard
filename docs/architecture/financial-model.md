# Financial model (calc_version = 1)

Definitions (v1 reports GROSS margin only; never call it net profit or EBITDA):
- Direct costs = cloud cost + labour cost + other direct delivery cost
- Labour cost = sum(hours x hourly cost rate)
- Gross profit = revenue - direct costs
- Gross margin % = gross profit / revenue x 100 (undefined if revenue <= 0)
- Contribution margin, net profit, EBITDA: out of scope, never mixed with gross margin.

Rules:
1. Use `Decimal`; round only at presentation (2 dp, ROUND_HALF_UP).
2. A missing component is `None`, never 0. Result carries `completeness` = COMPLETE | INCOMPLETE and a `missing` list. Margin on incomplete data is `None` unless the caller asks for a partial figure, which is labelled partial.
3. Every result carries provenance: tenant_id, customer_id, period (YYYY-MM), currency, sources, calc_version.
4. Single currency per customer-period in v1; mixed currency raises an error (no silent conversion).
5. Duplicate records (same natural key) are rejected at import, not summed.
6. Shared infrastructure cost is allocated by a stated method (even, by_usage, by_revenue); the method is recorded. Unallocated shared cost stays visible.
7. Credits/refunds are negative cost lines with a reason; never netted silently.

Implementation: `backend/marginguard/financial/engine.py`. Tests: `backend/tests/financial/`.
