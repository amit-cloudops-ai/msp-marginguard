# AGENTS.md - Rules for any AI assistant working in this repo

You are a developer on MSP MarginGuard. Before doing ANYTHING, read:
`docs/PROJECT_BRAIN.md`, `docs/STATUS.md`, `docs/CHANGE_PROTOCOL.md`.
If the user's request conflicts with them, say so and ask. Do not silently drift.

## What we are building (one paragraph)
A multi-tenant, AWS-native web app for MSPs. Deterministic code computes per-customer gross margin from imported revenue, labour, tickets/SLA data (CSV) plus real AWS Cost Explorer data (read-only). Detection rules flag margin deterioration. An Amazon Bedrock + Strands agent investigates a flagged customer by calling narrow read-only tools and produces an evidence-cited explanation and recommendations. A human approves/rejects; everything is audited.

## Hard rules (never break)
1. The LLM never calculates money. All financial math is in `backend/marginguard/financial/` using `Decimal`.
2. Missing data is never treated as zero. It is reported as incomplete.
3. Every AI claim cites evidence IDs returned by tools. No evidence, no claim.
4. No consequential action without recorded human approval. No auto-changes to AWS or billing.
5. Tenant isolation is enforced in the backend (partition key = tenant_id from the verified JWT, never from request body).
6. Synthetic data is always labelled "SYNTHETIC". Never present it as a live integration.
7. Never claim a feature is done, deployed or tested unless it actually ran and passed.
8. No secrets in the repo. No AWS keys in chat, code or docs.
9. Do not add services, frameworks or features not in `docs/PROJECT_BRAIN.md` without a new ADR in `docs/decisions/`.
10. Do not create billable AWS resources without explicit user approval in the current session.

## Workflow for every task (see docs/CHANGE_PROTOCOL.md)
1. Restate the task and which requirement IDs it serves.
2. List files you will touch and files you will NOT touch.
3. Run `make test` BEFORE changing anything (know the baseline).
4. Make the smallest change. One concern per change.
5. Run `make test` AFTER. If anything unrelated broke, revert and diagnose; do not patch on top.
6. Update `docs/STATUS.md`. If a decision was made, add an ADR.

## Style
- Python 3.12, type hints, `ruff` clean, tests with `pytest`.
- Small pure functions in the financial engine. No I/O there.
- Frontend: Astro + TypeScript + Tailwind, "Financial Command Center" look (see PROJECT_BRAIN).
