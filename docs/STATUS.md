# STATUS (update at the end of every work session)

Last updated: 2 Dec 2026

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
