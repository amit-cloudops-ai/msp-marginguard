# ADR-0007 Canonical tenant-scoped domain schemas

Status: Accepted  
Date: 2026-11-30

## Context

Customer profitability depends on joining commercial terms, cloud and vendor costs, approved engineering effort, tickets, SLA obligations/outcomes and evidence from different source systems. Provider-specific payloads cannot become the application's domain contract. Financial and agent outputs need consistent identity, currency, period, provenance, completeness and tenant boundaries.

## Decision

1. Define the canonical v1 structural contract in `schemas/canonical-v1.schema.json` using JSON Schema Draft 2020-12.
2. Define customer, contract, cost, labour, ticket, SLA policy, SLA measurement and evidence record types. SLA policy and measurement are separate records.
3. All records use a common versioned envelope with tenant ID, stable internal ID, created/updated timestamps and source provenance.
4. Represent monetary and quantity values as decimal strings at JSON boundaries. Parse to Python `Decimal`; never use JSON binary floating-point for money.
5. Treat source adapters as anti-corruption layers: CSV, Cost Explorer and future PSA/RMM/CRM data map into canonical records before business logic.
6. Enforce cross-record references, tenant equality, natural-key uniqueness, idempotency, currency registry, source completeness, approvals and allocation rules in domain/persistence services; JSON Schema alone cannot guarantee these.
7. Evidence is append-only and source-backed. Agent tools read evidence and deterministic outputs; the agent cannot mutate source facts.
8. Shared/unallocated cost is never silently attributed. Approved labour is the default recognised labour input. Unknown data remains unknown, not zero.
9. V1 has no FX conversion. Mixed currencies make the customer-period incomplete.
10. Schema changes are versioned and require migration/backward-compatibility tests. Never change the meaning of an existing v1 field in place.

## Consequences

- Canonical schema is provider-neutral and independently testable.
- Ingestion services must implement domain-level validation and reference resolution beyond structural JSON Schema validation.
- Additional development dependency `jsonschema` validates the Draft 2020-12 contract and synthetic examples in CI.
- The DynamoDB single-table key mapping in `docs/data/canonical-data-model.md` is logical guidance only; final keys and GSIs require access-pattern design before IaC.
- Multi-currency conversion, contact CRM/employee PII and automatic remediation remain out of scope.

## Alternatives considered

- Provider-specific persistence: rejected because it couples margin logic to vendor schemas and makes multiple adapters inconsistent.
- Python-only dataclasses: rejected as the sole contract because CSV fixtures, external adapters and schema tooling need a language-neutral boundary.
- One combined SLA object: rejected because policy terms and observed measurements have different lifecycle, cardinality and audit semantics.
