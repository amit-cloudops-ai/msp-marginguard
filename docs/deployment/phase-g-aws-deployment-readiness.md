# Phase G — AWS deployment readiness audit

**Audit date:** 6 Dec 2026  
**Audited base:** `main` at `0b32b0cb4bdb4f38401318f295c4767f5856fd81`  
**Scope:** repository, deployment workflows, CloudFormation/SAM templates, release documentation, CI evidence and known AWS integration boundaries.  
**Result: NOT READY for AWS resource creation yet. READY to complete the remaining non-mutating owner-side preflight setup.**  
**No AWS account was accessed. No AWS credentials were assumed. No resource was created, changed or deployed.**

## 1. Executive decision

Phases A–F are merged and the recorded post-merge CI checks pass. The application and infrastructure are credible deployment candidates, but the project is not yet an AWS-ready release candidate. This audit found two repository-side release gaps that should be resolved before the first stack deployment:

1. The initial audit found no dedicated read-only AWS preflight. This branch now adds `.github/workflows/aws-read-only-preflight.yml`, which checks the OIDC caller/account match, target-region opt-in, candidate model/profile catalog visibility and available service-quota catalogs. It has not yet been executed because the preflight role and GitHub Environment are owner-side prerequisites.
2. The original Phase F runbook stack order was unsafe/inconsistent with the API template: the API requires an exact HTTPS `AllowedOrigin`, but the default CloudFront hostname is only known after the frontend hosting stack creates its distribution. This audit corrected the Phase F runbook to create the frontend infrastructure shell before the API stack. Frontend assets are still published only after API outputs exist.

The correct order is: **artifact bucket → frontend infrastructure shell → API stack → frontend asset publication → live acceptance**. Budget notifications should be configured before or alongside the first application stack, using an owner-approved amount and alert address.

No deployment should begin until these issues are corrected, the GitHub/AWS OIDC trust is configured, and the owner has approved the target account, region and spend ceiling.

## 2. Audit evidence

### Verified repository facts

- Default branch: `main`; latest audited commit: `0b32b0c`.
- Phase F implementation PR #15 and status-record PR #16 are merged.
- Post-merge main workflows on the audited commit: backend/infrastructure CI and security CI succeeded. The Phase F merge commit also passed frontend CI and dependency-lock verification.
- The Phase F backend workflow includes Ruff, cfn-lint across four templates, Python tests, synthetic data generation, offline E2E, SAM validation and ARM64 container packaging.
- Frontend CI includes dependency installation/audit, frontend tests, Astro checking and static production build.
- Security CI includes pip-audit, Bandit, npm audit and Gitleaks.
- All four IaC templates exist: API, frontend, deployment artifacts and budget.
- Deployment workflows are manual dispatch and use GitHub Environments plus OIDC. Change-set preparation and change-set execution are separate workflows.
- API outputs expose API URL, Cognito User Pool ID, Cognito app-client ID, DynamoDB table name and upload bucket name. Frontend stack outputs must be used to capture its bucket and CloudFront distribution identifiers.
- The README and status ledger explicitly state that no AWS deployment has occurred and live Cost Explorer/Bedrock integrations remain unverified.

### Not verified

The GitHub repository connector cannot establish the current AWS account plan, billing state, credits, service quotas, Bedrock model access, GitHub Environment variables/secrets, AWS IAM OIDC trust, or live resource state. These are not assumed to be configured.

## 3. Findings

| ID | Severity | Finding | Required disposition |
|---|---|---|---|
| G-01 | Repository implementation added; execution blocked | Added `.github/workflows/aws-read-only-preflight.yml` for non-mutating identity, region, model-catalog and quota-catalog checks. It requires `AWS_PREFLIGHT_ROLE_ARN` in the protected environment and has not been run. | Configure read-only OIDC role/environment, execute it and attach the run evidence. |
| G-02 | Resolved in audit branch | Phase F runbook now documents artifact → frontend infrastructure shell → API → frontend publication. | Re-run CI and merge the corrected runbook before dispatch. |
| G-03 | Blocker | Account plan, billing state, credits, quotas, target region and maximum spend remain unverified. | Owner-side AWS preflight and explicit spend approval. |
| G-04 | Blocker | Bedrock model/inference profile and exact invocation ARN are mandatory API parameters but remain undecided and unverified. | Select model using current region availability, access, data-routing and cost evidence. |
| G-05 | Blocker | GitHub Environments, production reviewer, branch ruleset, OIDC provider and environment-scoped roles are not evidenced as configured. | Configure and independently verify repository and IAM trust settings. |
| G-06 | Resolved in audit branch | Cost Explorer integration documentation now matches the merged Phase A correction-aware sync and API wiring, while retaining the live-AWS verification caveat. | Re-run CI and merge the corrected source-of-truth documentation. |
| G-07 | High | No live integration evidence exists for Cognito, tenant membership provisioning, customer cross-account STS role, Cost Explorer, Bedrock, S3/DynamoDB runtime policy or CloudWatch alarm delivery. | Run acceptance suite in dev/staging after infrastructure creation. |
| G-08 | High | Backup/restore, rollback and incident response are documented as release gates, not executed exercises. | Prove DynamoDB PITR restore, S3 version recovery and reviewed rollback in non-production. |
| G-09 | Medium | Account connection rotation/offboarding and self-service tenant membership administration are outside v1. | Document operator runbook and accept as controlled v1 limitation, or scope separate follow-up. |
| G-10 | Medium | Custom domain and DNS/ACM are intentionally deferred. | Use CloudFront hostname for initial validation; configure custom domain only with owner-supplied domain and approval. |

## 4. Required AWS deployment sequence

The following sequence resolves the CloudFront/API origin dependency.

1. **Preflight only:** verify account identity, plan/billing, credits, region, required service availability/quotas, Bedrock model access and cost guardrails. No create/update calls.
2. **GitHub/AWS trust:** create protected GitHub Environments and environment-specific OIDC roles; restrict OIDC audience and subject to this repository and exact environment. Backend role and frontend role must remain separate.
3. **Budget guardrail:** prepare and execute the monthly AWS Budget notification stack using an owner-approved USD threshold and alert email. Budget alerts are notifications, not spending caps.
4. **Artifact stack:** prepare, inspect and execute the private versioned deployment-artifact bucket stack. Record its output.
5. **Frontend infrastructure shell:** prepare, inspect and execute the private S3 + CloudFront OAC stack. It creates the distribution and HTTPS hostname but does not publish application assets. Record bucket name and distribution ID; use the generated CloudFront hostname as the API's exact HTTPS `AllowedOrigin`.
6. **API stack:** package with the pinned ARM64 SAM build image; prepare a change set using the artifact bucket, CloudFront origin, approved Bedrock model ID and exact model/inference-profile ARN. Inspect every resource action, IAM change, replacement and deletion. Execute only after approval.
7. **Frontend publication:** build with API URL and Cognito User Pool/App Client outputs, sync to the private S3 bucket, apply cache metadata and invalidate CloudFront entry points.
8. **Dev acceptance:** test authentication, role/membership provisioning, all API routes, imports, tenant isolation, Cost Explorer connection/sync/correction/allocation, deterministic margin calculations, Bedrock investigation, human approval/audit, throttling, alarms, private S3 denial and HTTPS.
9. **Recovery rehearsal:** exercise DynamoDB point-in-time restore, S3 version recovery, failed release/rollback and alarm delivery. Record evidence.
10. **Staging and production:** promote the same reviewed commit and repeat acceptance. Production requires independent GitHub Environment approval and a separate reviewed change set.

## 5. Preflight evidence required

The preflight workflow requires the environment-scoped variable `AWS_PREFLIGHT_ROLE_ARN` and a read-only OIDC role. Its automated output covers caller identity, account ID match, region opt-in, model/profile catalog visibility and service-quota catalog availability. The workflow does not invoke Bedrock, call Cost Explorer, inspect billing/credits or mutate resources. Those items remain manual owner verification.

The complete preflight record must include:

- AWS account ID and caller ARN (do not publish credentials or tokens).
- Account plan type and billing status; remaining credits and expiry, if applicable.
- Explicit maximum out-of-pocket spend per month in USD.
- Target application region and any regional service exceptions.
- Required service access and relevant quotas for Lambda, API Gateway, Cognito, DynamoDB, S3, CloudFront, CloudFormation, CloudWatch and Bedrock.
- Bedrock model/inference-profile ID, ARN, supported region, access status, cross-region routing/data-residency implications, token limits and estimated inference cost.
- Cost Explorer API access and expected request volume/cost.
- Approved budget notification email, monthly threshold and optional SNS topic.
- OIDC trust policy subjects, deployment role ARNs and effective least-privilege permission review.
- Stack names, resource retention decisions, deployment commit SHA and reviewed change-set identifiers.

Never put AWS access keys, session tokens, external IDs or other secrets in this report, Git history, workflow inputs or public issue comments.

## 6. Cost and safety posture

The existing architecture uses Lambda, API Gateway HTTP API, Cognito, DynamoDB on-demand, S3, CloudFront and Bedrock. It avoids always-on compute, NAT Gateway, EKS and managed search clusters for v1. The templates include API throttles, Lambda reserved concurrency, tenant request limits, log retention, private S3 controls, DynamoDB PITR, versioning and CloudWatch alarms.

These are useful controls, not proof of a fixed bill. AWS Budgets are not hard caps. Before deployment, calculate idle, expected and stress usage from actual region/model prices, request volume, Cost Explorer calls, log retention, data transfer and CloudFront traffic. Set a conservative owner-approved limit and keep Bedrock invocations explicitly user-triggered and bounded.

## 7. Phase G exit criteria

Phase G is complete only when all repository-side findings are resolved, the read-only preflight has been implemented and executed, owner-side account and OIDC prerequisites are verified, a written cost ceiling is approved, and the deployment sequence is validated against the generated change sets.

Phase G does **not** execute application resource creation. The first stack creation is the separately approved Phase H deployment activity.

| Exit criterion | Current audit state |
|---|---|
| A–F merged and post-merge CI passing | PASS |
| IaC templates and manual deployment workflows exist | PASS |
| Correct stack dependency order documented and implemented | PASS on audit branch; merge required |
| Read-only preflight workflow | IMPLEMENTED on audit branch; execution pending |
| Cost Explorer source-of-truth docs reconciled | PASS on audit branch; merge required |
| AWS account/billing/credits/quotas verified | BLOCKED — owner/AWS access |
| Bedrock model/access/region approved | BLOCKED — owner decision + AWS verification |
| GitHub Environments and OIDC roles verified | BLOCKED — owner configuration |
| Maximum spend and budget notification approved | BLOCKED — owner decision |
| Live runtime, backup restore and rollback evidence | PHASE H — requires deployment |

## 8. Audit conclusion

**Do not start creating AWS application resources yet.** The codebase is through Phase F, but Phase G has not passed its release gates. The immediate repository work now includes a safe read-only preflight workflow, the corrected stack order and reconciled Cost Explorer documentation. The workflow still needs owner-side OIDC configuration and an actual successful run. Once it passes and the account, billing, model and spend decisions are verified, the project can begin Phase H with the artifact stack and frontend infrastructure shell in the correct order.

This report is an evidence-based readiness assessment, not a claim that AWS has been accessed or that any live service is healthy.


## 9. AWS Free account plan compatibility review (6 Dec 2026)

The official AWS supported-services list for the newer "Sign up for AWS (new)" experience was checked against the resources and integrations in this repository. The following project dependencies are listed as available on its Free account plan: API Gateway, Bedrock, CloudFront, CloudWatch/Logs, Cognito, DynamoDB, S3, CloudFormation, Cost Explorer, AWS Budgets, IAM, STS, Lambda and Service Quotas. The current infrastructure templates use these services; the application does not require an always-on EC2 host, NAT Gateway, EKS cluster, managed search cluster or AWS Organizations for its v1 data plane.

This is service availability, not a statement that usage is free. Bedrock inference, Cost Explorer requests, S3/CloudFront transfer, logging and other metered operations can consume credits or incur costs on a paid account. The Free account plan has time/credit limits and closes when its six-month period or credits end unless upgraded. The new AWS experience also documents that multi-Region and cross-Region features are unsupported. The owner must verify whether each actual account is on this new experience or a traditional/advanced AWS account; "Free Tier" in the billing console alone does not identify that plan.

### Bedrock regional constraint

ADR-0005 records Amazon Nova Lite as a candidate and prefers `ap-south-1` (Mumbai) for the application data plane. Current Bedrock model documentation shows Nova Lite is not available as an in-Region model in Mumbai; the supported Mumbai option is the APAC geographic inference profile `apac.amazon.nova-lite-v1:0`, which routes across APAC Regions. That conflicts with the new AWS experience's no-cross-Region restriction. Therefore **do not lock Nova Lite + Mumbai as the deployment configuration on a new-experience Free account**.

Before deployment, choose and verify one of these paths:
1. Keep Mumbai and select a Bedrock model with in-Region inference in `ap-south-1`, after evaluating capability, price, model access and Strands compatibility; or
2. Keep Nova Lite and select an application region where Nova Lite is supported in-Region, after reviewing latency, data residency and all dependent services; or
3. Use an AWS account with the advanced/standard service experience if the architecture genuinely requires cross-Region inference, subject to a separate cost approval.

The preflight workflow's model-catalog check is necessary but not sufficient: catalog visibility does not prove InvokeModel entitlement, in-Region operation, or compliance with account-plan restrictions.

### Account-selection rule

Prefer the account that has the advanced/standard AWS service experience, is cleanly dedicated to this project, has verified billing and a known credit balance, and can support the selected Bedrock model in the chosen region. If the older account is a traditional/advanced account and has no unrelated production workloads, it is the leading candidate. If the newer account is the new-experience Free account, it can support much of the v1 stack, but its cross-Region restrictions and six-month/credit expiry make it a less suitable default for a sustained deployment. Do not create a second account or upgrade either account until the plan type and account ownership are confirmed.

Official references checked:
- AWS supported services for Sign up for AWS (new): https://docs.aws.amazon.com/accounts/latest/reference/supported-services-sign-up-new.html
- AWS Free account and Paid account plans: https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/free-tier-plans.html
- Amazon Nova Lite model card and regional availability: https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-amazon-nova-lite.html


## 10. Clarification: legacy Free Tier versus new Free account plan

"Free Tier account" is not enough to infer the account's service restrictions. AWS has two materially different generations:

- **Legacy Free Tier:** accounts created before 15 July 2025 remain in the legacy programme. They can use the normal AWS service catalogue subject to normal account access, regional availability, IAM and quotas. The 12-month Free Tier offers expire 12 months after the first account activation; an older account can continue on standard pay-as-you-go pricing and any still-active Always Free offers. It is not automatically subject to the new sign-up experience's Free-plan service-control policy.
- **New Free account plan:** accounts created through the new sign-up experience from 15 July 2025 choose Free or Paid. The Free plan offers a subset of AWS services, no cross-Region/multi-Region features, and closes after six months or when credits are exhausted unless upgraded. The supported-services list explicitly includes the MarginGuard core services and Bedrock, Cost Explorer, AWS Budgets, IAM, STS and Service Quotas. Service inclusion does not mean unlimited/free usage.
- AWS's current FAQ says customers with an existing or previously held AWS account may be ineligible for the new Free plan and credits. Therefore, a second account created by an existing AWS customer should not be assumed to qualify for the full new-customer credit offer; verify the actual account state and credit balance in Billing.

The two user-described accounts are therefore not interchangeable simply because both have been called "Free Tier". The likely comparison is legacy account versus new sign-up experience, but account creation date and actual plan state are not yet evidenced. The preflight should be run independently against the chosen account, and the owner must verify billing/credit status from the console.

**Important correction to the earlier account advice:** upgrading a new-experience Free account to Paid does not remove its new-experience cross-Region restriction. The AWS supported-services page says cross-Region features are unsupported for both Free and Paid plans in that experience; advanced features/advanced sign-up are the path when those capabilities are required.

References:
- https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/free-tier.html
- https://docs.aws.amazon.com/accounts/latest/reference/supported-services-sign-up-new.html
- https://aws.amazon.com/free/free-tier-faqs/
- https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/avoid-charges-after-free-tier.html


## 11. Post-merge repository verification

PR #17 was merged to `main` on 6 Dec 2026 as `355826979fcb8050f428e9b1941f39af3cc880cb`. The latest PR-head CI and security workflows passed:
- Backend/infrastructure CI: https://github.com/amit-cloudops-ai/msp-marginguard/actions/runs/47619462873 — passed, including actionlint, Python lint, infrastructure lint, unit tests, synthetic offline E2E, SAM validation and ARM64 packaging.
- Security CI: https://github.com/amit-cloudops-ai/msp-marginguard/actions/runs/47619462915 — passed, including Python security, frontend dependency audit and Gitleaks secret scan.
- The automated P2 deployment-order finding was fixed in `infra/README.md`; its review thread was marked resolved.

The repository-side Phase G deliverables are therefore merged and CI-verified. This does **not** mean the complete AWS release gate is passed: the owner must still configure protected GitHub Environments and OIDC roles, execute the read-only preflight, confirm account billing/credits/quotas, choose an eligible in-Region Bedrock model, and approve a spend ceiling. No AWS account was accessed and no resource was created by the repository work.
