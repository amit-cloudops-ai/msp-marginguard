# Customer AWS account role — MarginGuard Cost Explorer

This is a customer-account-side prerequisite for the authenticated cross-account integration. It is a manual IAM role in the customer's AWS account; MarginGuard does not create or modify this role.

## Role contract

- Exact role name: `MarginGuardCostExplorerReadOnly`
- Trust principal: the deployed MarginGuard API Lambda execution role ARN from the MSP's own AWS account.
- Trust condition: exact `sts:ExternalId` value supplied when connecting the account.
- Permissions: `ce:GetCostAndUsage` only, resource `*`.
- No write actions, no CUR/Athena, no Organizations access, no resource-level API access.
- The connected account ID in the role ARN must match the 12-digit account ID in the authenticated connection request.

## Customer role permissions policy

Attach this inline policy to the customer role:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "ReadCostAndUsageOnly",
      "Effect": "Allow",
      "Action": ["ce:GetCostAndUsage"],
      "Resource": "*"
    }
  ]
}
```

## Customer role trust policy

Replace `<MARGIN_GUARD_AWS_ACCOUNT_ID>`, `<MARGIN_GUARD_LAMBDA_EXECUTION_ROLE_NAME>`, and `<EXTERNAL_ID_FROM_CONNECTION_SETUP>` with the values from the MSP's deployment and the tenant administrator's secure setup process. Generate a unique external ID for each tenant/account pair using a cryptographically secure random generator (for example, Python `secrets.token_urlsafe(32)`); do not reuse one external ID across tenants.

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "AllowMarginGuardCostExplorerRead",
      "Effect": "Allow",
      "Principal": {
        "AWS": "arn:aws:iam::<MARGIN_GUARD_AWS_ACCOUNT_ID>:role/<MARGIN_GUARD_LAMBDA_EXECUTION_ROLE_NAME>"
      },
      "Action": "sts:AssumeRole",
      "Condition": {
        "StringEquals": {
          "sts:ExternalId": "<EXTERNAL_ID_FROM_CONNECTION_SETUP>"
        }
      }
    }
  ]
}
```

## Application connection sequence

1. A tenant administrator creates the dedicated customer role and its trust policy.
2. The tenant administrator calls `PUT /v1/aws/accounts/{accountId}` with only `role_arn` and `external_id`.
3. MarginGuard validates the role ARN/account ID and calls STS AssumeRole. It checks GetCallerIdentity to ensure the assumed role belongs to the configured account.
4. The connection record is stored under the authenticated tenant partition in the KMS-encrypted DynamoDB table. The external ID is not returned by account-list APIs or logged.
5. A tenant operator/admin calls `POST /v1/aws/cost-sync` for one account and an exclusive date range no longer than 90 days.
6. The Lambda assumes the customer role, calls Cost Explorer read-only, and stores normalized unallocated cost lines. Cache objects are tenant-prefixed and SSE-S3 encrypted.

Temporary STS credentials exist only in memory for the request and are never persisted.

## API contracts

- `PUT /v1/aws/accounts/{accountId}`: tenant_admin only; JSON body `role_arn`, `external_id`.
- `GET /v1/aws/accounts`: tenant-scoped connection and last-sync status only; external IDs are never returned.
- `POST /v1/aws/cost-sync`: operator or tenant_admin; body `account_id`, `start`, `end`, optional `force_refresh`; end is exclusive. If a sync returns 409, it includes cost_id, previous_amount and replacement_amount. Apply the tenant_admin correction using that stable source ID, then rerun the sync with force_refresh=true. If the original cost had already been allocated, the correction retires the old allocation from profitability; allocate the returned replacement_cost_id again before treating the customer's margin as complete.
- `POST /v1/costs/{costId}/corrections`: tenant_admin only; append-only reversal/replacement correction with reason and correction ID.
- `POST /v1/costs/{costId}/allocations`: tenant_admin only; append-only customer allocations and evidence.
- `POST /v1/customers/{customerId}/profitability/{period}`: operator or tenant_admin; body contains four explicit source-completeness booleans. The actor and manifest are persisted with calculation evidence.

## Operational boundaries

- Account connection verification makes an STS call only; it does not query Cost Explorer.
- Cost Explorer API requests occur only when a sync is explicitly invoked and cache is missed/forced.
- The endpoint syncs one account per invocation to bound Lambda duration and API cost.
- Account-role rotation/deletion endpoints are deliberately not present in v1. A separate audited rotation/offboarding workflow is required.
- The cross-account role is read-only. MarginGuard never changes customer AWS infrastructure or billing.
- Live role trust, IAM permissions and Cost Explorer access have not been tested because the project remains behind the owner's no-AWS gate.
