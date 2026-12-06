# STATUS (update at the end of every work session)

Last updated: 6 Dec 2026

## Current release position

- [x] Phases A–F implementation merged to `main`.
- [x] Phase F post-merge backend/infrastructure, frontend, security and dependency-lock workflows passed on the recorded main commit.
- [x] Phase G repository-side readiness audit merged to `main` via PR #17 (`355826979fcb8050f428e9b1941f39af3cc880cb`); latest PR CI and security checks passed. Live AWS preflight and owner-side configuration remain open gates; report: `docs/deployment/phase-g-aws-deployment-readiness.md`.
- [ ] AWS resource deployment — not started; remains a separate owner-approved Phase H activity.
- [ ] No AWS account has been accessed and no AWS resources have been created or modified by this project session.

## Phase G audit findings (6 Dec 2026)

- [x] Audited main commit `0b32b0cb4bdb4f38401318f295c4767f5856fd81`, deployment workflows, SAM/CloudFormation templates, Phase F runbook, ADR-0005, security matrix and Cost Explorer documentation; repository audit merged in PR #17 at `355826979fcb8050f428e9b1941f39af3cc880cb`.
- [x] Recorded verified CI evidence and the boundary between CI validation and live AWS verification.
- [x] G-01 implementation: Added `.github/workflows/aws-read-only-preflight.yml` for OIDC caller/account match, region opt-in, Bedrock model/profile catalog visibility and service-quota catalog checks. [ ] Execution remains blocked until the owner configures `AWS_PREFLIGHT_ROLE_ARN` and protected GitHub Environment.
- [x] G-02: Corrected the Phase F deployment runbook and `infra/README.md` order: budget guardrail → artifact bucket → frontend infrastructure shell → API stack → frontend asset publication. The CloudFront hostname is now obtained before supplying the API's exact HTTPS AllowedOrigin.
- [ ] G-03: Owner must verify AWS account plan, billing state, credits and maximum monthly out-of-pocket spend; the workflow only inventories quota catalogs and cannot verify billing entitlements.
- [ ] G-04: Select and approve a Bedrock model/inference profile, exact ARN, region and data-routing implications.
- [ ] G-05: Configure and verify protected GitHub Environments, production reviewer, main branch ruleset, OIDC provider and separate backend/frontend deployment roles.
- [x] G-06: Reconciled stale Cost Explorer integration documentation with the merged Phase A correction-aware integration and API wiring. Live AWS behavior remains unverified.
- [ ] G-07/G-08: Live Cognito, tenant provisioning, cross-account STS/Cost Explorer, Bedrock, S3/DynamoDB IAM, alarms, PITR restore, S3 version recovery and rollback tests remain deployment acceptance work.
- [ ] G-09: Document controlled operator process for membership provisioning and AWS account connection rotation/offboarding; these are not self-service v1 capabilities.
- [ ] G-10: Custom domain/DNS/ACM is optional and deferred; use CloudFront hostname for initial deployment validation.

## Existing product status

Phases A–F remain as recorded below. Their implementation and CI status are not reopened by Phase G. AWS account operations, live model evaluation and production deployment remain unverified.

## Phase G exit gate

Phase G is not complete until repository-side findings are closed, the preflight is executed and evidenced, AWS/GitHub owner-side prerequisites are verified, and the cost ceiling is approved. Phase H begins only after explicit approval to create the first AWS stack.

## Done
- [x] Repo scaffold, project brain, architecture/requirements docs and CI workflow
- [x] Hackathon registration completed; APN affiliation/entrant authorisation confirmed by owner
- [x] Repository and dependency audit completed for the current tracked foundation; findings recorded in `docs/audits/repository-dependency-audit.md`
- [x] Financial engine v1 validation and rounding contract implemented; CI lint and all 41 unit tests passed on the audit branch
- [x] Canonical v1 schemas defined for customer, contract, recognized revenue, cost, labour, ticket, SLA policy/measurement and evidence; synthetic examples and schema-validation tests added

## In progress
- [x] Phase B (B1–B4) merged in PR #9: deterministic detection, bounded Strands/Bedrock agent boundary, Decimal recovery simulator and append-only human action/audit API
- [x] CSV ingestion adapters and tenant-scoped repository adapters implemented; merged PR #5; CI passed Ruff and all 76 tests
- [x] Cognito-authenticated HTTP API, role-gated server-side tenant membership, per-tenant request quota, packaged import profiles, Lambda integration and SAM infrastructure template implemented; PR #6 CI passed Ruff, cfn-lint and all 98 tests
- [x] Read-only AWS Cost Explorer adapter, canonical cost normalization, bounded pagination/retries, tenant-scoped S3 cache, and synchronization service implemented; PR #7 merged; CI passed Ruff, cfn-lint and all 120 tests
- [x] A1 implementation: authenticated tenant AWS role linking, account status, one-account Cost Explorer sync route, scoped IAM, append-only correction/reversal ledger, shared-cost allocation API and correction-aware resync
- [x] A2 implementation: calculation version 2, 34-digit Decimal context, currency allowlist, stable input fingerprints, explicit completeness and append-only financial correction/allocation evidence
- [x] A3 implementation: tenant-scoped profitability aggregation, contract revenue normalization/proration, approved labour, AWS/direct/allocated costs, completeness, trends and persisted calculation evidence
- [x] Phase A PR #8 merged to main; Ruff, cfn-lint and 148 tests passed on the feature branch

## Blocked / gated
- [ ] AWS account plan, billing state, credits, service quotas and selected-region/model access: verify only during the approved deployment preflight
- [ ] User's maximum out-of-pocket spend beyond any AWS credits: awaiting confirmation
- [ ] Exact Bedrock model/region selection: follow ADR-0006 evaluation process
- [ ] Deployment: prohibited until the complete application, tests, security controls, IaC and cost plan are ready and owner explicitly approves

## Phase B status

**Phase B (B1/B2/B3/B4) is implemented and merged in PR #9.** Main commit: `8a4366e26b19808486edebd156570eb185ce53a2`. Post-merge GitHub Actions passed Ruff, cfn-lint and all 172 tests. The Strands SDK boundary is mocked in CI; live Bedrock inference/model evaluation, latency and cost measurements remain unverified until the approved AWS preflight. No AWS deployment has occurred.

## Phase A status

**Phase A (A1/A2/A3) implementation is complete and merged in PR #8.** No AWS account calls, local execution, resource creation or deployment have been performed. Cross-account role trust, live Cost Explorer responses and deployed API behavior remain unverified until the owner approves the later AWS preflight.

## Not started / not verified
- AWS deployment, tenant membership provisioning, customer editing/deletion and account connection rotation remain unimplemented or administrator-managed. Phase A/B backend APIs and the Phase C frontend are implemented as deployment candidates but are not deployed.
- Dedicated period-close/source reconciliation workflow remains a follow-on domain enhancement; v1 uses authenticated completeness assertions persisted with calculation evidence.
- Account connection rotation/offboarding workflow remains unimplemented.
- Live Strands/Bedrock evaluation across the eight synthetic scenarios; the harness is implemented but not executed because the AWS/model invocation gate remains closed.
- No AWS resources have been created and no deployment has been attempted.


## Phase C — Operator console

- [x] Light-theme Astro/TypeScript frontend scaffold with Tailwind CSS v4 and responsive layout
- [x] Cognito SRP sign-in, session validation, sign-out, new-password challenge and MFA prompts
- [x] Tenant context selection through a backend-validated `X-Tenant-Id` header; single-membership auto-resolution retained
- [x] Customer directory API with a safe tenant-scoped projection; customer profitability drilldown with explicit completeness assertions
- [x] CSV upload UI for all nine canonical import profiles
- [x] AWS account verification and bounded Cost Explorer sync workflows
- [x] Deterministic findings, read-only investigation, recovery simulation and recommendation approval/audit UI
- [x] Registered customer-list, findings-list and recommendation-audit GET routes in SAM
- [x] Frontend unit tests and dedicated GitHub Actions workflow
- [x] Python tests, Ruff, cfn-lint, frontend tests, Astro type check and production build passed on PR #10
- [x] Resolved the initial CI findings (npm dependency graph, login DOM nullability and exact customer collection route) and verified the final frontend/backend workflows
- [x] PR #10 merged to main; squash merge commit `e608aaefe2100e4afd8e36bd90e55042fa4aa45a`

Phase C is not deployed. Cognito/API outputs must be configured at build time after the separately approved AWS release gate. Customer editing/deletion, membership provisioning, password recovery initiation and MFA enrolment remain administrator-managed rather than self-service.


### Phase C verification record

- Frontend CI: passed on the final Phase C head; 4 unit tests passed, Astro reported 0 errors and 0 warnings, and the static production build completed.
- Backend CI: passed on the final Phase C head; Ruff passed, cfn-lint passed, and all 175 Python tests passed.
- PR: #10 merged to `main` using squash merge.
- Deployment: not performed. Cognito/API build values and AWS resource deployment remain gated by ADR-0005 and require the owner's explicit deployment approval.


## Phase D — deterministic synthetic data and end-to-end demonstration

- [x] Seeded generator for ten synthetic MSP customers across six closed monthly periods
- [x] Canonical record families: customers, contracts, revenue, AWS/direct costs, approved/pending labour, tickets, SLA policies/measurements and provenance evidence
- [x] Per-record canonical v1 JSON Schema validation before output
- [x] Deterministic JSONL dataset, independent ground truth and SHA-256 manifest
- [x] Eight planted scenarios with expected detector-rule coverage, including negative margin and unresolved shared spend
- [x] Offline end-to-end runner through profitability, detection, read-only evidence evaluation, recovery simulation and human approval/audit
- [x] Opt-in Strands/Bedrock evaluation harness for all eight scenarios; requires explicit approval before model invocation
- [x] CI coverage for generator, ground-truth fixtures, detector scenarios and offline end-to-end workflow
- [ ] Live Bedrock agent quality, latency, token and cost evaluation — intentionally not run under the current AWS restriction

Phase D is implemented and CI-verified on the feature branch. The successful GitHub Actions run completed Ruff, cfn-lint, all 192 Python tests, deterministic dataset generation and the offline end-to-end demonstration. The deterministic reference investigation in the offline demo is not a model response; only the separately approved Bedrock evaluator invokes the actual agent. Live Bedrock quality, latency, token and cost evaluation remains pending owner approval.


## Phase E — security and multi-tenant hardening

**Status: COMPLETE — application code, IaC hardening, security test matrix and automated CI merged in PR #12 and PR #13.**

| Control | Required evidence |
|---|---|
| Authentication | Missing, malformed, wrong-token-use and unapproved-client requests return 401 |
| Tenant membership | Inactive, unknown and cross-tenant selections fail closed; viewer membership is valid for read-only access |
| Role authorization | Viewer cannot import, calculate/persist, sync, investigate, simulate, recommend or decide; operator cannot perform tenant-admin-only account linking, financial correction or shared-cost allocation |
| Tenant data isolation | DynamoDB get/list/write keys use only the server-resolved tenant partition; cross-tenant references are rejected |
| S3 isolation | Raw uploads and Cost Explorer cache use tenant-prefixed keys; private bucket, encryption, versioning, public-access block and TLS-only policy are asserted in IaC |
| Input boundary | Upload size, content type/encoding, CSV syntax, duplicate/unknown columns, field lengths, canonical schema and tenant identity are validated |
| Error/log hygiene | API errors are generic for internal failures; logs contain request metadata and exception type, not exception text or uploaded content |
| Audit trail | Corrections, recommendations and decisions use append-only records with actor, reason/evidence and immutable IDs |
| Dependency and code scanning | CI runs Python dependency vulnerability audit, Bandit static security checks and secret scanning |
| Recovery controls | DynamoDB point-in-time recovery, S3 versioning and retention are configured; live restore exercise remains an AWS-gated release activity |

CSV formula injection is not currently an export attack surface: the product has no CSV export endpoint and the importer treats cells as inert strings. Any future CSV/spreadsheet export must neutralize cells beginning (after leading whitespace/control characters) with `=`, `+`, `-` or `@`, and test Excel/LibreOffice-compatible quoting. Do not claim export protection until an export feature exists.

A code-level security pass cannot prove deployed Cognito, S3, DynamoDB, IAM, backup restoration or AWS account controls. Those remain unverified until the separately approved AWS preflight. No AWS actions are part of Phase E implementation.

### Phase E change record

- Dedicated branch created from the Phase D main commit.
- Baseline source is the Phase D merged application; no local build or AWS command is run under the owner’s deployment restriction.
- Active viewer memberships resolve for read-only routes; CSV, cost, profitability and intelligence mutation routes enforce role checks, with account linking/corrections/shared-cost allocation tenant-admin-only.
- Application threat model documents trust boundaries, attack scenarios and residual risks in `docs/security/threat-model.md`.
- Raw S3 archive tests cover tenant-prefixed keys, server-side encryption and path-traversal rejection.
- Frontend Cognito tests cover missing users, expired/invalid sessions, SDK-refreshed sessions and refresh failures.


### Phase E — completion evidence

| Validation | Result |
|---|---|
| Backend lint | Ruff passed |
| Infrastructure lint | cfn-lint passed, including the least-privilege DynamoDB policy |
| Backend unit/security tests | 211 passed |
| Synthetic dataset generation | Passed |
| Offline synthetic end-to-end workflow | Passed |
| Dependency vulnerability audit | pip-audit passed |
| Python static analysis | Bandit passed |
| Secret scanning | Gitleaks passed |
| Frontend session tests | 8 frontend tests passed |
| Frontend type check/build | Astro check and production build passed |

**Merged implementation:** PR #12 (application security controls and test matrix), merge commit `bf37f09eeb47c5ee7ac8d3707c48748b3800a7bb`; PR #13 (DynamoDB least-privilege update permission), merge commit `3f08d971a2f25a490cb55f286994a4bcb978dfcf`.

**CI evidence:** Phase E final application commit `f562909f313fc655e2f16ba894fa815511a747eb` passed backend CI run [47022369341](https://github.com/amit-cloudops-ai/msp-marginguard/actions/runs/47022369341), security run [47022369409](https://github.com/amit-cloudops-ai/msp-marginguard/actions/runs/47022369409), and frontend run [47022369490](https://github.com/amit-cloudops-ai/msp-marginguard/actions/runs/47022369490). The IAM least-privilege follow-up head `726b506ecee6a587b7bd7b0bd239e4df04aff052` passed backend CI [47023121057](https://github.com/amit-cloudops-ai/msp-marginguard/actions/runs/47023121057) and security CI [47023120920](https://github.com/amit-cloudops-ai/msp-marginguard/actions/runs/47023120920).

**Explicitly not verified:** no AWS account was accessed or changed. Deployed Cognito configuration, live IAM evaluation, S3/DynamoDB runtime policies, Cost Explorer role assumption, backup restoration and disaster recovery remain release-gated for Phase H and require separate owner approval. This does not invalidate the completed repository-level Phase E work.


## Phase F — infrastructure and CI/CD hardening

**Status: COMPLETE — PR #15 merged to main as `a1b8a84c8a0c4c400146acd7d9b0c51e2b0fafda`; all post-merge workflows passed.** No AWS deployment or account operation has been performed.

### Delivered

- Separate CloudFormation templates for the API, private SAM deployment-artifact bucket, private CloudFront frontend hosting and owner-configured monthly budget notifications.
- Frontend bucket private by default, CloudFront Origin Access Control with SigV4, HTTPS-only viewer policy, security headers, clean Astro routes, short HTML caching and immutable fingerprinted asset caching.
- API environment parameterization, configurable API Gateway rate/burst throttles, tenant request quota and Lambda reserved concurrency.
- CloudWatch dashboard and alarms for Lambda errors/throttles/p95 duration, API 5xx and DynamoDB throttling; optional existing SNS topic for alarm actions.
- Monthly actual/forecast AWS Budget notifications with a required owner-supplied USD limit and alert email. Budget notifications are not a hard spending cap.
- Committed `uv.lock`, hash-pinned runtime `backend/requirements.txt` and `frontend/package-lock.json`; Python and frontend installs use locked dependencies.
- CI checks GitHub workflow syntax with actionlint, Ruff, cfn-lint for every infrastructure template, Python tests, deterministic synthetic data and offline E2E, SAM validation and ARM64 container build.
- Frontend CI runs `npm ci`, `npm audit --audit-level=high`, eight frontend tests, Astro type checking and production build.
- Security CI runs pip-audit, Bandit, npm audit and Gitleaks.
- Manual-only OIDC workflows: create artifact/frontend/budget stack change sets, prepare API change sets without executing them, execute reviewed change sets separately with typed confirmation, and deploy frontend assets separately with typed confirmation.
- Deployment and rollback runbook, OIDC trust requirements, GitHub Environment setup and branch protection requirements documented.

### Phase F verification evidence

| Validation | Result |
|---|---|
| GitHub Actions syntax (actionlint) | Passed |
| Ruff | Passed |
| cfn-lint (API, frontend, artifact and budget templates) | Passed |
| Python backend and infrastructure tests | 219 passed |
| Deterministic synthetic dataset generation | Passed |
| Offline synthetic end-to-end demonstration | Passed |
| SAM template validation | Passed |
| ARM64 Lambda package using QEMU and pinned SAM build image | Build succeeded |
| Frontend tests | 8 passed |
| Astro type check and static production build | Passed |
| npm high/critical vulnerability audit | Passed |
| pip-audit and Bandit | Passed |
| Gitleaks repository-history scan | Passed |
| Dependency lockfile workflow | Passed |

**Pull-request CI evidence:** [backend/infrastructure CI](https://github.com/amit-cloudops-ai/msp-marginguard/actions/runs/47029991370), [frontend CI](https://github.com/amit-cloudops-ai/msp-marginguard/actions/runs/47029991366), [security CI](https://github.com/amit-cloudops-ai/msp-marginguard/actions/runs/47029991510), [dependency lock CI](https://github.com/amit-cloudops-ai/msp-marginguard/actions/runs/47029991398).

**Post-merge main CI evidence:** [backend/infrastructure CI](https://github.com/amit-cloudops-ai/msp-marginguard/actions/runs/47030839683), [frontend CI](https://github.com/amit-cloudops-ai/msp-marginguard/actions/runs/47030839697), [security CI](https://github.com/amit-cloudops-ai/msp-marginguard/actions/runs/47030839674), [dependency lock CI](https://github.com/amit-cloudops-ai/msp-marginguard/actions/runs/47030839742). All four completed successfully.

**Implementation PR:** [#15 — Phase F infrastructure and CI/CD hardening](https://github.com/amit-cloudops-ai/msp-marginguard/pull/15).

### Owner-side gates still outstanding

- Configure the `main` branch ruleset and required status checks.
- Create protected GitHub Environments `aws-dev`, `aws-staging` and `aws-production`; require an independent production reviewer.
- Create environment-scoped AWS OIDC roles and restrict trust to this repository and the corresponding environment subject.
- Choose the target AWS region, owner-approved spend limit, budget alert email and optional SNS topic.
- Create the artifact bucket and other stacks only after explicit owner approval.
- Select a custom domain only if the owner supplies it and approves DNS/ACM setup.
- Live AWS policy evaluation, alarm delivery, budget subscription, backup restoration and rollback verification remain deployment/release gates.

**Boundary:** Phase F source code, infrastructure templates, deployment workflows and CI are implemented and verified. The deployment workflows have not been dispatched; no AWS credentials were assumed and no AWS resources were created or modified.


## AWS account-plan compatibility review (6 Dec 2026)

- [x] Compared the repository's Lambda, API Gateway, Cognito, DynamoDB, S3, CloudFront, CloudWatch, CloudFormation, Budgets, Cost Explorer, IAM, STS, Bedrock and Service Quotas dependencies against AWS's official new-experience Free account service list.
- [x] Confirmed these services are listed as available on that Free account plan; availability does not mean all usage is free.
- [x] Identified the Nova Lite + Mumbai incompatibility for a new-experience account that prohibits cross-Region features: Nova Lite is not In-Region in Mumbai and the APAC profile is cross-Region.
- [ ] Owner must identify whether the older and newer accounts use the new-experience Free plan or traditional/advanced AWS account experience.
- [ ] Select a Bedrock model/region combination that works In-Region under the chosen account experience and verify invocation entitlement.


## AWS Free Tier clarification and repo follow-up

- [x] Distinguished legacy Free Tier (accounts created before 15 July 2025) from the new Free/Paid account-plan experience.
- [x] Recorded that the new Free plan's core MarginGuard services are listed as available, but cross-Region features are unsupported on both new-experience Free and Paid plans.
- [x] Recorded AWS's FAQ warning that existing/previous AWS customers may be ineligible for the new Free plan and new-customer credits.
- [x] Addressed automated review finding: `infra/README.md` now matches the corrected artifact → frontend infrastructure shell → API → frontend asset publication order.


## PR #17 merge verification (6 Dec 2026)

- [x] PR #17 merged to `main`: https://github.com/amit-cloudops-ai/msp-marginguard/pull/17
- [x] Merged commit: `355826979fcb8050f428e9b1941f39af3cc880cb`
- [x] Latest PR-head CI: backend/infrastructure job passed, including workflow syntax, actionlint, lint, infrastructure lint, unit tests, offline E2E, SAM validation and ARM64 packaging.
- [x] Latest PR-head security: Python security, frontend dependency audit and secret scan passed.
- [x] Automated P2 review finding on deployment order was fixed in `infra/README.md` and the review thread resolved.
- [ ] Owner-side GitHub Environments, production reviewer, branch protection/ruleset and AWS OIDC trust remain unverified/configuration tasks.
- [ ] AWS read-only preflight has not been dispatched; no AWS account was accessed and no resources were created.
