# AWS Cost Explorer integration v1

**Status:** implemented as a tested read-only adapter and synchronization service; not deployed or live-tested against an AWS account.

## Scope and operating contract

The adapter calls only Cost Explorer `GetCostAndUsage`. It does not create resources, change billing settings, write tags, modify budgets, or perform remediation. The SDK client is pinned to the Cost Explorer API endpoint region `us-east-1`; the tenant's AWS account(s) are supplied as an explicit allowlist from trusted server-side configuration.

- Metric: `UnblendedCost` only. Do not combine it with amortized, net, blended, billed or contracted cost. A future cost-basis migration requires a separate versioned data contract and recalculation.
- Granularity: daily. The canonical reporting month is derived from the returned day.
- Grouping: `LINKED_ACCOUNT` + `SERVICE` (Cost Explorer permits at most two group-by dimensions).
- Date range: start inclusive, end exclusive. The adapter supports up to 400 days, but the synchronous API is deliberately capped at 90 days, one page and 5,000 records per invocation.
- Currency: only configured supported currencies (default INR, USD, EUR, GBP); no FX conversion. Unsupported currencies fail closed.
- Negative values are preserved and categorized as credits. No absolute-value conversion or silent removal.
- AWS account-level costs remain `unallocated` with `customer_id=null`. There is no account-to-customer inference. Customer margin calculations must exclude these lines until an explicit allocation workflow exists.
- Service category is a deterministic best-effort mapping. Unknown services use `other_direct`, not a guessed compute category.
- Estimated daily periods are retained in `source_estimated`; callers should surface this status in reports.

## Data identity and correction behavior

Each source line is identified by the date, linked account, service, currency and metric. The ID is stable across retries. The repository's existing source-idempotency contract makes exact re-imports no-ops and rejects changed content rather than silently overwriting financial history. Tenant administrators correct a changed source through `POST /v1/costs/{costId}/corrections`, which atomically appends a reversal of the latest effective amount, a replacement and verified evidence. Subsequent syncs recognize the latest correction when its replacement matches the provider value. A further provider revision requires another correction.

Cost Explorer data can be revised after the initial retrieval, including for prior periods. Therefore a forced refresh that finds a changed line raises `CostExplorerSyncConflict`. This is intentional: **v1 does not yet implement an audited correction/reversal workflow**. Do not suppress the conflict or force a second source identity. Before enabling recurring production refreshes for mutable billing periods, implement a correction ledger (reversal + replacement linked to the original source record) and test its effect on margin calculations. This is a known release gate, not a hidden limitation.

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

The S3 cache role needs `s3:GetObject` and `s3:PutObject` only on `arn:aws:s3:::<existing-private-bucket>/tenants/*/cost-explorer-cache/*`. Do not grant bucket listing or public access. The current authenticated-import Lambda policy has not yet been expanded to these permissions because the sync route and trusted tenant AWS-account connection flow are not yet wired into the API. Add these permissions only in that integration PR, with the exact bucket ARN and reviewed tenant boundary.

## Explicit exclusions

- No CUR 2.0, Data Exports, Athena, resource-level cost data, resource ARN mapping, tags or Cost Categories.
- No account-to-customer allocation, shared-cost distribution or FX conversion.
- No automatic correction of revised Cost Explorer values.
- No schedule/event rule, API route or tenant account-connection UI yet.
- No live AWS validation, credential check, account preflight or deployment.

## Verification

Unit tests use a fake Cost Explorer client and fake S3 client. They cover request shape, exclusive date bounds, pagination, allowlist enforcement, decimal/currency validation, negative credits, deterministic categories, canonical schema validation, tenant-scoped caching, cache expiry, forced refresh conflicts, request ceilings, partial batch retry/idempotency, SDK endpoint and retry configuration, and S3 encryption/key boundaries. CI is the execution environment; no local AWS or AWS account calls are part of this work package.

## Official API references

- [GetCostAndUsage API](https://docs.aws.amazon.com/aws-cost-management/latest/APIReference/API_GetCostAndUsage.html) — metrics, group-by limits, filters, pagination, date semantics.
- [Cost Explorer pricing](https://aws.amazon.com/aws-cost-management/aws-cost-explorer/pricing/) — API request pricing; verify current rates before deployment.


For customer-side cross-account role creation, exact trust and permission policies, API request bodies and security boundaries, see `docs/security/aws-cost-explorer-cross-account-role.md` and ADR-0010.
