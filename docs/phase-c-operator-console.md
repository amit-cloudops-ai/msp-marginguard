# Phase C — Operator console

Status: complete and merged in PR #10 to `main` (merge commit `e608aaefe2100e4afd8e36bd90e55042fa4aa45a`). AWS deployment remains a separate owner-approved release gate.

## Goal and requirements

Deliver the authenticated operator experience for the Phase A financial platform and Phase B intelligence engine. This directly supports FR-09 (executive overview and customer drilldown), and provides usable operator workflows for FR-01–FR-08 without moving financial calculations or tenant authorization into the browser.

## Architecture

- Static-first Astro application in `frontend/`, built to `frontend/dist`.
- Tailwind CSS v4 through the Vite plugin; bespoke CSS establishes a light enterprise visual system.
- Cognito public app client authenticates users; access tokens are sent to API Gateway.
- The backend continues to resolve the tenant and role from the Cognito subject. The optional `X-Tenant-Id` header selects among existing active memberships; it is never trusted as authorization.
- Browser financial values are display-only. The Python Decimal engine remains authoritative.
- Strands investigations are explicitly requested, read-only and evidence-grounded. Recovery scenarios do not write ledger data. Approvals persist through the append-only ActionCentre.
- No AWS credentials, Bedrock keys or customer external IDs are stored in source control.

## API contract additions

- `GET /v1/customers`: tenant-scoped safe projection for the operator directory. Only ID, customer code, display name, status, currency and timezone are returned.
- `GET /v1/customers/{customerId}/findings/{period}`: tenant-scoped read of already persisted findings.
- `GET /v1/recommendations/{actionId}/audit`: existing backend audit read route registered in SAM so API Gateway can invoke it.

The existing audit handler was already present in Phase B; this phase registers its missing API Gateway event. All routes remain behind the Cognito JWT authorizer.

## Workflows

| Area | Operator capability | Source of truth |
|---|---|---|
| Overview | Portfolio counts, linked AWS accounts, pending actions | Tenant-scoped API |
| Customers | Browse customers; calculate a period after explicitly asserting source completeness | Python profitability engine |
| Imports | Upload canonical CSV for all nine supported entity types | Existing validated ingestion pipeline |
| AWS | Verify read-only account role and run one-account, max-90-day sync | Cost Explorer adapter |
| Intelligence | Run deterministic findings; request read-only investigation | Phase B detector and Strands boundary |
| Simulator | Model supported recovery levers on complete financial baseline | Decimal simulator |
| Action centre | Create recommendation, approve/reject with reason, inspect audit history | ActionCentre and append-only records |

## Financial integrity

Completeness controls default to false. Missing components are shown as incomplete and never silently converted to zero. Currency is taken from the customer record and values are formatted only after the API returns them. No aggregation across currencies occurs in the browser.

## Build and verification

Run `cd frontend && npm install && npm test && npm run build`. Python and SAM validation remain `make test`, `make lint`, and `make infra-lint`. CI runs Python checks and a separate Node frontend build/test job.

## Release boundaries

A passing CI build is not a deployment. Cognito pool, app client, API Gateway URL, region, Bedrock model and AWS account preflight are still required. No AWS resources are created, modified or deployed by Phase C code changes. The owner must explicitly approve the deployment session.
