# Synthetic demo data (always labelled SYNTHETIC)

**Status:** specification only; generator and ground-truth dataset are not yet implemented.

Generate 10 customers × 6 months from the canonical v1 model. Use the example entities in `schemas/examples/canonical-v1.example.json` and validate every generated entity against `schemas/canonical-v1.schema.json`. The generator path is planned as `scripts/generate_synthetic.py`; ground truth is planned as `data/synthetic/ground_truth.json`.

Required record families: customers, contracts, recognized revenue ledger lines (fixed recurring plus variable/one-time where applicable), signed cost lines (including shared/unallocated cost), approved and pending labour, tickets, SLA policies, SLA measurements and evidence records. All records must share tenant-local references and preserve source provenance. Every UI, report and demo output must visibly say **SYNTHETIC**.

Planted scenarios:
1. AWS spend rises, revenue flat
2. Fixed-price customer burns excess engineering hours
3. Ticket volume spike
4. Repeated incidents hide delivery cost
5. AI workload raises cost to serve
6. Shared infra mis-allocated
7. Healthy revenue, shrinking margin
8. Cloud + labour push account below zero margin

Agent evaluation: run the agent on each planted scenario; score whether findings match ground truth and cite valid evidence. Report honestly, including failures. The generator must be seeded and deterministic, and scenario truth must be independent of agent output.
