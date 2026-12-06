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

The API template requires an exact HTTPS `AllowedOrigin`, which is the CloudFront hostname output by the frontend infrastructure stack. Therefore, create the frontend infrastructure shell before preparing the API change set. The frontend publishing workflow is a separate later step; it must not be run until the API and Cognito outputs exist.

1. Run CI, SAM validation/build and cfn-lint.
2. Configure GitHub OIDC trust for this repository and the protected environment subject; no long-lived AWS access keys.
3. Prepare, inspect and execute the monthly budget-notification stack using the owner's approved USD threshold and email. Budget notifications are not a hard spending cap.
4. Prepare, inspect and execute the private artifact bucket stack; record its output bucket name.
5. Prepare, inspect and execute the frontend infrastructure shell from `template-frontend.yaml`; record its bucket name, CloudFront distribution ID and HTTPS domain name.
6. Dispatch the API prepare workflow with the artifact bucket, exact CloudFront HTTPS hostname, approved Bedrock model ID and exact invocation ARN. This creates a change set but does not execute it.
7. Review every API change-set action for replacements, deletions, IAM permissions, public access and cost impact. Execute only through the separate manual workflow after protected-environment approval and typed confirmation.
8. Publish frontend assets with `deploy-frontend.yml` using the API URL, Cognito User Pool ID and app-client ID outputs. Verify CloudFront, private S3 denial, HTTPS, cache headers, authentication and API connectivity.
9. Run the non-production acceptance, isolation, monitoring, backup/restore and rollback checks before promoting the same reviewed commit to staging or production.

Do not run `deploy-frontend.yml` to publish assets before the API stack exists. The CloudFront distribution itself must exist earlier so its hostname can be supplied to the API stack.

See `docs/deployment/phase-f-infrastructure-and-cicd.md` for the full runbook and IAM trust requirements.
