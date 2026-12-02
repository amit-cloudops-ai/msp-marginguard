# Phase D — Deterministic synthetic data and end-to-end demonstration

**Implementation status:** implemented and CI-verified on the Phase D feature branch. Live Bedrock evaluation remains gated.  
**Data classification:** every generated record and every report derived from it is **SYNTHETIC**.

## Scope

Phase D turns the canonical v1 data model and the Phase A–C services into a repeatable demonstration fixture. It does not connect to AWS, call Cost Explorer, create AWS resources, or make live customer claims.

The generator creates ten fictional MSP customers and six closed monthly periods (2026-06 through 2026-11). It emits canonical record envelopes for:

- Customers and fixed-price managed-service contracts.
- Monthly recognized usage revenue ledger lines alongside recurring contract revenue.
- Customer-attributed AWS service costs, including a synthetic AI inference cost line.
- Direct software costs.
- Approved engineering/support labour and an intentionally pending timesheet.
- Tickets with priority, category, effort and lifecycle timestamps.
- SLA policies and monthly measurements, including planted breaches.
- Import-batch evidence with deterministic source provenance.
- A tenant-level unallocated shared AWS cost in the final month.

All money and quantities are decimal strings. Each record is validated against its corresponding definition in schemas/canonical-v1.schema.json before it can be written.

## Determinism and provenance

scripts/generate_synthetic.py uses a seeded pseudo-random generator. A fixed seed produces byte-identical records.jsonl, ground_truth.json and manifest.json outputs. IDs, source IDs, timestamps and tenant references are stable. The manifest contains record counts and SHA-256 digests for the data and ground-truth files.

The ground truth is computed independently in the generator from the declared fixture inputs; it is not copied from the profitability engine, detector or agent response. The financial contract is:

    recognized revenue = monthly contract recurring revenue + recognized revenue ledger lines
    labour cost = approved hours × hourly rate
    gross profit = revenue − AWS direct cost − approved labour cost − other direct cost

An unresolved shared cost or submitted timesheet is never treated as zero. The final month is intentionally incomplete because shared infrastructure remains unallocated; customer 10 also has a submitted, unapproved timesheet. The ground truth records those missing components explicitly.

## Planted scenarios

| ID | Customer | Scenario | Target period |
|---|---|---|---|
| S01 | cust-01 | AWS spend rises while recurring revenue stays flat | 2026-11 |
| S02 | cust-02 | Fixed-price account burns excess engineering hours | 2026-11 |
| S03 | cust-03 | Ticket volume spikes | 2026-11 |
| S04 | cust-04 | Repeated incidents increase delivery effort and breach SLAs | 2026-11 |
| S05 | cust-05 | AI inference workload raises cloud cost to serve | 2026-11 |
| S06 | cust-06 | Shared infrastructure remains unallocated | 2026-11 |
| S07 | cust-07 | Healthy revenue with shrinking gross margin | 2026-10 |
| S08 | cust-08 | Cloud and labour costs push the account below zero margin | 2026-10 |

S07 is the offline end-to-end demonstration path because its target period remains complete and includes both AWS and labour deterioration. S08 supplies a known negative-margin fixture. S06 proves that shared spend is not silently allocated. The final-month incomplete states are intentional and asserted by tests.

## Generate the dataset

From the repository root:

    make setup
    make synthetic

Or call the generator directly:

    python scripts/generate_synthetic.py --seed 20261202 --output-dir data/synthetic

Outputs:

- data/synthetic/records.jsonl — one JSON envelope per canonical record, containing label=SYNTHETIC, entity_type and record.
- data/synthetic/ground_truth.json — scenario catalogue and independently computed customer-period financial expectations.
- data/synthetic/manifest.json — counts, seed and content hashes.

Generated output is ignored by Git and can be recreated from the committed generator.

## Run the offline product demonstration

    make synthetic-demo

The runner loads the generated records into the existing tenant-scoped in-memory repository and exercises the existing product modules:

1. Customer-period profitability calculation and comparison with independent ground truth.
2. Deterministic deterioration detection and expected-rule coverage.
3. Read-only investigation tools and schema/evidence evaluation using a clearly labelled deterministic reference explanation.
4. Decimal recovery simulation.
5. Recommendation creation, explicit synthetic human approval and append-only audit events.

The reference explanation is **not** a Bedrock response. The output explicitly reports that live Bedrock evaluation was not run. The offline demonstration has no external side effects.

## Live Strands/Bedrock evaluation harness

scripts/evaluate_synthetic_agent.py is the opt-in evaluator for all eight planted scenarios. It calls the existing bounded read-only Strands investigator and scores schema validity, evidence-ID validity and expected detector-rule coverage. It reports each scenario separately and preserves failures.

A Bedrock invocation may incur charges. The evaluator refuses to run unless --allow-bedrock is explicitly supplied. Do not run it until the owner has approved the model, region and spend under the existing deployment gate:

    PYTHONPATH=backend python scripts/evaluate_synthetic_agent.py \
      --model-id YOUR_APPROVED_MODEL_ID \
      --region YOUR_APPROVED_REGION \
      --allow-bedrock

No live Bedrock call or AWS account interaction is part of Phase D CI. Model quality, latency, token usage and inference cost remain unverified until this separately approved evaluation is executed. A synthetic pass is not proof of accuracy on real MSP data.

## Verification

Phase D CI passed: Ruff over backend/ and scripts/, cfn-lint, all 192 Python tests, schema validation through generation, and the complete offline demonstration. The acceptance tests cover deterministic output, all required entity families, all eight planted detector scenarios, independent financial fixtures, negative margin, incomplete data semantics, human approval and audit history.

No AWS resource creation, deployment or Cost Explorer call is permitted by this phase.
