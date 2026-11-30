# Financial model (calc_version = 2)

MSP MarginGuard v1 reports **gross margin only**. It does not report contribution margin, net profit, or EBITDA.

## Definitions

- Direct costs = cloud cost + labour cost + other direct delivery cost.
- Labour cost = sum(hours × hourly cost rate).
- Gross profit = revenue − direct costs.
- Gross margin % = gross profit ÷ revenue × 100.
- Gross-margin percentage is undefined when revenue is zero. Revenue is never negative in this model.

## Input contract

- Monetary values must be finite Python `Decimal` instances. Floats and integers are rejected at the engine boundary; parse external strings into `Decimal` in the ingestion layer.
- `tenant_id` and `customer_id` are non-empty strings without surrounding whitespace.
- `period` is a valid calendar month in `YYYY-MM` form.
- `currency` must be one of the v1 reporting allowlist: INR, USD, EUR or GBP. No FX conversion is performed; the customer billing currency is authoritative.
- `sources` is a tuple of non-empty provenance strings.
- Revenue is non-negative. Cloud, labour and other direct cost components may be negative to represent explicit credits/refunds. The import layer must retain the credit/refund reason and source record; credits are not silently netted or discarded.
- Labour entries are finite Decimal `(hours, hourly_rate)` pairs. Hours and rates are non-negative. `None` timesheets means unknown; an empty list means verified zero hours.

## Missing data and completeness

A missing component is `None`, never zero. The result is `INCOMPLETE`, lists missing fields in stable order, and does not publish partial direct costs, gross profit or gross-margin percentage. A complete zero-revenue period has a calculable gross profit but an undefined gross-margin percentage (`None`).

## Precision and rounding contract

1. All calculation inputs and outputs remain Decimal values.
2. The engine does not quantize or round calculation results.
3. Rounding occurs only at the presentation/export boundary by calling `round_for_presentation(value, places=2)`; it uses `ROUND_HALF_UP`.
4. Rounded display values must never be fed back into calculations, aggregation, detection thresholds or the recovery simulator.
5. The default display precision is two decimal places. The helper accepts 0–8 places.

The engine uses an explicit Decimal context precision of 34 significant digits for labour and margin arithmetic. It preserves the resulting Decimal and does not apply a separate currency quantization step. Division is deterministic regardless of a caller's ambient Decimal context.

## Provenance and allocation

Every result carries `tenant_id`, `customer_id`, `period`, `currency`, `sources`, `calc_version` and a SHA-256 `input_fingerprint` over normalized inputs and sorted provenance. ProfitabilityService.calculate_and_record persists the result and its completeness manifest as append-only evidence. V1 supports one currency per customer-period; currency conversion is out of scope. Duplicate source records (same natural key) must be rejected by ingestion, not silently summed. Shared infrastructure cost must carry an explicit allocation method (even, by_usage, by_revenue); unallocated shared cost remains visible and must not be silently assigned.

## Implementation and verification

- Implementation: `backend/marginguard/financial/engine.py`
- Tests: `backend/tests/financial/test_engine.py`
- Financial math is deterministic and contains no I/O or LLM calls.


## Customer-period profitability aggregation

The deterministic profitability service consumes tenant-scoped customer, contract, cost and labour records. Contract recurring revenue is normalized to a monthly amount (quarterly / 3; annual / 12) and prorated by inclusive service dates within the customer's reporting month. Paused and draft contracts are excluded. One-time and variable revenue are not inferred from recurring contract fields; until explicit revenue ledger records exist, the revenue component is incomplete.

Approved labour is calculated as sum(hours × hourly_rate) with the same 34-digit Decimal context. Draft/submitted worklogs make labour incomplete; rejected worklogs are excluded. Missing source-close assertions never become zero. A trusted operator/admin must submit a PeriodCompleteness manifest declaring whether each revenue, cloud, labour and other-direct source is complete. A verified complete empty source is zero; an unverified empty source is unknown.

Customer-direct costs are included only for the matching customer and currency. Shared costs must first be materialized as append-only customer cost records using an explicit equal-share, usage-weighted, revenue-weighted or manual policy. Manual allocations must reconcile exactly; weighted allocations assign any Decimal residual to the final stable customer ID so the total exactly equals the source amount. Allocation evidence records the actor, source, method, version and recipients. Shared/unallocated costs remain excluded from customer gross margin and mark the relevant component incomplete until fully allocated. Cross-currency costs also mark the relevant component incomplete; they are never converted or summed.

Cost corrections append a reversal of the latest effective amount, a replacement amount and a verified evidence record in one repository transaction. The original source line is never mutated. Later Cost Explorer syncs recognize a corrected source only when its latest audited replacement matches the upstream amount; a subsequent provider revision requires another correction.
