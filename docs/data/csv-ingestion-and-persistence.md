# CSV ingestion and tenant-scoped persistence — v1

**Status:** implemented adapter and repository contracts; no AWS resources deployed.  
**Canonical source:** `schemas/canonical-v1.schema.json`  
**Code:** `backend/marginguard/ingestion/`

## 1. Ingestion boundary

The v1 importer accepts one entity type per CSV file. A caller supplies an explicit mapping from uploaded column names to canonical fields. It never guesses field mappings from headers. The source-record identity column is configured separately and becomes `source.record_id`.

The tenant ID is injected by the trusted server-side caller after authentication and authorization. The importer rejects any CSV containing a `tenant_id` header, even if values are blank. A future HTTP/API handler must derive tenant membership from verified Cognito claims and a server-side tenant-membership lookup; it must never accept a tenant ID from a request body, query string, header or file as an authorization decision.

## 2. Supported import contract

- Entity types: customer, contract, cost, labour, ticket, SLA policy, SLA measurement and evidence.
- UTF-8/UTF-8-BOM CSV only; strict parser; unique, whitespace-clean headers.
- Maximum raw upload: 1 MB; maximum columns: 100; maximum field: 20,000 characters.
- Maximum rows: 33, to keep a worst-case DynamoDB transaction below 100 actions (record + idempotency + natural-key marker per row).
- Explicit mapping required. Server-owned envelope fields (`tenant_id`, `id`, schema version, timestamps, source envelope and external refs) cannot be mapped.
- JSON object/array fields must be valid JSON in a single CSV cell. Booleans accept only true/false. Integer fields accept non-negative base-10 integers. Money/quantity fields remain decimal strings; no float conversion.
- Currency fields are checked against a configured allowlist in addition to schema shape. Default development allowlist is INR, USD, EUR and GBP; production must inject the currencies supported by the tenant.
- IANA timezone names are validated with `zoneinfo`; source retrieval timestamps must include an offset.
- All rows are structurally and domain validated before persistence. One invalid row rejects the whole file and reports row/field errors. No partial writes are made.
- CSV formulas are never evaluated. Export code must separately neutralize spreadsheet formula prefixes; that is outside this import adapter.

## 3. Provenance and raw-file archive

Each canonical record includes a source system, external source record ID, server retrieval timestamp and import batch ID. The importer calculates SHA-256 over the original upload bytes and records it in `source.content_hash`.

Production wiring supplies `S3RawUploadArchive` with an already configured S3 client, private bucket and optional KMS key. The adapter writes to:

`tenants/{tenant_id}/imports/{batch_id}/{sha256}.csv`

It uses SSE-S3 by default or SSE-KMS when a key is configured, sets content type/disposition and metadata, and never sets public ACLs. It does not create a bucket, set bucket policy, enable versioning or define retention. Those are IaC requirements: Block Public Access, bucket-owner enforced ownership, TLS-only policy, encryption, versioning where required, access logging, lifecycle/retention and least-privilege access. Archive occurs only after all rows validate and before database writes; if archive fails, no canonical records are persisted. If persistence later fails, an unreferenced archived object may remain and must be handled by the configured lifecycle policy.

The file hash and S3 URI are provenance metadata, not part of the source business-content hash. Re-importing the same source record with a different batch ID or archive key remains idempotent.

## 4. Validation and integrity

The importer validates:
- JSON Schema Draft 2020-12, including enums, dates, formats, required properties, decimal strings and closed object shapes.
- Currency allowlist and IANA timezone database.
- Contract end date is not before start date.
- Labour work date month matches the supplied reporting period.
- Materialised labour cost equals hours × hourly rate and includes a calculation version.
- Tenant-local references for customer, contract, ticket, SLA policy and evidence subject.
- Referenced customer/currency consistency; contract and ticket/customer relationships; SLA policy/measurement customer consistency.
- Cost allocation consistency remains enforced by the canonical JSON Schema.

Reference resolution uses a tenant-scoped repository lookup. A missing record in the active tenant is rejected, even if a record with the same ID exists in another tenant. Imports should be ordered by dependencies: customer → contract → SLA policy → ticket/labour/cost → SLA measurement/evidence.

Natural keys enforced by the repository:
- customer: normalized customer code;
- contract: normalized contract number;
- ticket: source system + normalized ticket number;
- SLA policy: contract + normalized policy name + effective date.

Source idempotency key: tenant + entity type + source system + source record ID. Same identity and same business content is a no-op; same identity with changed content is a conflict. The system never silently overwrites financial/operational source history. A dedicated, audited correction/version workflow is a later capability and is not represented as implemented here.

## 5. Persistence adapters

### In-memory adapter

`InMemoryRepository` is deterministic test infrastructure. It enforces tenant partitions, source idempotency, natural keys and file-level atomicity. It is not durable and is never the production persistence target.

### DynamoDB adapter

`DynamoDbRepository` accepts an already configured boto3 DynamoDB Table resource. It uses a tenant partition:

| Item | PK | SK |
|---|---|---|
| Canonical entity | `TENANT#{tenant_id}` | `{ENTITY}#{id}` |
| Source idempotency marker | `TENANT#{tenant_id}` | `IDEMPOTENCY#{sha256}` |
| Natural-key marker | `TENANT#{tenant_id}` | `UNIQUE#{ENTITY}#{sha256}` |

Canonical JSON is stored in `record_json`; keys and markers are separate DynamoDB attributes. All low-level transaction values are serialized with boto3 `TypeSerializer`. Each row's entity, idempotency marker and optional natural-key marker are written in one `TransactWriteItems` call with conditional puts. A race causes the whole transaction to fail; the caller can retry safely. At most 33 rows are accepted to remain within DynamoDB's 100-action transaction limit even when all rows need natural-key markers.

Every read requires a tenant ID from the trusted server context and includes it in the partition key. No cross-tenant scan or client-selected partition key exists in the adapter. The table must have string `PK` and `SK` attributes. The adapter does not provision tables, indexes, backups, encryption or IAM.

## 6. API/service integration contract

A future handler must:
1. Verify Cognito JWT signature, issuer, audience/client ID, expiry and token use.
2. Resolve the authenticated subject to an active tenant membership server-side.
3. Enforce upload size and content-type limits before reading the body.
4. Construct `CsvImportSpec` using trusted tenant context and an approved source-system/mapping configuration.
5. Invoke `CsvIngestor`; do not allow arbitrary callers to supply tenant ID, source system or field mapping.
6. Return batch ID, accepted/rejected/conflict status, row counts and sanitized row/field errors. Never return raw source rows, credentials or another tenant's information.
7. Emit structured audit events with tenant, actor subject, source system, batch ID, file hash, status and counts; do not log CSV contents.
8. Apply per-tenant rate/volume limits and retain raw files only for the configured retention period.

## 7. Explicit non-goals and remaining integration

This layer does not yet implement an HTTP upload endpoint, Cognito authorizer, S3 bucket/IAM policies, DynamoDB table/IaC, KMS key, retention lifecycle, signed URL flow, asynchronous large-file ingestion, external PSA connector, automatic source corrections, or production currency registry. Those must be implemented and tested in the API/security/infrastructure work before AWS deployment. No AWS account calls or resources are used by these adapters.
