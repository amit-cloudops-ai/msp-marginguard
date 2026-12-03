# Phase F — Infrastructure and CI/CD hardening

**Status: COMPLETE at repository/IaC/CI level — PR #15 merged to main as `a1b8a84c8a0c4c400146acd7d9b0c51e2b0fafda`; all post-merge CI workflows passed. Owner-side GitHub/AWS configuration and live deployment remain explicitly gated. No AWS account has been accessed and no infrastructure has been deployed.

## Objectives and completion criteria

- Reproducible Python and frontend dependency resolution, with committed lockfiles.
- SAM validation and architecture-correct ARM64 Lambda packaging in CI, using QEMU emulation and a SAM build image pinned to the SAM CLI version.
- All CloudFormation templates linted on pull requests.
- Separate environment configuration and stack boundaries.
- Private S3 + CloudFront OAC frontend hosting, HTTPS-only viewer delivery and security headers.
- Operational dashboard and alarms for API/Lambda/data-store failure signals.
- Explicit API throttling, tenant quotas and Lambda concurrency limits.
- Optional account-level actual/forecast cost notifications with owner-provided threshold.
- Manual, OIDC-authenticated deployment preparation that creates but does not execute a change set.
- A separate protected, manually dispatched change-set execution workflow.
- A separate protected frontend deployment workflow.
- Documented rollback, retention, deployment and recovery procedures.

## Architecture and environment boundaries

The API, frontend, deployment-artifact and budget resources are separate stacks. Use distinct stack names and resources per environment. The API stack contains the tenant data table and source-upload bucket; both have retain policies, DynamoDB point-in-time recovery, S3 versioning and lifecycle controls. A separate private, versioned deployment-artifact bucket stores SAM packages; current objects expire after 90 days and noncurrent versions after 30 days. The frontend stack uses a separate private S3 bucket. CloudFront OAC signs requests to the S3 REST origin; the bucket policy grants read only to the intended distribution. The S3 bucket is not a public website endpoint.

CloudFront redirects viewer HTTP to HTTPS, applies HSTS, content-type, frame, referrer and permissions headers, and uses a short HTML cache plus a one-year cache for fingerprinted Astro assets. The baseline stack uses the CloudFront-managed certificate and hostname. A custom hostname is deliberately deferred until the owner supplies the domain, approves DNS and provides an ACM certificate in `us-east-1`.

## GitHub Actions and OIDC setup

Create GitHub Environments named `aws-dev`, `aws-staging` and `aws-production`. Configure required reviewers for production. Set the environment variable `AWS_DEPLOY_ROLE_ARN` to the ARN of a dedicated role for SAM/CloudFormation operations. For the frontend environment, set `AWS_FRONTEND_DEPLOY_ROLE_ARN` to a separate role scoped to the frontend bucket and CloudFront distribution. Do not create long-lived IAM user keys or put AWS credentials in repository secrets.

The IAM OIDC provider must trust `token.actions.githubusercontent.com`. Restrict the role trust policy to:
- Audience: `sts.amazonaws.com`.
- Subject: `repo:amit-cloudops-ai/msp-marginguard:environment:aws-dev` (or the exact staging/production environment subject for the corresponding role).

Do not trust all branches or all repositories. Separate deployment roles by environment. The backend role needs the SAM/CloudFormation deployment permissions for the named stack, Lambda/API Gateway/Cognito/DynamoDB/S3/CloudWatch resources and narrowly scoped `iam:PassRole` for the Lambda execution role. The frontend role should have only `s3:ListBucket`, `s3:PutObject`, `s3:DeleteObject` on the frontend bucket and `cloudfront:CreateInvalidation` on the named distribution. Review exact permissions against the generated change set before first use.

The repository workflows never run deployment on push or pull request. Create the private artifact bucket through its own reviewed change set first. `deploy-prepare.yml` then requires that existing bucket and uses `sam deploy --no-execute-changeset`; it uploads packages to the supplied bucket and creates a change set but does not execute the stack change or create a hidden managed bucket. `deploy-execute.yml` is a separate manual workflow, protected by the matching GitHub Environment, validates the selected change set and requires the typed value `EXECUTE`. `deploy-frontend.yml` is separately manual and requires `DEPLOY_FRONTEND`.

## Repository protection (owner configuration)

Before enabling production dispatches, configure a `main` branch ruleset in GitHub:
- Require pull requests; disallow force-push and branch deletion.
- Require the following status checks: `ci / backend-and-infrastructure`, `frontend-ci / frontend`, `security / python-security`, `security / frontend-dependency-audit` and `security / secret-scan`.
- Require branches to be up to date before merging and dismiss stale approvals after new commits.
- Restrict deployment workflows to the protected `main` branch (the workflows also enforce this in their job conditions).

Create the GitHub Environments `aws-dev`, `aws-staging` and `aws-production`. Restrict each environment to the `main` branch; require at least one independent reviewer for production. Add the environment-scoped role ARN variables described above. These are repository settings and AWS IAM trust policies, not values that a source-code commit can safely create or verify. Until an owner configures them, the deployment workflows intentionally fail closed.

## Change-set and rollback procedure

1. Review CI results and the exact commit SHA being released.
2. Prepare and review the artifact-bucket change set with `deploy-auxiliary-prepare.yml` (stack type `artifacts`), then execute it through the protected execution workflow. Save its bucket-name output.
3. Dispatch `deploy-prepare.yml` for one environment and one stack name.
4. Inspect the generated CloudFormation change set. Reject unexpected replacements/deletions, public S3 access, wildcard IAM, or unexplained spend.
5. Confirm the API stack outputs and parameter values; use a unique stack name for each environment.
6. Execute through `deploy-execute.yml` only after the protected environment approval and typed confirmation.
7. For rollback, stop subsequent frontend releases, inspect CloudFormation stack events, and use a reviewed rollback/change set. Retained DynamoDB and S3 resources are not deleted by stack removal. Do not manually delete or replace retained data stores as a rollback shortcut.
8. For a frontend rollback, restore the previous versioned objects from S3 or redeploy the previous successful artifact, then invalidate CloudFront paths.

CloudFormation change sets make the proposed stack changes reviewable; they do not replace backup/restore testing. The DynamoDB table is configured for point-in-time recovery and the S3 buckets are versioned, but live restore tests remain a deployment/release gate.

## Monitoring and cost management

The API stack emits a CloudWatch dashboard and alarms for Lambda errors, throttles and p95 duration, API Gateway 5xx responses and DynamoDB throttled requests. Set `AlarmTopicArn` to an existing SNS topic to enable alarm actions; without it, alarms remain visible in CloudWatch but do not send notifications.

The separate budget stack requires an owner-approved `MonthlyLimitUsd` and `AlertEmail`. It sends actual-spend and forecast notifications. Budgets are notifications, not hard caps. Existing API controls include per-tenant request quotas, API Gateway rate/burst throttles, Lambda reserved concurrency, bounded Cost Explorer sync and bounded Bedrock tool/token use. Keep the deployment footprint serverless; do not add NAT Gateway, EKS or always-on compute without a documented need and cost approval.

## Post-merge verification

- Main commit: `a1b8a84c8a0c4c400146acd7d9b0c51e2b0fafda` (PR #15).
- Backend/infrastructure CI: [run 47030839683](https://github.com/amit-cloudops-ai/msp-marginguard/actions/runs/47030839683) — passed.
- Frontend CI: [run 47030839697](https://github.com/amit-cloudops-ai/msp-marginguard/actions/runs/47030839697) — passed.
- Security CI: [run 47030839674](https://github.com/amit-cloudops-ai/msp-marginguard/actions/runs/47030839674) — passed.
- Dependency lock workflow: [run 47030839742](https://github.com/amit-cloudops-ai/msp-marginguard/actions/runs/47030839742) — passed.

## Release-gated items

These cannot be truthfully marked complete until the owner approves AWS access and the corresponding live exercise:
- Configure the main branch ruleset and protected GitHub Environments; verify OIDC trust and role permissions in the target AWS account.
- Inspect actual CloudFormation change sets and service quotas.
- Confirm Cognito/API/CloudFront runtime configuration and DNS.
- Verify CloudWatch alarm delivery to the approved SNS topic.
- Deploy and confirm the AWS Budget notification subscription.
- Exercise a DynamoDB point-in-time restore and S3 version recovery.
- Validate rollback behavior and cost against the approved maximum spend.

No AWS operation is authorized by this documentation or by a passing CI workflow.
