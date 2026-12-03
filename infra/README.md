# Infrastructure templates

This directory contains deployment candidates. None of these templates has been deployed or validated against a live AWS account.

| Template | Purpose | Deployment boundary |
|---|---|---|
| `template-artifacts.yaml` | Private, versioned SAM packaging bucket with lifecycle expiry | Separate CloudFormation stack; create before preparing API change sets |
| `template-api.yaml` | Cognito, API Gateway, Lambda, DynamoDB, private upload/cache S3, alarms and dashboard | SAM change set; execute separately after owner approval |
| `template-frontend.yaml` | Private S3 origin, CloudFront OAC, HTTPS, clean URLs, security headers | Separate CloudFormation stack |
| `template-budget.yaml` | Account-level monthly AWS cost notifications | Separate stack; requires owner-approved USD limit and notification email |

## Frontend hosting

The frontend template uses a regular private S3 bucket origin and CloudFront Origin Access Control with SigV4 signing. It does not enable S3 website hosting or public bucket access. The CloudFront default hostname provides HTTPS without a custom certificate. A custom domain is intentionally not configured until the owner supplies the hostname, approves the DNS change and provides an ACM certificate in `us-east-1`; add it as a reviewed stack update rather than inventing domain settings.

The distribution uses the low-cost `PriceClass_100` edge footprint. HTML is cached briefly; fingerprinted `/_astro/*` assets are cached for one year. The deployment workflow applies matching cache-control metadata and invalidates the HTML entry points after upload.

## Environment isolation

Use separate stack names and separate GitHub Environments for `dev`, `staging` and `production`. Do not share a data table or upload bucket between environments. Production deployment environments should require reviewer approval and use a dedicated OIDC role. The stack name is the resource-name boundary; never point a production frontend at a development API.

## Cost controls

The API template sets per-tenant request quotas, API Gateway throttling and Lambda reserved concurrency. The dashboard and alarms expose Lambda errors/throttles/duration, API 5xx and DynamoDB throttling. Alarms can publish to an existing SNS topic through `AlarmTopicArn`.

The budget template creates actual and forecasted email notifications. AWS Budgets are alerts, not hard spending caps; they do not guarantee that spend stops at the configured amount. The USD limit is a required deployment input and must be selected by the owner after reviewing credits, account plan and maximum out-of-pocket spend.

## Safe deployment sequence

1. Run CI, SAM validation/build and cfn-lint.
2. Configure GitHub OIDC trust for this repository and the protected environment subject; no long-lived AWS access keys.
3. Create the private artifact bucket stack and execute its reviewed change set once; copy its output bucket name. 4. Dispatch the API prepare workflow with that existing bucket to package and create a CloudFormation change set without executing it.
5. Review the change set for replacements, deletions, IAM changes, public access and cost impact.
6. Execute only through the separate manual workflow after the production GitHub Environment approval and typed confirmation.
7. Deploy the frontend separately, then verify the CloudFront URL, private S3 denial, HTTPS, cache headers and Cognito/API connectivity.
8. Deploy the budget alert only after the owner approves its USD limit and email subscriber.

See `docs/deployment/phase-f-infrastructure-and-cicd.md` for the full runbook and IAM trust requirements.
