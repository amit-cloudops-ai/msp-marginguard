# MSP MarginGuard

**Know your margins. Protect your revenue.**

AI-powered profitability intelligence for AWS managed service providers (MSPs). It connects AWS costs, engineering effort and service contracts to detect customer margin risk, explain the causes with evidence, simulate recovery, and record human-approved decisions.

- Hackathon: AWS MSP AI Hackathon 2026 (Devpost), Track 1: Run Your MSP Better
- Deadline: 12 Dec 2026, 1:30 AM IST
- Owner: Amit (amit-cloudops-ai)

## Read this first (humans and AI assistants)

1. `AGENTS.md` - rules every AI assistant must follow in this repo
2. `docs/PROJECT_BRAIN.md` - what we are building and why (single source of truth)
3. `docs/STATUS.md` - what is done, in progress, blocked
4. `docs/CHANGE_PROTOCOL.md` - how to change code without breaking other things

Setup of GitHub + ChatGPT: `docs/GITHUB_AND_CHATGPT_SETUP.md`

## Quick start

```bash
make setup      # create venv, install deps
make test       # run all tests (financial engine fixtures included)
make lint
make infra-lint  # lint SAM/CloudFormation template
```

## Authenticated ingestion API

The authenticated API foundation provides CSV imports plus tenant AWS account linking, account sync status, read-only Cost Explorer synchronization, audited cost corrections, shared-cost allocations and customer-period profitability calculations. Tenant access is resolved from server-side Cognito membership. See `docs/data/phase-a-backend-platform.md`, `docs/security/aws-cost-explorer-cross-account-role.md` and `docs/deployment/api-ingestion-deployment.md`. Infrastructure is defined but has not been deployed.

## AWS Cost Explorer integration

A read-only daily `UnblendedCost` adapter is wired to authenticated cross-account role connections and a bounded sync endpoint. AWS spend is never guessed onto a customer: operators explicitly allocate shared/unallocated spend. Revised source lines are handled through append-only reversal/replacement evidence. The integration has not been live-tested or deployed because the AWS gate remains closed. See `docs/data/cost-explorer-integration.md` and `docs/data/phase-a-backend-platform.md`.


## Operator console (Phase C)

The static-first Astro operator console lives in `frontend/`. It provides Cognito sign-in, tenant-scoped customer drilldown, canonical CSV imports, AWS account connection/sync, deterministic findings, read-only investigations, recovery simulations and the human approval/audit centre. The visual system is intentionally light: warm off-white surfaces, graphite typography and restrained emerald accents, with readable mobile layouts.

```bash
cd frontend
cp .env.example .env
# Set PUBLIC_API_BASE_URL, PUBLIC_COGNITO_USER_POOL_ID and PUBLIC_COGNITO_CLIENT_ID.
npm install --legacy-peer-deps
npm test
npm run dev
```

Production build: `npm run build` (Astro type check + static output in `frontend/dist`). Full frontend setup and release boundaries are documented in `frontend/README.md` and `docs/phase-c-operator-console.md`.

The frontend does not perform financial arithmetic, grant tenant membership, create customer AWS roles, or deploy AWS resources. Completeness is explicitly asserted by an operator and enforced by the backend. Live Cognito/API configuration and AWS deployment remain behind the approved release gate.

## Synthetic data and end-to-end demo (Phase D)

The deterministic Phase D generator creates ten fictional customers across six months, validates every record against the canonical v1 schema, and emits independent financial ground truth plus a SHA-256 manifest. Eight planted scenarios cover AWS cost, labour, tickets, incidents, SLA breaches, AI inference, unallocated shared spend and negative margin.

    make synthetic
    make synthetic-demo

The offline demo runs profitability, detection, read-only evidence evaluation, deterministic recovery simulation and human approval/audit using the existing backend services. Every output is labelled SYNTHETIC; no AWS resources or live integrations are touched. The real Strands/Bedrock evaluation harness is available as an explicit opt-in command and requires separate owner approval because model invocations may incur charges. See docs/phase-d-synthetic-demo.md.

## Status honesty

Nothing here is claimed as "implemented" unless `docs/STATUS.md` says so and a test proves it. Market and competitor claims in `docs/research/` are **unverified until sources are logged**.
