# PROJECT BRAIN - MSP MarginGuard (single source of truth)

> If this file and a chat message disagree, this file wins until it is deliberately changed (and the change is logged in `docs/decisions/`).

## 1. Goal
Win a top place in the AWS MSP AI Hackathon (Track 1) with a **deployed, working, secure** product. Winning is the aim, not a promise. Judging criteria (equal weight): Technological Implementation, Design, Potential Impact, Innovation. Required: AWS AI service genuinely essential (Bedrock/Strands), public URL, private repo shared with testing@devpost.com and aws-msp@amazon.com, ~3 min public YouTube demo, architecture diagram, High Level Design doc, measurable outcomes.

## 2. Problem
MSPs see revenue, AWS bills, tickets and engineering hours in separate tools. They cannot easily answer: which customers are quietly losing money, why, and what to change. Hypothesis (to validate, not assume): an MSP-specific *investigation and decision* layer that connects these signals is valuable beyond a cost dashboard.

Competition exists (e.g. CloudZero-style cost attribution, PSA reporting in ConnectWise/Autotask). We do NOT claim uniqueness. Our differentiator is the explainable, evidence-cited investigation + recovery-decision workflow with human approval and audit. See `docs/research/RESEARCH_TODO.md`.

## 3. Scope (v1, 12 days)
IN:
- Customer profitability (revenue, AWS cost, labour cost, other direct cost -> gross profit, gross margin %)
- Data: real AWS Cost Explorer (read-only, one account) + validated CSV imports (contracts/revenue, timesheets, tickets, SLA)
- Deterministic deterioration detection (threshold + baseline comparison)
- ONE investigation agent (Strands + Bedrock) with narrow read-only tools
- Deterministic recovery simulator
- Recommendations with approval workflow + audit log
- Auth (Cognito), tenant isolation, deployed publicly

OUT (do not build): AI gateway/proxy, multi-agent swarms, AgentCore (unless ADR justifies cost), live PSA/RMM integrations, billing/contract auto-changes, multi-account Organizations, mobile app.

## 4. Locked decisions
| Area | Decision |
|---|---|
| Track | Track 1 |
| Backend | Python 3.12 on AWS Lambda behind API Gateway |
| Auth | Amazon Cognito (JWT; tenant_id claim) |
| Data | DynamoDB (single table, PK=TENANT#id) + S3 (uploads, reports) |
| AI | Amazon Bedrock + Strands Agents SDK, single agent with tools |
| IaC | AWS SAM (CloudFormation) |
| Frontend | Astro + TypeScript + Tailwind, hosted S3 + CloudFront |
| CI | GitHub Actions |
| Money | Python `Decimal`, deterministic, versioned calc |

## 5. Open decisions (need an ADR before building)
- Exact Bedrock model + region (check availability and cost first)
- Whether Cost Explorer ($0.01/request) is queried live or cached in DynamoDB (default: cache)
- Frontend hosting vs. serving from API for simplicity

## 6. Architecture in one picture
See `docs/architecture/architecture.md`. Principle: **deterministic services own the facts, the agent investigates the facts, a human authorizes actions.**

## 7. Visual direction (confirmed by user: confirm again before building UI)
"Financial Command Center": dark graphite, restrained emerald accent, precise charts, strong typography, dense but readable. No decorative charts, no gradient soup.

## 8. Honesty rules for the demo
Label synthetic data. Say which parts use real AWS data. Benchmarks must be reproducible from the repo. Targets (100% fixture accuracy, zero cross-tenant leaks) are targets until tests prove them.

## 9. Blockers outside code
- **Eligibility:** entrant must be authorised by an AWS Partner Network (APN) registered organisation. Owner must confirm F13 Technologies' APN status in writing before submitting. If not eligible, stop and re-plan.
- AWS $200 hackathon credits are not guaranteed. Budget assuming they may not arrive.
