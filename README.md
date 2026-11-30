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

The current API foundation provides `POST /v1/imports/{entityType}` behind a Cognito JWT authorizer. It resolves tenant access from server-side membership records, accepts only server-managed import profiles, and writes through the tenant-scoped DynamoDB/S3 adapters. See `docs/deployment/api-ingestion-deployment.md`. Infrastructure is defined but has not been deployed.

## AWS Cost Explorer integration

A read-only daily `UnblendedCost` adapter, canonical normalization, bounded pagination/retries, tenant-scoped six-hour caching (S3 production adapter), and unit tests are implemented. AWS account spend remains unallocated until an explicit customer mapping/allocation policy exists. The integration library is not yet exposed through an API route and has not been live-tested or deployed. See `docs/data/cost-explorer-integration.md`.

## Status honesty

Nothing here is claimed as "implemented" unless `docs/STATUS.md` says so and a test proves it. Market and competitor claims in `docs/research/` are **unverified until sources are logged**.
