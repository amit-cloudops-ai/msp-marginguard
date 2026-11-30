# STATUS (update at the end of every work session)

Last updated: 30 Nov 2026

## Done
- [x] Repo scaffold, project brain, architecture/requirements docs and CI workflow
- [x] Hackathon registration completed; APN affiliation/entrant authorisation confirmed by owner
- [x] Repository and dependency audit completed for the current tracked foundation; findings recorded in `docs/audits/repository-dependency-audit.md`
- [x] Financial engine v1 validation and rounding contract implemented; CI lint and all 41 unit tests passed on the audit branch
- [x] Canonical v1 schemas defined for customer, contract, recognized revenue, cost, labour, ticket, SLA policy/measurement and evidence; synthetic examples and schema-validation tests added

## In progress
- [x] Phase B implementation: deterministic deterioration rules, Strands/Bedrock investigation boundary, recovery simulator and human action/audit API implemented on `feat/phase-b-intelligence-engine`; CI verification pending
- [x] CSV ingestion adapters and tenant-scoped repository adapters implemented; merged PR #5; CI passed Ruff and all 76 tests
- [x] Cognito-authenticated HTTP API, role-gated server-side tenant membership, per-tenant request quota, packaged import profiles, Lambda integration and SAM infrastructure template implemented; PR #6 CI passed Ruff, cfn-lint and all 98 tests
- [x] Read-only AWS Cost Explorer adapter, canonical cost normalization, bounded pagination/retries, tenant-scoped S3 cache, and synchronization service implemented; PR #7 merged; CI passed Ruff, cfn-lint and all 120 tests
- [x] A1 implementation: authenticated tenant AWS role linking, account status, one-account Cost Explorer sync route, scoped IAM, append-only correction/reversal ledger, shared-cost allocation API and correction-aware resync
- [x] A2 implementation: calculation version 2, 34-digit Decimal context, currency allowlist, stable input fingerprints, explicit completeness and append-only financial correction/allocation evidence
- [x] A3 implementation: tenant-scoped profitability aggregation, contract revenue normalization/proration, approved labour, AWS/direct/allocated costs, completeness, trends and persisted calculation evidence
- [x] Phase A PR #8 merged to main; Ruff passed, cfn-lint passed and all 148 tests passed on the feature branch. Post-merge main verification pending

## Blocked / gated
- [ ] AWS account plan, billing state, credits, service quotas and selected-region/model access: verify only during the approved deployment preflight
- [ ] User's maximum out-of-pocket spend beyond any AWS credits: awaiting confirmation
- [ ] Exact Bedrock model/region selection: follow ADR-0006 evaluation process
- [ ] Deployment: prohibited until the complete application, tests, security controls, IaC and cost plan are ready and owner explicitly approves

## Phase B status

Implementation branch: `feat/phase-b-intelligence-engine` (PR #9). Deterministic alerts, single-agent Strands/Bedrock boundary, Decimal recovery simulator, human approval/rejection and append-only audit endpoints are implemented. CI and code review remain in progress. No live Bedrock call or AWS deployment has occurred.

## Phase A status

**Phase A (A1/A2/A3) implementation is complete and merged in PR #8.** No AWS account calls, local execution, resource creation or deployment have been performed. Cross-account role trust, live Cost Explorer responses and deployed API behavior remain unverified until the owner approves the later AWS preflight.

## Not started / not verified
- Frontend login/upload experience, tenant administration workflow and full product infrastructure remain unimplemented. The Phase B API and persistence adapters are implemented as deployment candidates but are not deployed.
- Dedicated period-close/source reconciliation workflow remains a follow-on domain enhancement; v1 uses authenticated completeness assertions persisted with calculation evidence.
- Account connection rotation/offboarding workflow remains unimplemented.
- Synthetic-data generator and ground-truth fixtures.
- No AWS resources have been created and no deployment has been attempted.
