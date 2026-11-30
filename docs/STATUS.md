# STATUS (update at the end of every work session)

Last updated: 30 Nov 2026

## Done
- [x] Repo scaffold, project brain, architecture/requirements docs and CI workflow
- [x] Hackathon registration completed; APN affiliation/entrant authorisation confirmed by owner
- [x] Repository and dependency audit completed for the current tracked foundation; findings recorded in `docs/audits/repository-dependency-audit.md`
- [x] Financial engine v1 validation and rounding contract implemented; CI lint and all 41 unit tests passed on the audit branch
- [x] Canonical v1 schemas defined for customer, contract, cost, labour, ticket, SLA policy/measurement and evidence; synthetic examples and schema-validation tests added

## In progress
- [x] CSV ingestion adapters and tenant-scoped repository adapters implemented; merged PR #5; CI passed Ruff and all 76 tests
- [x] Cognito-authenticated HTTP API, role-gated server-side tenant membership, per-tenant request quota, packaged import profiles, Lambda integration and SAM infrastructure template implemented; PR #6 CI passed Ruff, cfn-lint and all 98 tests
- [x] Read-only AWS Cost Explorer adapter, canonical cost normalization, bounded pagination/retries, tenant-scoped S3 cache, and synchronization service implemented; PR #7 merged; CI passed Ruff, cfn-lint and all 120 tests
- [ ] Expose Cost Explorer sync through an authenticated API route after designing trusted tenant AWS-account connection records, least-privilege IAM, rate limits and audited cost-correction handling

## Blocked / gated
- [ ] AWS account plan, billing state, credits, service quotas and selected-region/model access: verify only during the approved deployment preflight
- [ ] User's maximum out-of-pocket spend beyond any AWS credits: awaiting confirmation
- [ ] Exact Bedrock model/region selection: follow ADR-0006 evaluation process
- [ ] Deployment: prohibited until the complete application, tests, security controls, IaC and cost plan are ready and owner explicitly approves

## Not started / not verified
- Frontend login/upload experience, tenant administration workflow, margin-risk detection, investigation agent, simulator, action centre and full product infrastructure remain unimplemented. The API and persistence adapters are implemented as deployment candidates but are not deployed.
- Synthetic-data generator and ground-truth fixtures.
- No AWS resources have been created and no deployment has been attempted.
