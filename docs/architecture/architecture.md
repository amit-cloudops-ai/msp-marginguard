# Architecture (v1)

```mermaid
flowchart LR
  U[MSP user] --> CF[CloudFront + S3 frontend]
  CF --> APIGW[API Gateway + Cognito authorizer]
  APIGW --> L[Lambda API - Python]
  L --> DDB[(DynamoDB single table)]
  L --> S3[(S3 uploads/reports)]
  L --> CE[Cost Explorer read-only]
  L --> AG[Strands agent Lambda]
  AG -->|narrow read-only tools| L
  AG --> BR[Amazon Bedrock]
  L --> CW[CloudWatch logs/metrics]
```

Principle: deterministic services own the facts; the agent investigates the facts; a human authorizes actions.

## Canonical domain records
- The formal v1 JSON Schema is `schemas/canonical-v1.schema.json`; examples are in `schemas/examples/`.
- Customer, contract, recognized revenue, cost, labour, ticket, SLA policy/measurement and evidence records share a tenant-scoped envelope and source provenance.
- CSV and AWS Cost Explorer adapters normalize into canonical records before calculations or agent access. Provider field names do not enter domain logic.
- Cost allocation, approval status, currency, completeness and source de-duplication are validated before margin aggregation. See `docs/data/canonical-data-model.md`.

## Tenant isolation and authenticated API
- API Gateway HTTP API uses a Cognito JWT authorizer; the Lambda additionally requires access-token use and an approved app-client ID.
- Cognito subject is mapped to an active membership item in the shared DynamoDB table (`PK=USER#<sub>`, `SK=TENANT#<id>`). Multiple memberships require an explicit tenant selector that is verified against those memberships.
- The browser and uploaded files cannot grant tenant access. All canonical records, idempotency markers, natural-key markers, rate counters and object keys use the tenant resolved from server-side membership.
- Membership provisioning is operator-controlled; no public API grants tenant access.
- Per-tenant fixed-window request quotas and API Gateway throttles protect the synchronous upload route.
- The authenticated upload route is `POST /v1/imports/{entityType}`; approved import profiles are deployment configuration, not client input.
- See `infra/template-api.yaml` and `docs/deployment/api-ingestion-deployment.md`.

## AWS Cost Explorer ingestion
- Read-only Cost Explorer `GetCostAndUsage` adapter: daily `UnblendedCost` grouped by linked account and service, filtered by a server-owned tenant account allowlist.
- Cost lines are normalized into canonical records and remain explicitly unallocated; account IDs are never treated as customer IDs.
- Six-hour tenant-scoped cache supports S3 persistence; bounded pagination, retries and result ceilings protect API spend and runtime.
- Authenticated routes connect tenant-owned linked accounts through a dedicated customer role, expose sync status, and trigger one-account sync requests. The Lambda can assume only the exact read-only role name and validates the returned account identity.
- Six-hour tenant-scoped S3 cache uses SSE-S3. The synchronous API is bounded to 90 days, one page and 5,000 records per invocation.
- Revised source amounts require tenant_admin correction: append reversal + replacement + verified evidence. Subsequent sync recognizes the latest correction; a new upstream revision requires a new correction.
- Customer AWS spend remains unallocated until an explicit manual/equal-share/usage-weighted/revenue-weighted allocation is materialized with audit evidence. Customer margin excludes unresolved unallocated/shared cost.
- See `docs/data/cost-explorer-integration.md` and `docs/security/aws-cost-explorer-cross-account-role.md`.

## Financial engine and customer profitability
- Calculation version 2 uses 34-digit Decimal precision, an explicit v1 currency allowlist and stable SHA-256 input fingerprints. No LLM performs financial arithmetic.
- Customer-period profitability combines normalized recurring contract revenue, canonical one-time/usage/T&M/hybrid-variable revenue lines, direct/allocated AWS costs, approved labour and other direct costs.
- Source completeness is explicit; missing data remains unknown. Calculation snapshots, corrections and allocations are append-only evidence. See `docs/data/phase-a-backend-platform.md`.

## CSV ingestion and persistence
- Each CSV upload has an explicit entity type and configured column mapping; the importer never guesses columns.
- The complete file is validated before writes. A single invalid row rejects the whole file.
- Source IDs are idempotent; changed source content is a conflict rather than an overwrite. Customer, contract, ticket and SLA policy natural keys are tenant-unique.
- DynamoDB record, idempotency and natural-key markers are committed transactionally. Raw source files can be archived in a private encrypted S3 bucket with a tenant-scoped key.
- See `docs/data/csv-ingestion-and-persistence.md` for limits, mappings, table contract and API/security requirements.
- Agent tools receive tenant_id from the server, never from model output.

## Agent investigation (sequence)
1. User picks customer + period -> API creates an investigation record.
2. Agent calls tools: get_margin_summary, get_cost_breakdown, get_labour_hours, get_ticket_stats, get_sla_events, get_baseline.
3. Each tool returns numbers + evidence IDs computed by deterministic code.
4. Agent returns structured JSON: findings[], each with evidence_ids, confidence, data_gaps.
5. Server validates that every cited evidence ID exists; uncited claims are dropped.
6. Recommendations are stored as PENDING; a human approves/rejects; an audit row is written.

## Cost control
Budget alarm first. Cache Cost Explorer results. Cap agent tokens and tool calls per investigation. Clean-up script before and after demo.
