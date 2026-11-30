# Synthetic demo data (always labelled SYNTHETIC)

10 customers x 6 months. Generator: `scripts/generate_synthetic.py` (seeded, reproducible; to be written). Ground truth in `data/synthetic/ground_truth.json`.

Planted scenarios:
1. AWS spend rises, revenue flat
2. Fixed-price customer burns excess engineering hours
3. Ticket volume spike
4. Repeated incidents hide delivery cost
5. AI workload raises cost to serve
6. Shared infra mis-allocated
7. Healthy revenue, shrinking margin
8. Cloud + labour push account below zero margin

Agent evaluation: run the agent on each planted scenario; score whether findings match ground truth and cite valid evidence. Report honestly, including failures.
