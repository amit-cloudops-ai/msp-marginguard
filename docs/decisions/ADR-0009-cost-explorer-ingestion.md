# ADR-0009: Read-only AWS Cost Explorer ingestion

- **Status:** Accepted
- **Date:** 30 Nov 2026

## Context

AWS spend is a core direct-cost input for MSP margin intelligence. It must enter the same canonical cost ledger as CSV-imported costs without allowing AWS account IDs to become customer identities or mixing incompatible cost bases.

## Decision

Implement a read-only Cost Explorer adapter using `GetCostAndUsage`, daily `UnblendedCost`, and group-by dimensions `LINKED_ACCOUNT` + `SERVICE`. Use an explicit trusted tenant-linked-account allowlist, strict date/currency/amount validation, pagination, bounded retries and request/result ceilings. Normalize each daily account/service/currency line into the canonical cost schema. All such lines begin unallocated; only a later, explicit allocation workflow may attribute them to a customer.

Use a six-hour tenant-scoped cache. S3 is the production cache adapter; the in-memory cache is test/development only. Exact source re-imports are idempotent. Changed source data raises a conflict and is never overwritten without an audited correction/reversal workflow.

## Consequences

- v1 does not allocate AWS account spend to customers and therefore cannot include it in customer gross margin until an allocation is configured.
- v1 uses one declared cost basis, `UnblendedCost`; switching basis requires a versioned migration.
- Current-period estimates are preserved as metadata.
- The API route, trusted tenant account-connection workflow, IAM expansion, recurring schedule and audited correction ledger are separate release gates.
- No AWS resources are created by this adapter, and live validation remains behind the owner's deployment gate.
