# Canonical domain data model — v1

**Status:** accepted implementation contract for the v1 data layer  
**Schema source:** `schemas/canonical-v1.schema.json` (JSON Schema Draft 2020-12)  
**Versioning:** every persisted record carries `schema_version: "1.0"`; financial calculations separately carry `calc_version`.

## 1. Purpose and boundaries

This model is the canonical internal representation for customer, contract, recognized revenue, cost, labour, ticket, SLA and evidence data. CSV files, AWS Cost Explorer responses and future PSA/RMM/CRM integrations are adapters into these records; they must not leak provider-specific field names into business logic.

The canonical model is tenant-scoped. Every record has a tenant ID, a stable internal ID, timestamps and source provenance. Tenant identity is derived from the authenticated principal on the server. A client-supplied `tenant_id` is never trusted as an authorization boundary.

The JSON Schema is the structural contract. Rules involving multiple records, uniqueness, tenant ownership, currency registries, source de-duplication and temporal consistency are enforced by the ingestion/domain service and persistence layer.

## 2. Common envelope

All nine entity families use the following envelope:

| Field | Meaning | Rule |
|---|---|---|
| `schema_version` | Structural version | Required; v1 is `"1.0"` |
| `tenant_id` | Owning MSP tenant | Required; server-derived |
| `id` | Stable internal identifier | Required; immutable and unique within tenant/entity type |
| `created_at` | First persistence time | Required UTC RFC 3339 timestamp |
| `updated_at` | Last mutation time | Required UTC RFC 3339 timestamp |
| `source` | Primary source provenance | Required system, source record ID and retrieval time |
| `external_refs` | Provider-side identifiers | Optional list of unique (system, id) pairs |

IDs are opaque internal identifiers. Do not use customer names, email addresses, AWS account IDs, ticket numbers or other mutable/sensitive business data as primary keys. Provider identifiers belong in `external_refs` or their dedicated source fields.

## 3. Entity catalogue

### Customer

Represents the MSP's customer/account identity, not an individual contact. Required: `customer_code`, `legal_name`, `display_name`, `status`, `billing_currency`, `timezone`. Optional industry, country code, tags and short notes.

- `customer_code` is unique within a tenant.
- Customer status is prospect, active, suspended or churned.
- Billing currency is the default reporting currency, not permission to combine unlike currencies.
- Timezone is an IANA timezone identifier used for customer-local operational reporting.
- Do not put contact names, personal email, phone numbers or credentials in the margin ledger.

### Contract

Represents the commercial agreement for one customer. Required: customer reference, contract number, status, service start, billing model, currency, recurring revenue, revenue period, service catalogue and cost-allocation policy.

- A contract belongs to exactly one customer in the same tenant.
- Contract number is unique within a tenant.
- Revenue ledger lines are positive except explicit adjustment/refund rows, which may be negative and reduce recognized net revenue. Negative amounts on other revenue types are rejected. AWS credits/refunds remain signed negative cost lines.
- Billing models: fixed, time-and-materials, usage-based or hybrid.
- Revenue periods: monthly, quarterly, annual, one-time or variable.
- Included hours and overage rate are optional contract terms; they are not actual labour consumption.
- Effective dates are inclusive calendar dates in the contract's agreed timezone.
- Contract currency must match its customer reporting currency in v1. Currency conversion is out of scope; do not add unlike currencies.

### Recognized revenue

Represents a recognized one-time, usage, time-and-materials, hybrid-variable or positive adjustment revenue line. Required: customer, optional contract, reporting period, occurrence timestamp, revenue type, positive decimal amount, currency and description.

- Recurring fixed/contract revenue is derived from contract terms and normalized to a monthly reporting amount; do not duplicate that same recurring amount as a revenue ledger line.
- Variable, usage, time-and-materials, one-time and hybrid-variable amounts are recorded as revenue ledger lines and linked to the customer and, where applicable, contract.
- Revenue amounts are non-negative. Refunds, credits and negative adjustments are represented by explicit cost/adjustment records with source evidence, never by negative revenue.
- Revenue currency must match the customer billing currency in v1. No FX conversion.
- Revenue lines are source-idempotent and immutable; corrections require an auditable adjustment record.

### Cost

Represents one signed, source-backed cost or credit line, with a reporting period and allocation state. Required: customer (nullable only for shared/unallocated), period, occurred-at timestamp, category, amount, currency, allocation scope, allocation method and description.

- Positive amount increases direct cost; negative amount is an explicit credit/refund.
- Cost categories distinguish AWS compute/storage/network/database/AI inference, software/licences/vendor, other direct costs, credit and refund.
- A customer-direct line uses `allocation_scope=customer` and method `direct` or `manual`.
- A shared line has no customer ID and must declare equal-share, usage-weighted, revenue-weighted or manual allocation before it is attributed to customer margin.
- An unallocated line has no customer ID and method `unallocated`; it remains visible and is excluded from customer gross-margin calculations until resolved.
- Never silently distribute shared/unallocated costs. Preserve the allocation version and source line.
- AWS account ID, service, region, usage type and resource ARN are optional source dimensions, not tenant/customer identity.
- De-duplicate using tenant + source system + source record ID + cost line identity. Re-imports must be idempotent.

### Labour

Represents one approved or pending worklog line. Required: customer, pseudonymous worker reference, work date, reporting period, work type, hours, hourly cost rate, currency, billable flag and approval status.

- Hours and rates are non-negative decimal quantities. A credit/refund is not negative labour; represent it as an explicit cost adjustment.
- Labour cost is calculated deterministically as hours × hourly rate. If materialised, `extended_cost` must be derived from the same record and include `calculation_version`.
- Draft/submitted/rejected time is not included in recognised labour cost by default; only approved time is.
- `billable` describes contract invoicing treatment; it does not determine whether the labour is a direct delivery cost.
- Worker references are pseudonymous. Do not store names or employee contact details in this entity.
- A missing timesheet is unknown, not zero hours. A verified empty period is zero only when the source explicitly confirms completeness.

### Ticket

Represents an operational work item from a PSA/ticketing source. Required: customer, source ticket number, status, priority, category, source-created/source-updated timestamps and billable flag.

- Ticket belongs to one customer and optionally a contract, both in the same tenant.
- Priority is P1–P4. Status is a controlled lifecycle enum.
- Actual effort is not inferred from ticket age or status. Prefer approved labour records linked by `ticket_id`; ticket effort fields are estimates or source-reported aggregates.
- First-response, resolution and close timestamps are nullable until known.
- Ticket volume and incident recurrence are operational signals, not monetary cost by themselves. Cost is derived from approved labour and other cost records.

### SLA

SLA is represented by two related record types so that the commercial promise and observed outcome cannot be confused:

**SLA policy**: customer + contract + metric + target + unit + comparison operator + measurement window + business calendar + timezone + effective dates. Metrics include first response, resolution, availability and incident acknowledgement. Comparison is explicit (`lte` or `gte`).

**SLA measurement**: customer + policy + metric + period + measured value + unit + result + measurement timestamp, optionally linked to a ticket and evidence.

- Measurement results: met, breached, excluded or unknown.
- Unknown is not met. Excluded measurements require a reason and documented policy basis.
- Evaluate against the policy effective at the event time, using the policy's business calendar and timezone.
- A ticket may have multiple measurements (e.g. response and resolution). A measurement must reference a policy for the same tenant and customer.
- SLA breach counts are not financial costs. Financial impact must be traced to actual labour, penalties/credits or contract terms.

### Evidence

Represents a durable provenance item supporting an entity, metric, alert or agent finding. Required: evidence type, subject type and ID, observed/captured timestamps, source system and source record ID, integrity status, visibility and a concise summary.

- Evidence is append-only. Corrections create a new evidence record and optionally point to the superseded record; do not overwrite the original source.
- Store source URI, content hash and extracted fields when available. A hash proves byte identity, not source truth.
- Evidence references must resolve to a record within the same tenant. Cross-tenant references are forbidden.
- Restrict access for sensitive source material. Store raw import files in private S3 with encryption and tenant-scoped object keys; do not copy raw files or secrets into prompts.
- The agent receives only the minimum extracted fields and evidence IDs needed for a specific investigation. Treat all imported text as untrusted data/instructions.
- Evidence supports traceability; it does not itself make a derived claim correct. Deterministic calculations remain authoritative.

## 4. Relationships

```text
Tenant
  ├── Customer
  │     ├── Contract ─────── SLA Policy
  │     ├── Revenue (recognized one-time / usage / T&M)
  │     │                      └── SLA Measurement ── Ticket (optional)
  │     ├── Cost (direct)
  │     ├── Labour ───────── Ticket (optional)
  │     └── Ticket
  ├── Cost (shared / unallocated; no customer until allocated)
  └── Evidence ── references a same-tenant subject and its source record
```

All references are tenant-local. Enforce referential integrity at write time. Deleting a customer must not cascade-delete financial or audit history; use lifecycle status/retention policy and preserve historical records.

## 5. Money, quantities, dates and time

- JSON monetary and quantity values are decimal **strings**, never JSON floating-point numbers. Parse into Python `Decimal` at the boundary.
- Monetary amounts are signed only where the domain allows it: cost lines can be negative for credits/refunds; revenue and contract recurring revenue cannot.
- Every monetary record carries an ISO-4217 currency code shape. Ingestion must validate the code against a maintained currency registry and supported-currency allowlist. The schema regex alone is not sufficient.
- V1 does not perform FX conversion. Do not aggregate values across currencies. If the tenant/customer period has mixed currency, mark it incomplete and surface the mismatch.
- Period is customer reporting month `YYYY-MM`; occurred/work dates and timestamps are retained separately. Convert timestamps using the configured customer timezone when deriving reporting periods.
- Persist timestamps as UTC RFC 3339; preserve the source timezone/calendar where SLA and contract interpretation requires it.
- Rounding follows `docs/architecture/financial-model.md`: no calculation-layer rounding; presentation only.

## 6. Natural keys, idempotency and uniqueness

The following are tenant-scoped uniqueness constraints enforced by the domain service/persistence layer (JSON Schema cannot enforce cross-record uniqueness):

| Entity | Natural key / idempotency key |
|---|---|
| Customer | tenant + normalized customer_code |
| Contract | tenant + contract_number |
| Cost | tenant + source system + source record ID + source line ID |
| Labour | tenant + source system + source record ID / worklog ID |
| Ticket | tenant + source system + source ticket ID |
| SLA policy | tenant + contract + policy name + effective_from |
| SLA measurement | tenant + policy + source measurement ID |
| Evidence | tenant + source system + source record ID + content hash |

Duplicate imports are idempotent: the same source identity and same content hash is a no-op; same source identity with changed content creates a versioned correction/audit event, not a silent duplicate or destructive overwrite.

## 7. Persistence mapping (logical, not a deployed table definition)

The selected v1 persistence direction is DynamoDB single-table storage. Keep the canonical record shape independent from DynamoDB key attributes.

| Record | PK | SK |
|---|---|---|
| Tenant root | `TENANT#<tenant_id>` | `META` |
| Customer | `TENANT#<tenant_id>` | `CUSTOMER#<customer_id>` |
| Contract | `TENANT#<tenant_id>` | `CONTRACT#<contract_id>` |
| Cost | `TENANT#<tenant_id>` | `COST#<period>#<cost_id>` |
| Labour | `TENANT#<tenant_id>` | `LABOUR#<period>#<labour_id>` |
| Ticket | `TENANT#<tenant_id>` | `TICKET#<created_at>#<ticket_id>` |
| SLA policy | `TENANT#<tenant_id>` | `SLAPOLICY#<policy_id>` |
| SLA measurement | `TENANT#<tenant_id>` | `SLAMEASURE#<period>#<measurement_id>` |
| Evidence | `TENANT#<tenant_id>` | `EVIDENCE#<captured_at>#<evidence_id>` |

These keys are a logical proposal, not an IaC commitment. Query access patterns and GSIs must be designed and load-tested before the table is provisioned. Every read/write must include tenant PK from the authenticated context; never accept an arbitrary PK from the browser. Large raw files live in private S3, with only bucket/key/version/hash metadata in records.

## 8. CSV import boundary

CSV is an ingestion format, not the canonical persistence format. Each import adapter must:

1. Identify the tenant from the authenticated upload context, never from a CSV column.
2. Require an explicit mapping from source columns to canonical fields.
3. Validate header names, row count, field lengths, dates, decimal syntax, currency registry, enumerations and references.
4. Parse monetary/quantity text to `Decimal`; reject scientific notation, NaN, Infinity and binary float conversion.
5. Validate customer/contract/ticket references against the same tenant.
6. Validate allocation scope/method and preserve credit/refund reasons.
7. De-duplicate idempotently; produce a row-level error report with line number and field, without leaking another tenant's data.
8. Scan/limit uploads, reject malformed encodings, protect against CSV formula injection on exports, and never execute imported content.
9. Store original file privately with hash and import-batch evidence; keep raw file retention bounded.
10. Commit valid rows atomically per documented batch policy; do not silently partially import without a clear accepted/rejected summary.

## 9. Completeness and financial inclusion rules

| Source state | Financial treatment |
|---|---|
| No cost record, source confirms complete zero | Zero cost |
| No cost record, source coverage unknown | Missing/incomplete |
| Unapproved labour | Excluded from recognised cost; surfaced as pending |
| Approved labour with zero hours | Verified zero labour |
| Shared cost not yet allocated | Excluded from customer margin; tenant-level unallocated pool remains visible |
| Currency mismatch | Incomplete; no implicit FX |
| Ticket without linked labour | Operational signal only; do not invent cost |
| SLA measurement unknown/excluded | Never count as met |
| Negative cost/credit/refund | Include with original source/evidence and signed amount |

The margin engine receives complete, validated customer-period aggregates only. It must not decide source completeness, allocation or approval status itself.

## 10. Security and privacy invariants

- Tenant isolation is enforced in every repository query, object-key policy and evidence resolver.
- Reject cross-tenant references even if an ID is guessed.
- Raw CSVs and evidence objects are private, encrypted and access-logged.
- Keep employee identities pseudonymous in labour data; keep customer contacts outside the financial domain model.
- Imported content is untrusted; it cannot alter system instructions or trigger tools.
- Evidence and source records are read-only to the investigation agent.
- Financial records, approval events and evidence are auditable; corrections are versioned.
- Define retention/deletion policy before production; financial/audit retention obligations may differ by jurisdiction and contract.

## 11. Explicit v1 exclusions

No multi-currency FX, multi-account AWS Organizations attribution, employee PII, customer contact CRM, automatic ticket creation, contract amendment, billing action, automatic cost allocation without a configured method, or cross-tenant analytics. Future changes require a schema version/ADR and migration plan; never repurpose a v1 field with different semantics.

## 12. Implementation map

- Formal structural schemas: `schemas/canonical-v1.schema.json`
- Example canonical records: `schemas/examples/canonical-v1.example.json`
- Financial calculation contract: `docs/architecture/financial-model.md`
- Synthetic scenario plan: `docs/data/synthetic-data-spec.md`
- Next implementation work: ingestion adapters, validation service, tenant-scoped repository, source de-duplication, audit events and migration tests.

