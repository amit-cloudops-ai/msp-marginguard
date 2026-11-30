# Financial model (calc_version = 1)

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
- `currency` is a three-letter uppercase currency code. V1 accepts the ISO-4217 code shape; ingestion must validate against the supported currency registry before persistence.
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

Python's Decimal arithmetic still follows the active Decimal context precision for operations such as division. The engine preserves the resulting Decimal and does not apply a separate currency quantization step.

## Provenance and allocation

Every result carries `tenant_id`, `customer_id`, `period`, `currency`, `sources` and `calc_version`. V1 supports one currency per customer-period; currency conversion is out of scope. Duplicate source records (same natural key) must be rejected by ingestion, not silently summed. Shared infrastructure cost must carry an explicit allocation method (even, by_usage, by_revenue); unallocated shared cost remains visible and must not be silently assigned.

## Implementation and verification

- Implementation: `backend/marginguard/financial/engine.py`
- Tests: `backend/tests/financial/test_engine.py`
- Financial math is deterministic and contains no I/O or LLM calls.
