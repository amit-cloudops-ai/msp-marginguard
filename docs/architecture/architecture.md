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
- Customer, contract, cost, labour, ticket, SLA policy/measurement and evidence records share a tenant-scoped envelope and source provenance.
- CSV and AWS Cost Explorer adapters normalize into canonical records before calculations or agent access. Provider field names do not enter domain logic.
- Cost allocation, approval status, currency, completeness and source de-duplication are validated before margin aggregation. See `docs/data/canonical-data-model.md`.

## Tenant isolation
- The authenticated Cognito subject is verified, then mapped to an active tenant membership server-side; the browser and uploaded files cannot select a tenant.
- All DynamoDB keys start with `TENANT#<id>`; every repository read/write is scoped by the tenant derived from verified server context.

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
