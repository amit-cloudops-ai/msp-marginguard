# Phase A — Backend and data platform implementation

**Branch:** feat/phase-a-backend-platform  
**Status:** implementation complete pending CI review and any fixes surfaced by CI.  
**Deployment:** none. No local execution, AWS account calls, resource creation or deployment were performed.

## A1 — AWS Cost Explorer integration

### Authenticated routes

- `PUT /v1/aws/accounts/{accountId}`: tenant_admin only. Accepts a dedicated role ARN and external ID, validates account/role correspondence, assumes the role and verifies STS caller identity. No Cost Explorer call is made during linking.
- `GET /v1/aws/accounts`: returns tenant-scoped account connection metadata and last-sync status; never returns the external ID.
- `POST /v1/aws/cost-sync`: operator/tenant_admin only. Requires one linked account ID, inclusive start and exclusive end dates, maximum 90 days per request, optional forced refresh. One account per invocation bounds runtime and upstream cost.
- `POST /v1/costs/{costId}/corrections`: tenant_admin only. Appends a reversal of the latest effective amount, replacement cost and verified evidence in one transaction.
- `POST /v1/costs/{costId}/allocations`: tenant_admin only. Materializes customer-attributed cost records and audit evidence using manual, equal-share, usage-weighted or revenue-weighted allocation.

### Cross-account security

The application role can assume only roles named `MarginGuardCostExplorerReadOnly` in linked accounts. The customer role must trust the exact MarginGuard Lambda execution role with an exact external ID and grant only `ce:GetCostAndUsage`. Temporary STS credentials are memory-only. Connection metadata is tenant-partitioned in the existing KMS-encrypted DynamoDB table. Full customer-side role setup is in `docs/security/aws-cost-explorer-cross-account-role.md`.

The Lambda execution role receives DynamoDB PutItem for connection records, existing tenant-scoped GetItem/Query/UpdateItem/TransactWriteItems, S3 GetObject/PutObject only for tenant cache keys, S3 PutObject for tenant import archives, and STS AssumeRole only for the dedicated linked-account role name. It is not granted Cost Explorer access directly.

### Synchronization and correction semantics

- Daily `UnblendedCost`; two dimensions: linked account and service.
- Signed decimal costs preserve credits. Account-level AWS lines remain unallocated; no account/customer inference.
- Cache: six-hour S3 cache with tenant prefix and SSE-S3; forced refresh bypasses it.
- API sync bounded to one account, 90 days, one Cost Explorer page and 300 records per invocation. Botocore uses two maximum attempts, 2-second connect and 8-second read timeouts to stay within the synchronous API duration budget.
- Retryable persistence errors are distinct from changed-source conflicts.
- A correction never mutates the original source row. It appends a reversal of the latest effective correction amount, a replacement and audit evidence.
- Subsequent syncs compare upstream values to the latest correction evidence. Matching corrected lines are recognized and not re-imported; a new upstream revision requires another correction.
- Shared costs require a separately versioned allocation ledger. Manual amounts must reconcile exactly; weighted allocation residual is assigned deterministically to the final sorted customer ID.
- No correction/rotation automation or automatic infrastructure changes.

## A2 — Financial domain engine

- Calculation version bumped to 2.
- Fixed Decimal context precision of 34 for labour and margin arithmetic.
- Currency allowlist is INR, USD, EUR and GBP; no FX conversion.
- SHA-256 input fingerprint includes tenant, customer, period, currency, exact Decimal inputs, sorted provenance and calculation version.
- Missing components remain unknown; zero is accepted only when a trusted completeness manifest says the source is complete.
- Zero revenue yields a valid gross profit but undefined gross-margin percentage.
- Negative cost lines remain valid for AWS credits/refunds; negative recognized revenue is accepted only for explicit adjustment/refund ledger lines. Negative hours and negative labour rates are rejected.
- Labour cost uses approved hours × hourly rate; draft/submitted worklogs make the component incomplete, rejected worklogs are excluded.
- Cost corrections and shared-cost allocations are append-only with source references, actor, reason/method and version evidence.
- No LLM participates in arithmetic.

## A3 — Customer profitability service

`ProfitabilityService` returns customer-period:
- contract value (normalized monthly recurring contract value),
- recognized revenue (monthly/quarterly/annual recurring revenue, prorated by inclusive service dates, plus one-time/usage/T&M/hybrid-variable revenue ledger lines),
- direct and allocated AWS cost,
- cloud cost, approved labour cost and other direct delivery cost,
- total direct costs / cost-to-serve,
- gross profit and gross-margin percentage,
- completeness, missing components, allocation methods and source IDs,
- calculation version and immutable input fingerprint.

One-time and variable revenue are read from the canonical revenue ledger and are never inferred from recurring contract fields. Unallocated/shared costs remain excluded and mark the relevant component incomplete until allocated. Cross-currency costs also mark the relevant component incomplete; they are never combined.

A trusted operator/admin submits four explicit completeness flags to `POST /v1/customers/{customerId}/profitability/{period}`. The service persists the calculation and manifest as append-only evidence. `trend()` calculates up to 24 unique periods chronologically.

## Persistence interface changes

- Repository protocol now supports tenant-scoped `list`.
- In-memory repository supports deterministic list operations for tests.
- DynamoDB list operations query only the tenant partition and entity prefix, follow pagination and cap the returned record count.
- Account connection records use `TENANT#<tenant>/AWS_ACCOUNT#<account>` keys and cannot be read across tenants.
- Cost corrections, allocation records and calculation evidence use existing canonical cost/evidence entities and existing transaction/idempotency semantics.

## Explicit Phase A limitations / follow-on gates

- The completeness manifest is currently asserted by an authenticated operator/admin and recorded in evidence. A dedicated period-close workflow with source reconciliation is a future enhancement.
- Manual/weighted allocation inputs are supplied by an authorized tenant admin. Usage/revenue weight calculation and source-data validation should be connected to upstream usage/revenue evidence before automating those weights.
- Shared-cost allocation materializes customer rows but does not mutate or close the original shared source record.
- Account connection rotation/offboarding requires a separate audited workflow.
- Tenant-scoped DynamoDB entity listings are paginated and fail closed above 5,000 records rather than silently truncating. This is a v1 safety ceiling, not a high-volume query design; a period-keyed access pattern/GSI and load testing are required before large tenants exceed it.
- Cross-account role trust, live Cost Explorer responses, S3 cache IAM and deployed API behavior remain unverified until the owner approves the AWS preflight.
