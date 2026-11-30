# Authenticated API and CSV ingestion deployment contract

**Status:** implemented in code and infrastructure template; not deployed.  
**Template:** `infra/template-api.yaml`  
**Lambda:** `backend/marginguard/api/handler.py`  
**Route:** `POST /v1/imports/{entityType}`

## Security model

1. API Gateway HTTP API JWT authorizer verifies the Cognito JWT signature against the user-pool issuer JWKS, issuer, expiry and app-client audience/client ID before invoking Lambda.
2. The Lambda requires `token_use=access`, a subject (`sub`) and an allowlisted `client_id`. ID tokens are rejected.
3. The subject is resolved against membership records in the DynamoDB table. The only accepted membership item shape is:
   - `PK = USER#{cognito_sub}`
   - `SK = TENANT#{tenant_id}`
   - `tenant_id = {tenant_id}`
   - `status = ACTIVE`
   - `role = tenant_admin` or `operator` for CSV import privileges
   - optional `created_at` attribute.

Memberships with viewer/read-only or unknown roles cannot use the import route, even if their status is ACTIVE.
4. If a user has exactly one active membership, it is selected automatically. If the user has multiple active memberships, they must send `X-Tenant-ID`; that value is only a selector and is accepted only if the subject already has an active membership for it. It never creates or grants access.
5. The tenant identifier passed to the importer and all persistence calls comes only from the membership resolver.
6. Every upload is throttled with an atomic per-tenant fixed-window DynamoDB counter. Default is 10 requests/minute. API Gateway additionally throttles the stage at 5 requests/second with burst 10.
7. No self-registration, public bucket access, client-side field mappings, arbitrary tenant selection, or browser-provided AWS credentials are supported.

## HTTP contract

Request:
- `Authorization: Bearer <Cognito access token>`
- `Content-Type: text/csv`
- `X-Import-Profile: <server-configured profile id>`
- Optional `X-Tenant-ID: <tenant id>` only to select among memberships already granted to the authenticated subject.
- Raw UTF-8 CSV body; base64 encoding is accepted when the API Gateway event marks it as encoded.
- Maximum upload is 1,000,000 bytes; importer limits a batch to 33 data rows.

The path entity must match the entity configured by the named import profile. The client cannot supply source system, source ID column, currency allowlist or field mapping.

Responses:
- `200`: accepted, including inserted and duplicate counts.
- `400`: malformed request or unknown profile.
- `401`: absent/invalid/non-access/unapproved-client token.
- `403`: no active membership or tenant selector not authorized.
- `409`: source identity/content conflict.
- `415`: unsupported content type.
- `422`: CSV/schema/domain validation rejection.
- `429`: per-tenant request quota exceeded.
- `503`: membership, quota or persistence dependency unavailable; safe to retry after checking batch status/source idempotency.
- `500`: unexpected internal failure; response does not disclose implementation details.

No raw CSV content or credentials are logged. Structured logs include request ID, pseudonymous Cognito subject, tenant, entity, batch ID, file hash, status and row counts.

## Server-side import profiles

The server-approved profiles are packaged in `backend/marginguard/data/import-profiles.json`. Eight canonical CSV v1 profiles are provided, one for each entity type. These profiles are trusted code/configuration, not request input. To adapt a profile to a PSA/CRM export, update the source header keys and source system in that file, review the mapping change, and redeploy the Lambda package. Do not pass mappings in an HTTP request or place large mapping JSON in Lambda environment variables (the aggregate environment limit is 4 KB). Example:

```json
{
  "crm-customers": {
    "entity_type": "customer",
    "source_system": "crm",
    "source_id_column": "source_id",
    "field_mapping": {
      "customer_code": "customer_code",
      "legal_name": "legal_name",
      "display_name": "display_name",
      "status": "status",
      "billing_currency": "billing_currency",
      "timezone": "timezone"
    },
    "supported_currencies": ["INR"]
  }
}
```

Create one profile per approved source/export shape. The `field_mapping` keys are exact CSV headers and values are canonical schema property names. Do not map server-generated envelope fields. Validate every profile against the canonical schema before deployment. Import dependencies in this order: customer → contract → SLA policy → cost/labour/ticket → SLA measurement/evidence. A cost/labour/ticket CSV may only reference records already imported in the same tenant.

## Tenant membership provisioning

Membership provisioning is intentionally an operator action, not a public API. First create/invite the Cognito user with the administrative Cognito workflow, then obtain the user's immutable `sub` claim from the user-pool record. An authorized operator creates the membership item with a conditional put; do not use email address as the principal key.

Example (replace all placeholders; execute only after the owner approves AWS deployment and confirms account/region/cost):

```bash
aws dynamodb put-item \
  --table-name "$DATA_TABLE_NAME" \
  --condition-expression "attribute_not_exists(PK) AND attribute_not_exists(SK)" \
  --item '{
    "PK":{"S":"USER#<COGNITO_SUB>"},
    "SK":{"S":"TENANT#<TENANT_ID>"},
    "tenant_id":{"S":"<TENANT_ID>"},
    "status":{"S":"ACTIVE"},
    "role":{"S":"tenant_admin"}
  }'
```

To suspend access, update the membership's `status` to `SUSPENDED`; do not delete audit-relevant membership history. The API has no endpoint for granting memberships. A future control-plane workflow must require administrator authorization and write an audit record.

## Infrastructure in `infra/template-api.yaml`

The SAM template defines:
- Cognito User Pool with admin-only user creation, email recovery, strong passwords and optional TOTP MFA.
- Public-client Cognito app client (no client secret) using SRP and refresh tokens.
- API Gateway HTTP API JWT authorizer and a single authenticated CSV import route.
- DynamoDB on-demand table with encryption, point-in-time recovery and TTL for rate counters.
- Private S3 bucket with Block Public Access, bucket-owner enforced ownership, SSE-S3, versioning, lifecycle expiry and TLS-only bucket policy.
- Lambda Python 3.12 ARM64 function with explicit DynamoDB and S3 write permissions, 512 MB memory and 30-second timeout.
- CloudWatch log group retention.
- Retain policies on the data table and upload bucket to reduce accidental deletion risk.

The Lambda role has no DynamoDB Scan, DeleteItem, S3 GetObject, Cognito admin, IAM, Bedrock, Cost Explorer or infrastructure mutation permissions. The API does not perform cloud account actions.

## Deployment preflight and cost gates

This work does not deploy or create any AWS resource. Before a future deployment:
1. Owner explicitly authorizes the deployment and confirms AWS account, account plan, region and maximum out-of-pocket spend.
2. Run SAM validation/build and CloudFormation lint/guard in CI or an approved isolated build environment; review all change sets before execution.
3. Set the exact frontend HTTPS origin; the template rejects non-HTTPS origins.
4. Review the import profile JSON and run schema parity tests.
5. Confirm the API Gateway JWT authorizer supports the deployed Cognito access-token claims and validate with an integration test.
6. Create a Cognito user, obtain its `sub`, then provision one membership with an operator-controlled conditional put.
7. Configure AWS Budgets and billing alarms where available. Budgets are alerts, not hard spend caps. Keep the per-tenant request quota and API Gateway throttles enabled.
8. Estimate DynamoDB on-demand/PITR, S3 storage/versioning, Lambda, API Gateway, Cognito and CloudWatch charges against expected and stress usage. No zero-cost claim is made.

The current template has a fixed default API Gateway throttle and a per-tenant quota parameter. It is a deployment candidate, not evidence of successful deployment. No AWS credentials, account metadata or resource APIs are queried as part of this repository work.
