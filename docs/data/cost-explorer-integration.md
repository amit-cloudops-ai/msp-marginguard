# AWS Cost Explorer integration v1

**Status:** implemented as a tested read-only adapter and synchronization service; not deployed or live-tested against an AWS account.

## Scope and operating contract

The adapter calls only Cost Explorer `GetCostAndUsage`. It does not create resources, change billing settings, write tags, modify budgets, or perform remediation. The SDK client is pinned to the Cost Explorer API endpoint region `us-east-1`; the tenant's AWS account(s) are supplied as an explicit allowlist from trusted server-side configuration.

- Metric: `UnblendedCost` only. Do not combine it with amortized, net, blended, billed or contracted cost. A future cost-basis migration requires a separate versioned data contract and recalculation.
- Granularity: daily. The canonical reporting month is derived from the returned day.
- Grouping: `LINKED_ACCOUNT` + `SERVICE` (Cost Explorer permits at most two group-by dimensions).
- Date range: start inclusive, end exclusive. The adapter supports up to 400 days, but the synchronous API is deliberately capped at 90 days, one page and 300 records per invocation.
- Currency: only configured supported currencies (default INR, USD, EUR, GBP); no FX conversion. Unsupported currencies fail closed.
- Negative values are preserved and categorized as credits. No absolute-value conversion or silent removal.
- AWS account-level costs remain `unallocated` with `customer_id=null`. There is no account-to-customer inference. Customer margin calculations must exclude these lines until an explicit allocation workflow exists.
- Service category is a deterministic best-effort mapping. Unknown services use `other_direct`, not a guessed compute category.
- Estimated daily periods are retained in `source_estimated`; callers should surface this status in reports.

## Data identity and correction behavior

Each source line is identified by the date, linked account, service, currency and metric. The ID is stable across retries. Exact re-imports are no-ops; changed provider values are handled through the tenant-admin correction route `POST /v1/costs/{costId}/corrections`, which appends a reversal, replacement and evidence rather than overwriting financial history. The Phase A implementation record (PR #8) states that correction-aware resync recognizes the latest correction and that subsequent provider revisions require a new correction. Shared-cost allocations are also append-only and correction-aware.

Cost Explorer data can be revised after initial retrieval, including for prior periods. A changed line must not be silently overwritten or assigned a new source identity. The sync path should return a conflict requiring an audited correction; after applying the correction, an operator can force a resync and reallocate any replacement cost line when necessary. This correction path is implemented in the merged Phase A work, but remains unverified against live AWS responses until Phase H. This is a known release gate, not a hidden limitation.

The sync writes in idempotent batches of at most 33 records to respect the existing DynamoDB transaction adapter. If a later batch fails, earlier batches remain committed; retrying the unchanged source response safely reports those rows as duplicates and writes the remainder. The response reports inserted/duplicate counts.

## Caching and API cost control

The service uses a tenant-scoped cache key over tenant, date range, sorted linked-account allowlist and metric. Default TTL is six hours. The production cache adapter stores JSON in the existing private S3 bucket under:

`tenants/<tenant_id>/cost-explorer-cache/<sha256>.json`

Objects use SSE-S3. Cache reads and writes are tenant-prefixed; a missing object is a cache miss, while other S3 errors fail closed. `InMemoryCostCache` is only for tests/single-process development. `S3CostCache` is the production adapter. Do not use an in-memory cache in a multi-instance Lambda deployment.

A normal cache miss makes one or more paginated Cost Explorer API calls; retries are configured through botocore standard retry mode (four maximum attempts), 3-second connect timeout and 20-second read timeout. Safety ceilings are 100 pages, 10,000 normalized records and 400 days. The Cost Explorer request itself is read-only.

## Authenticated API wiring

- `PUT /v1/aws/accounts/{accountId}` links a dedicated role; tenant_admin only.
- `GET /v1/aws/accounts` exposes status without exposing external IDs.
- `POST /v1/aws/cost-sync` syncs one linked account per request; operator/tenant_admin. The API limits the date range to 90 days and one Cost Explorer page to bound synchronous execution and request spend.
- `POST /v1/costs/{costId}/corrections` provides append-only audited corrections.
- `POST /v1/costs/{costId}/allocations` materializes explicit customer allocations for shared or unallocated costs.

## Required tenant configuration and IAM

The calling service must resolve these values from authenticated server-side tenant configuration, never from model output or an untrusted request body:

- Tenant ID from the existing Cognito membership resolver.
- One or more 12-digit linked AWS account IDs explicitly connected to that tenant.
- The Cost Explorer client created with the application role's credentials.
- Existing private S3 bucket name for the cache.

The minimum Cost Explorer action is `ce:GetCostAndUsage` on `Resource: "*"` (the API does not provide useful per-account resource scoping for this action). Keep the linked-account filter in application code and verify every returned account against the configured allowlist. Do not grant `ce:*`, Cost Explorer write actions, CUR/Glue/Athena access, or Organizations read permissions for this adapter.

The S3 cache role needs `s3:GetObject` and `s3:PutObject` only on `arn:aws:s3:::<existing-private-bucket>/tenants/*/cost-explorer-cache/*`. Do not grant bucket listing or public access. The current merged API template includes the scoped S3 cache permissions and exact-name cross-account `sts:AssumeRole` permission. Phase A/PR #8 and the API template register the account-link and sync routes. These permissions and the customer-side external-ID trust contract have passed repository-level review/CI only; they have not been evaluated against a live AWS account.

## Explicit exclusions

- No CUR 2.0, Data Exports, Athena, resource-level cost data, resource ARN mapping, tags or Cost Categories.
- No account-to-customer allocation, shared-cost distribution or FX conversion.
- No automatic correction of revised Cost Explorer values; changes require an explicit tenant-admin correction workflow.
- No scheduled/event-driven sync; synchronization is explicitly requested by an authenticated operator/admin.
- Account linking and sync workflows are present in the backend and operator console; customer-side role creation remains an administrator-managed step.
- No live AWS validation, credential check, account preflight or deployment.

## Verification

Unit tests use a fake Cost Explorer client and fake S3 client. They cover request shape, exclusive date bounds, pagination, allowlist enforcement, decimal/currency validation, negative credits, deterministic categories, canonical schema validation, tenant-scoped caching, cache expiry, forced refresh conflicts, request ceilings, partial batch retry/idempotency, SDK endpoint and retry configuration, and S3 encryption/key boundaries. CI is the execution environment; no local AWS or AWS account calls are part of this work package.

## Official API references

- [GetCostAndUsage API](https://docs.aws.amazon.com/aws-cost-management/latest/APIReference/API_GetCostAndUsage.html) — metrics, group-by limits, filters, pagination, date semantics.
- [Cost Explorer pricing](https://aws.amazon.com/aws-cost-management/aws-cost-explorer/pricing/) — API request pricing; verify current rates before deployment.


For customer-side cross-account role creation, exact trust and permission policies, API request bodies and security boundaries, see `docs/security/aws-cost-explorer-cross-account-role.md` and ADR-0010.
