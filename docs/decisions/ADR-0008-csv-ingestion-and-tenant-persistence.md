# ADR-0008 CSV ingestion and tenant-scoped persistence

Status: Accepted  
Date: 2026-11-30

## Context

Canonical schemas are useful only if every source enters through a consistent validation and persistence boundary. CSV imports must not trust tenant identifiers from files, silently coerce financial values, partially commit invalid files, or overwrite previously imported source records. The persistence adapter must preserve tenant isolation and be testable without AWS resources.

## Decision

1. Support one canonical entity type per CSV upload, with an explicit server-configured column mapping and source identity column.
2. Derive tenant identity from verified authentication context and server-side tenant membership. Reject any CSV containing a tenant_id column. The importer accepts tenant_id only as trusted service input; HTTP/API authorization is a separate integration requirement.
3. Validate the complete file before writes. Enforce UTF-8, strict CSV structure, file/row/column/field limits, JSON Schema Draft 2020-12, supported currency allowlist, IANA timezone, domain invariants and same-tenant references.
4. Keep money and quantity values as decimal strings through ingestion. JSON float coercion is forbidden.
5. Use a tenant-scoped repository abstraction with an in-memory test implementation and a DynamoDB adapter. DynamoDB partition keys always include the trusted tenant ID.
6. Commit each import batch in one DynamoDB transaction: canonical record + source-idempotency marker + natural-key marker where applicable. Limit the batch to 33 rows to remain within the 100-action transaction limit.
7. Same tenant/entity/source-system/source-record identity and same business content is an idempotent no-op. Re-use of the source identity with changed content is a conflict; no silent overwrite. A separate append-only correction workflow must be designed before updates are supported.
8. Archive accepted original CSV bytes in a private tenant-scoped S3 key when production wiring supplies the S3 archive adapter. Record file SHA-256 and archive URI as source provenance. Archive failure blocks canonical persistence.
9. The ingestion adapter does not create AWS resources or configure IAM, bucket policies, encryption keys, retention, API Gateway, Cognito or HTTP handlers. These are separate reviewed infrastructure and API deliverables.

## Consequences

- Every CSV adapter is deterministic and provider-neutral; external columns map explicitly into the canonical domain model.
- Invalid files are rejected without partial writes and return sanitized row/field errors.
- DynamoDB source idempotency and natural-key uniqueness are protected by conditional transactional writes, including race handling.
- Production deployment requires a tenant-membership resolver, approved source mappings, private S3 bucket policy, DynamoDB table, least-privilege IAM and retention controls.
- CSV upload and import limits are intentionally conservative for a synchronous v1 path; larger imports require an asynchronous job workflow and chunk-level status semantics.
- boto3 and jsonschema are runtime dependencies; licence, vulnerability and lockfile review remain required before production release.

## Alternatives considered

- Trusting tenant_id from CSV or browser: rejected because it enables cross-tenant writes.
- Header inference / permissive coercion: rejected because ambiguous mappings and implicit numeric conversions undermine auditability.
- Per-row writes without batch atomicity: rejected because a failed upload could leave a partially imported file.
- Last-write-wins updates for source records: rejected because financial/operational history must be corrected through an explicit, auditable version workflow.
