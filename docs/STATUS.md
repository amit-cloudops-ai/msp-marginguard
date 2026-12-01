# STATUS (update at the end of every work session)

Last updated: 1 Dec 2026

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
- Frontend login/upload experience, tenant administration workflow and full product infrastructure remain unimplemented. Phase A and Phase B backend APIs are implemented as deployment candidates but are not deployed.
- Dedicated period-close/source reconciliation workflow remains a follow-on domain enhancement; v1 uses authenticated completeness assertions persisted with calculation evidence.
- Account connection rotation/offboarding workflow remains unimplemented.
- Synthetic-data generator and ground-truth fixtures.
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
- [ ] Validate Python tests, Ruff, cfn-lint, frontend tests, Astro type check and production build on the Phase C pull request
- [ ] Resolve any CI findings and verify all Phase C workflows against the deployed API contract
- [ ] Merge Phase C after all required checks pass

Phase C is not deployed. Cognito/API outputs must be configured at build time after the separately approved AWS release gate. Customer editing/deletion, membership provisioning, password recovery initiation and MFA enrolment remain administrator-managed rather than self-service.
