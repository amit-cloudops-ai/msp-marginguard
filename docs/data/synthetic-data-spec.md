# Synthetic demo data (always labelled SYNTHETIC)

**Status:** deterministic generator, canonical records, independent ground truth and offline end-to-end demonstration are implemented. The live Strands/Bedrock evaluation harness is implemented but has not been executed; model invocation remains behind the separately approved AWS/model gate.

## Dataset contract

Generate 10 fictional MSP customers × 6 monthly periods (2026-06 through 2026-11) from the canonical v1 model. The generator is scripts/generate_synthetic.py. It validates every canonical record against schemas/canonical-v1.schema.json before writing.

Generated outputs are created in data/synthetic/:

- records.jsonl — labelled SYNTHETIC envelopes containing entity_type and canonical record.
- ground_truth.json — independent customer-period financial expectations and the eight planted scenarios.
- manifest.json — seed, entity counts and SHA-256 digests.

Required record families are present: customers, contracts, recognized revenue ledger lines, customer-attributed and unallocated cost lines, approved and pending labour, tickets, SLA policies, SLA measurements and evidence records. Records share the demo tenant, stable tenant-local references and deterministic source provenance. Money and quantities are decimal strings. The AWS account ID and AWS service data are fictional labels, not Cost Explorer output.

A fixed seed produces byte-identical outputs. The ground truth is calculated from the declared fixture inputs independently of ProfitabilityService, MarginDeteriorationDetector and agent output.

## Planted scenarios

1. S01 — AWS spend rises while recurring revenue stays flat.
2. S02 — Fixed-price customer burns excess engineering hours.
3. S03 — Ticket volume spike.
4. S04 — Repeated incidents increase delivery effort and breach SLAs.
5. S05 — AI inference workload raises cost to serve.
6. S06 — Shared infrastructure remains unallocated; customer attribution is deliberately withheld.
7. S07 — Healthy revenue with shrinking gross margin.
8. S08 — Cloud and labour costs push the account below zero margin.

S07 is the offline end-to-end demonstration path because its target period is complete and contains both AWS and labour deterioration. S08 is the known negative-margin fixture. The final period contains unresolved shared spend; customer 10 also has an unapproved submitted timesheet. Those customer-period results must remain incomplete, not be treated as zero.

## Run the offline demonstration

    make synthetic
    make synthetic-demo

The offline runner exercises the existing tenant-scoped repository, profitability service, deterministic detector, read-only investigation tools, evidence/output-schema evaluation, recovery simulator and human approval/audit workflow. It prints SYNTHETIC at the top level and explicitly states that its reference explanation is not a Bedrock inference. CI runs this path without AWS access.

## Evaluate the actual Strands/Bedrock agent

The opt-in evaluator scripts/evaluate_synthetic_agent.py runs all eight scenarios through the existing bounded read-only Strands investigator. It validates the structured output and cited evidence, compares reported rule IDs with scenario ground truth, and reports precision, recall and F1 per scenario. Failures are retained in the report.

Bedrock calls may incur charges. The command requires explicit --allow-bedrock and owner approval of the model, region and spend:

    PYTHONPATH=backend python scripts/evaluate_synthetic_agent.py \
      --model-id YOUR_APPROVED_MODEL_ID \
      --region YOUR_APPROVED_REGION \
      --allow-bedrock

This live evaluation has not been run. Model quality, latency, token usage and inference cost therefore remain unverified. The offline synthetic CI pass does not claim real-world model accuracy.
