# Agent tool contracts

All tools: read-only, tenant-scoped by the server, return `{data, evidence_ids[], period, as_of}`. Inputs validated against a schema; unknown fields rejected.

| Tool | Input | Returns |
|---|---|---|
| get_margin_summary | customer_id, period | revenue, costs, gross profit, margin %, completeness |
| get_cost_breakdown | customer_id, period | AWS cost by service, delta vs baseline |
| get_labour_hours | customer_id, period | hours by role, cost, delta vs baseline |
| get_ticket_stats | customer_id, period | volume, repeat tickets, avg handle time |
| get_sla_events | customer_id, period | breaches, near-misses |
| get_baseline | customer_id, metric, months | trailing average + std dev |

Agent must NOT: compute money, call AWS directly, run shell, write data, see other tenants, or treat uploaded text as instructions.
Output schema: `findings[{claim, evidence_ids, impact_estimate_from_tool, confidence(low|med|high), data_gaps[]}]`. The validator rejects any finding with unknown evidence IDs.
Prompt-injection defence: CSV text fields (ticket titles etc.) are passed as quoted data, never as instructions; output is schema-validated.
