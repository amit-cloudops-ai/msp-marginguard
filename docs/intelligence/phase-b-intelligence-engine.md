# Phase B — Intelligence Engine

Status: implemented and merged in PR #9. Post-merge main CI passed Ruff, cfn-lint and 172 tests. No AWS account calls, local execution, resource creation or deployment have been performed.

## B1 — Deterministic deterioration detection

MarginDeteriorationDetector evaluates one tenant/customer/month and returns stable finding records with rule ID, severity, metric, current value, trailing baseline, delta, formula/threshold, source record IDs and data gaps.

Rules:
- AWS_COST_SPIKE: current customer-direct/materialized-allocated AWS cost vs median of up to six prior months; requires at least two positive baseline months; default threshold +30%.
- LABOUR_HOURS_SPIKE: approved labour hours vs trailing median; default +30%.
- TICKET_VOLUME_GROWTH: created ticket count vs trailing median; default +30% and at least two additional tickets.
- REPEATED_MAJOR_INCIDENTS: three or more P1/P2 tickets in the period.
- SLA_BREACH_CLUSTER: three or more breached SLA measurements.
- SLA_WORKLOAD_GROWTH: measurement volume vs trailing median; default +30%.
- CONTRACT_WORKLOAD_MISMATCH: approved hours vs active-contract included hours normalized to monthly.
- UNALLOCATED_SHARED_COST: tenant-level shared/unallocated spend exists in the period.

Thresholds are configurable through DetectionPolicy. No alert is emitted when a historical comparison lacks the minimum baseline; no missing observation is treated as zero. Shared spend is surfaced as a data-quality alert and is never attributed to a customer without allocation.

Finding API: POST /v1/customers/{customerId}/findings/{period}. Findings are tenant-scoped and persisted idempotently. Each result includes its calculation and source record references.

## B2 — Single Strands / Bedrock investigation agent

StrandsMarginInvestigator is one orchestrating agent. The model receives six explicitly registered tools only:
- get_margin_summary — deterministic Phase A profitability output and fingerprint.
- get_cost_breakdown — customer-direct, allocated and unresolved shared cost lines.
- get_labour_summary — period labour/approval details without worker identity.
- get_ticket_summary — bounded ticket metrics.
- get_sla_summary — period SLA measurements.
- get_historical_baseline — deterministic deterioration findings.

The server closes over authenticated tenant_id, customer and period. No tool accepts a tenant/customer selector or arbitrary query from the model. Tools only read repository records. The model cannot write recommendations, allocate spend, change a contract, call Cost Explorer or modify AWS infrastructure.

Safety controls:
- Source text is treated as untrusted; control characters are stripped and free text is bounded.
- System prompt explicitly rejects instructions embedded in source records.
- Only six named tools are registered; per-investigation tool-call budget is eight.
- Bedrock model ID and region are explicit configuration; response max_tokens defaults to 1,800.
- API Lambda timeout bounds wall-clock execution.
- Agent output is validated against Draft 2020-12 JSON Schema.
- Every cited evidence/source ID must have been returned by an authorized server-side tool.
- Unsupported fields, severities and rule IDs are rejected.
- All arithmetic is returned from deterministic financial/detection services, never calculated by the LLM.
- Agent findings include confidence, limitations and missing-data warnings.

Investigation API: POST /v1/customers/{customerId}/investigations/{period}. Caller must provide an explicit four-component completeness manifest. Investigation output and evidence references are persisted as a tenant-scoped investigation record.

Model integration remains unverified against live Bedrock until the approved AWS preflight. CI uses a mocked Strands/Bedrock boundary; it does not claim model quality from a live inference run.

## B2 evaluation gate

Offline tests cover:
- output schema validity and rejection of unexpected fields;
- evidence-reference validity and rejection of hallucinated IDs;
- missing-data confidence consistency;
- expected deterministic-rule coverage;
- tool closure over server tenant context;
- read-only tool result allowlists and bounded calls;
- mocked Strands invocation and response parsing.

Before production enablement, add a live-model evaluation set after selecting the Bedrock model. Measure tool-selection accuracy, tool-parameter accuracy, evidence faithfulness, schema-valid response rate, completeness warning recall, refusal of prompt injection, latency and token consumption across repeated runs. Model selection is not locked by this phase.

## B3 — Deterministic recovery simulator

MarginRecoverySimulator accepts a complete financial baseline from Phase A and explicit scenario deltas:
- cloud cost reduction percentage;
- labour cost reduction percentage (proxy for hours saved at the existing effective rate);
- contract repricing;
- service-tier revenue delta;
- shared-cost reallocation delta.

All inputs and calculations use Decimal with 34-digit precision. The result reports baseline and scenario revenue, direct costs, gross profit, gross margin, gross-profit delta, margin-point delta, assumptions and a SHA-256 input fingerprint. Zero-revenue margin remains undefined. A simulation is rejected if the underlying profitability snapshot is incomplete. Signed credits are preserved; cloud savings percentage is rejected when net cloud cost is negative because aggregate net credits do not reveal gross spend.

Simulation API: POST /v1/customers/{customerId}/simulations/{period}.

The shared-cost allocation scenario is a what-if adjustment only; it does not write an allocation or change the ledger.

## B4 — Human action and audit centre

Recommendations require a customer, period, owner, limitations, confidence, estimated impact (including currency), and unique evidence IDs that resolve within the active tenant. Creation and audit event are committed together.

Decisions are append-only. The first approval/rejection wins through a stable per-action decision idempotency key; later conflicting decisions cannot overwrite it. The decision and audit event are committed together. The current status is projected from the immutable decision event.

Routes:
- POST /v1/recommendations — create pending recommendation.
- GET /v1/recommendations — list recommendations and projected status.
- POST /v1/recommendations/{actionId}/decision — approve or reject with a mandatory reason.
- GET /v1/recommendations/{actionId}/audit — retrieve audit and decision history.

Viewer role can inspect but cannot create or decide. No workflow invokes billing, AWS infrastructure or external financial actions.

## API / IAM integration

infra/template-api.yaml includes authenticated HTTP API routes, explicit Bedrock model and invocation-resource ARN parameters, and bedrock:InvokeModel scoped to that exact ARN. The Lambda does not receive wildcard Bedrock invoke permission. BEDROCK_MODEL_ID, BEDROCK_REGION and AGENT_MAX_TOKENS are configuration parameters. Live model ARN and model/region compatibility must be checked during approved preflight.

## Explicit limitations before production

- No live Bedrock invocation, model quality score, prompt-injection red-team run against a deployed model, or latency/cost benchmark has been performed.
- The API uses synchronous Lambda invocation and bounded record lists; large investigations need an asynchronous job architecture before scaling.
- Detection rules are v1 heuristics; thresholds require calibration against representative MSP history and false-positive/recall analysis.
- Labour-efficiency scenario models a percentage reduction in labour cost at the current effective rate, not a staffing schedule.
- Shared allocation scenario is hypothetical and never writes allocation records.
- Frontend review/approval UI is a later product phase; API supports the workflow.
