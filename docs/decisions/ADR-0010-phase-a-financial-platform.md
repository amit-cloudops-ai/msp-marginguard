# ADR-0010: Phase A financial ledger, cross-account AWS integration and profitability

- **Status:** Accepted
- **Date:** 30 Nov 2026

## Context

Phase A requires Cost Explorer ingestion, safe revisions/allocations, deterministic financial calculations and a customer-period profitability service. A Cost Explorer line is an AWS linked-account/service cost, not a customer identity. Financial inputs may be incomplete or revised after import.

## Decisions

1. Connect customer AWS accounts through a dedicated cross-account IAM role named `MarginGuardCostExplorerReadOnly`. Require an exact external ID, verify the assumed identity with STS, and grant only `ce:GetCostAndUsage` in the customer account. The application role can assume only that exact role name. No long-lived customer credentials are stored.
2. Persist account connection metadata in the tenant's KMS-encrypted DynamoDB partition. External IDs are not returned by APIs or written to logs. Account linking is tenant_admin-only; cost sync is operator/tenant_admin.
3. Bound synchronous sync to one account, 90 days, one Cost Explorer page, 300 records, two SDK attempts and short connection/read timeouts. Cache successful data for six hours in tenant-prefixed SSE-S3 objects.
4. Import daily `UnblendedCost` grouped by linked account and service. Never infer customer identity from AWS account ID. All account-level spend remains unallocated until an explicit allocation ledger is approved.
5. Correct changed financial source lines append-only: reverse the latest effective amount, append the replacement and write verified evidence atomically. Original source rows are never updated or deleted. A later provider revision requires another correction; the 409 response identifies the source cost and old/new values. After applying a correction, force-refresh the next sync to bypass the cached pre-correction result.
6. Materialize shared/unallocated cost allocations as customer cost rows with canonical customer allocation method `manual`, explicit allocation policy, version and source reference. Audit evidence stores the actor, method, weights and resulting shares. Manual shares must sum exactly to the source amount; weighted allocations reconcile the residual deterministically.
7. Add a canonical recognized revenue ledger for one-time, usage, time-and-materials, hybrid-variable and positive adjustment revenue. Fixed recurring revenue is recognized from contract terms; do not double count it as revenue ledger rows. Negative recognized revenue is accepted only for explicit adjustment/refund ledger lines; AWS credits/refunds remain signed negative cost lines.
8. Financial calculation version 2 uses a 34-digit Decimal context, a v1 currency allowlist (INR, USD, EUR, GBP), no FX conversion and a stable SHA-256 input fingerprint. Missing source components remain unknown until a trusted operator/admin asserts source completeness.
9. Customer profitability is a deterministic service. It combines recurring contract revenue, recognized revenue ledger lines, direct/allocated AWS costs, approved labour and other direct costs. The LLM is not involved in arithmetic. Calculation snapshots, corrections and allocations are append-only evidence.

## Consequences and limits

- One-time/variable revenue can now be represented without guessing it from contract recurring revenue.
- Account-level AWS costs cannot affect customer margin until an explicit allocation is materialized.
- Source completeness assertions are currently operator/admin attestations recorded with each calculation; automated period-close reconciliation is a follow-on.
- Usage/revenue allocation weights must come from trusted source data; the allocation service records the supplied weights but does not invent them.
- Account role rotation/offboarding is not exposed in v1; an audited workflow is required before production use.
- The synchronous API rejects ranges requiring pagination beyond its one-page budget. A future asynchronous worker is needed for larger ranges and recurring scheduled syncs.
- All live cross-account IAM, Cost Explorer, S3 and DynamoDB behavior remains unverified until the owner approves AWS preflight.
