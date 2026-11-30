# ADR-0011: Phase B intelligence engine boundaries

Status: Accepted
Date: 2026-11-30

## Context

Phase A provides canonical tenant-scoped records and deterministic customer-period profitability. Phase B requires margin deterioration alerts, assisted investigations, recovery what-if analysis and a human-controlled recommendation workflow. Financial correctness and tenant isolation must not depend on model behavior.

## Decision

1. Implement margin deterioration as deterministic rules over canonical AWS cost, approved labour, ticket, SLA and contract records. Each finding includes rule ID, period, severity, formula, thresholds and source record IDs. Insufficient baseline data suppresses comparative alerts rather than substituting zero.
2. Use one Strands Agents SDK orchestrator with Amazon Bedrock. Register a fixed, small set of read-only tools. Bind tenant, customer and period in server-side closures; do not accept these selectors from model tool arguments.
3. Keep financial arithmetic, baselines, scenario calculations and input fingerprints in deterministic Decimal services. The model explains evidence and identifies likely relationships; it cannot calculate or change financial values.
4. Validate agent output with a versioned JSON Schema and verify every evidence reference against the exact set returned by authorized tools. Treat all imported source text as untrusted prompt content.
5. Bound tool calls, response tokens, API record counts and Lambda execution time. Disable automatic Strands retry behavior for this synchronous API path. Bedrock InvokeModel IAM permission is scoped to an explicit model/inference-profile ARN parameter.
6. Recovery simulation is a read-only what-if calculation and requires a complete Phase A baseline. It never persists allocations or changes contracts.
7. Recommendations are tenant-scoped and evidence-backed. Approval/rejection is a human action. Recommendation and audit events are transactionally written; decisions are append-only and one decision per action is enforced by a stable idempotency key.
8. Live Bedrock quality evaluation, model/region choice and cost/latency measurements remain a deployment gate. CI validates the agent boundary with deterministic fixtures and mocked Strands/Bedrock; this is not represented as live-model validation.

## Consequences

- Model changes cannot alter gross profit or margin arithmetic.
- The first implementation is intentionally synchronous and bounded; larger workloads require an asynchronous job design.
- Rule thresholds require calibration against representative MSP datasets before broad production use.
- Tenant-level unallocated spend is surfaced as a data-quality finding and never attributed to an individual customer.
- Human approval does not trigger AWS infrastructure, billing or external accounting actions.

## References

- docs/intelligence/phase-b-intelligence-engine.md
- docs/architecture/architecture.md
