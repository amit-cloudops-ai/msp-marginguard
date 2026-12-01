# MarginGuard operator console

Astro static frontend for the Phase A/B authenticated API. The interface uses a light, accessible financial workspace: warm off-white canvas, white surfaces, graphite typography and restrained emerald accents. The default type scale is 14–38px for primary interface content; dense table metadata remains readable on mobile through horizontal scrolling.

## Local development

Requirements: Node.js 22+ and npm.

```bash
cd frontend
cp .env.example .env
# Set the three PUBLIC_* values from the approved API/Cognito deployment outputs.
npm install --legacy-peer-deps
npm test
npm run dev
```

The app is static-first. Astro generates the login and operator shell; the authenticated operator interactions are a small TypeScript client. No server-side credentials or AWS SDK credentials are placed in the browser.

## Build

```bash
npm install
npm test
npm run build
npm run preview
```

The build runs `astro check` before the static production build. Output is written to `frontend/dist`.

## Required build-time configuration

| Variable | Meaning |
|---|---|
| `PUBLIC_API_BASE_URL` | API Gateway HTTP API base URL |
| `PUBLIC_COGNITO_USER_POOL_ID` | Cognito user pool ID |
| `PUBLIC_COGNITO_CLIENT_ID` | Public Cognito app client ID |

These are public identifiers, not secrets. Never add AWS access keys, Cognito client secrets, Bedrock credentials or external IDs to build variables, source control or browser storage.

## Authentication and tenant context

The app uses the public Cognito app client and SRP authentication. It supports new-password challenges and software-token/SMS MFA prompts. The API access token is sent as a bearer token. The backend remains authoritative for membership, role and tenant access.

If an operator has exactly one eligible membership, the backend resolves it. If the operator has multiple memberships, the app asks for the tenant ID supplied by their administrator and sends it in `X-Tenant-Id`; the API validates it against the authenticated subject's active membership. The browser cannot grant itself tenant access.

## Implemented operator workflows

- Executive overview with customer, AWS connection and pending recommendation counts.
- Tenant-scoped customer directory and on-demand profitability calculation with explicit completeness assertions.
- Canonical CSV import profiles for customer, contract, revenue, cost, labour, ticket, SLA policy, SLA measurement and evidence.
- Read-only AWS account connection verification and bounded Cost Explorer sync.
- Deterministic deterioration detection and evidence-grounded Strands investigation.
- Deterministic recovery what-if simulation against a complete financial baseline.
- Recommendation creation, approve/reject decision capture and audit-history inspection.

## Financial and security behaviour

- Missing financial components are never rendered as zero. Completeness checkboxes default to false and require an operator assertion.
- Financial values come from the backend Decimal engine; the browser only formats returned values.
- The AI investigation is read-only. The simulator is what-if only. Recommendation decisions are human actions recorded by the backend.
- CSV uploads are limited to 1 MB in the client and server. The backend validates the whole batch.
- AWS account connections accept the customer role ARN and external ID only for verification; the API assumes the exact read-only role name. The app never receives AWS credentials.
- All API requests use no-store caching and tenant context is validated server-side.

## Known deployment prerequisites and limitations

- Cognito user pool and API Gateway must already be deployed through the approved SAM release process. No deployment is performed by this repository change.
- An operator's tenant membership must be provisioned by an administrator; there is deliberately no public tenant signup or membership-grant endpoint.
- Customer records are provisioned through the validated customer CSV import. Customer editing/deletion and membership provisioning are not implemented in v1; use a controlled out-of-band administrative process before importing customer data.
- A connected AWS role must already exist in the customer account with the trust policy documented in `docs/security/aws-cost-explorer-cross-account-role.md`.
- Live Bedrock inference and model evaluation remain deployment gates from ADR-0005/0006.
- The UI does not invent synthetic financial metrics or display seeded/demo numbers.
- Password reset initiation and self-service MFA enrolment are not provided; organisation administrators manage account recovery and MFA enrolment.
