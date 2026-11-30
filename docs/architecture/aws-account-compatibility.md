# AWS account, region and cost compatibility

Last reviewed: 30 Nov 2026. This is an engineering design constraint, not a claim that the owner's account has been inspected.

## Account-plan distinction

Do not infer the AWS account plan from the phrase "Free Tier". AWS currently distinguishes:
- New Free Plan accounts: restricted service/feature access; the plan ends after six months or when credits are exhausted.
- Paid Plan accounts: broad service access; charges apply when usage is not covered by an eligible free offer or remaining credits.
- Legacy accounts: older Free Tier rules may apply.

The owner has an existing AWS account history. The exact plan and entitlements must be checked in the deployment preflight, not assumed from current new-account marketing.

## v1 service posture

| Service | v1 use | Cost / availability posture | Design control |
|---|---|---|---|
| Lambda | API, ingestion, agent invocation | Usage-metered; free allowance depends on account/offer | Short timeouts, memory tuning, concurrency cap |
| API Gateway HTTP API | Authenticated API ingress | Usage-metered; eligible free allowance may apply | Throttling, payload limits |
| Cognito User Pools | User authentication | Free allowance depends on tier/MAU and feature selection | Avoid advanced paid features |
| DynamoDB | Tenant-scoped records | Always-free capacity exists for eligible usage; excess is billable | Small items, TTL, bounded queries, capacity decision documented |
| S3 | CSV uploads, generated reports | Storage/requests/data transfer metered | Lifecycle policies, upload limits, encryption |
| CloudFront | Static Astro frontend | Usage-metered with free allowance subject to terms | Cache immutable assets, restrict origin |
| Bedrock Runtime | Explicit investigations | Model inference is metered; Free Plan service access does not mean free unlimited inference | Model allowlist, token ceilings, per-tenant quotas, kill switch |
| Cost Explorer API | Periodic AWS cost ingestion | USD 0.01 per primary billing-view API request per AWS pricing page | Scheduled/manual sync, pagination-aware budget, cache |
| CloudWatch | Logs, metrics, alarms | Free allowances and metered usage vary | Retention, sampling, no verbose payload logging |
| CloudFormation / SAM | IaC deployment | Stack resources have their own pricing | Change-set review; no hidden paid resources |

This table is a planning baseline. Confirm exact current pricing, regional availability, feature restrictions, quotas and account entitlements immediately before deployment.

## Region strategy

- Default application region candidate: ap-south-1 (Mumbai), subject to account preflight.
- Bedrock model IDs and inference profiles are region-specific. Amazon Nova Lite's APAC inference profile includes ap-south-1; this is a candidate, not a final model selection.
- Do not assume every model is available as an in-region model in ap-south-1. Cross-region inference can route requests to other regions; the chosen inference profile, data residency implications and allowed destinations must be documented and explicitly accepted.
- Keep Cost Explorer calls against its documented endpoint and configure the SDK region intentionally. Do not confuse the billing API endpoint region with the application's data-plane region.

## Hard deployment gates

Deployment is blocked until all are true:
1. The account's plan type and eligibility are known.
2. Required services and features are available in the account.
3. Region and model/inference-profile support are verified from AWS documentation and a non-mutating preflight.
4. Required quotas and model access are confirmed.
5. A cost estimate exists for idle, expected and stress usage.
6. Budget alerts, application usage limits and kill switches are configured.
7. SAM/CloudFormation change set contains only reviewed resources.
8. Data protection, authentication, tenant isolation and recovery checks pass.
9. Owner explicitly approves deployment in the current session.

## Official references

- https://docs.aws.amazon.com/us_en/awsaccountbilling/latest/aboutv2/free-tier-plans.html
- https://aws.amazon.com/free/free-tier-faqs/
- https://aws.amazon.com/aws-cost-management/aws-cost-explorer/pricing/
- https://aws.amazon.com/lambda/pricing/
- https://aws.amazon.com/api-gateway/pricing/
- https://aws.amazon.com/dynamodb/pricing/
- https://docs.aws.amazon.com/bedrock/latest/userguide/models-region-compatibility.html
- https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-amazon-nova-lite.html
