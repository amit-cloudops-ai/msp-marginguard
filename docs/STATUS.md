# STATUS (update at the end of every work session)

Last updated: 30 Nov 2026

## Done
- [x] Repo scaffold, project brain, architecture/requirements docs and CI workflow
- [x] Hackathon registration completed; APN affiliation/entrant authorisation confirmed by owner
- [x] Repository and dependency audit completed for the current tracked foundation; findings recorded in `docs/audits/repository-dependency-audit.md`
- [x] Financial engine v1 validation and rounding contract implemented; CI lint and all 41 unit tests passed on the audit branch
- [x] Canonical v1 schemas defined for customer, contract, cost, labour, ticket, SLA policy/measurement and evidence; synthetic examples and schema-validation tests added

## In progress
- [ ] Implement CSV ingestion adapters and tenant-scoped persistence against the canonical schemas

## Blocked / gated
- [ ] AWS account plan, billing state, credits, service quotas and selected-region/model access: verify only during the approved deployment preflight
- [ ] User's maximum out-of-pocket spend beyond any AWS credits: awaiting confirmation
- [ ] Exact Bedrock model/region selection: follow ADR-0006 evaluation process
- [ ] Deployment: prohibited until the complete application, tests, security controls, IaC and cost plan are ready and owner explicitly approves

## Not started / not verified
- Frontend, API, auth, tenant persistence, CSV ingestion, Cost Explorer adapter, detection, agent, simulator, audit/action centre and infrastructure-as-code.
- Synthetic-data generator and ground-truth fixtures.
- No AWS resources have been created and no deployment has been attempted.
