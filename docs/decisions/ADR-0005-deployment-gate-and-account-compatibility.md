# ADR-0005 Deployment gate and AWS account compatibility

Status: Accepted (30 Nov 2026)
Supersedes: ADR-0004's deploy-early timing. ADR-0004's intent to prove deployability remains valid, but deployment timing changes.

## Context
The project owner explicitly requires that no local environment-dependent implementation, AWS resource creation, or deployment begin until the complete application, production architecture, tests, security controls, infrastructure templates, and deployment plan are ready. The AWS account is described as a Free Tier account, but its plan generation, billing state, region access, quotas, model access, and remaining credits have not been verified in this project session.

AWS account plans and Free Tier offers differ. A Free Plan may restrict services and expires after six months or when credits are exhausted. Paid Plan accounts can access all services but may incur charges beyond eligible allowances/credits. Bedrock inference and Cost Explorer API calls must be treated as metered costs, not assumed free. Cost Explorer's published primary-billing-view API price is USD 0.01 per request.

## Decision
1. Build and validate the complete application and infrastructure-as-code before creating AWS resources.
2. Keep development/test execution local and CI-based; do not require AWS credentials for unit tests.
3. Add a deployment preflight that checks account plan/access, selected region, service quotas, Bedrock model/inference-profile availability, Cost Explorer permission, and budget guardrails before any create/update operation.
4. Use only the selected region for regional resources. Prefer ap-south-1 for the application data plane unless a verified service/model capability requires another documented choice. Never silently deploy cross-region.
5. Treat Bedrock inference, Cost Explorer API calls, data transfer, logs, storage, CloudFront, and any non-free usage as metered. Cache Cost Explorer responses; bound Bedrock input/output tokens, tool calls, retries, concurrency and per-tenant request rates.
6. Do not claim zero-cost operation. Produce an itemized cost estimate and a cost-control runbook before deployment.
7. Deployment is an explicit release gate requiring the owner's approval in the deployment session. No deployment action is implied by this ADR.

## Architecture constraints
- Prefer Lambda, API Gateway HTTP API, DynamoDB on-demand or provisioned capacity selected from measured load, S3, Cognito, CloudFront and Bedrock only where the current account and region support the required features.
- Avoid NAT Gateway, always-on compute, managed search clusters, EKS, multi-region replication, and other fixed-cost infrastructure for v1 unless a documented requirement justifies the cost.
- Use SAM/CloudFormation with explicit retention/deletion policies and least-privilege IAM.
- Include budget alerts and usage alarms. Alerts are not hard spending caps; application-level quotas and disable switches are also required.
- Cost Explorer access is read-only and cached. Never make Cost Explorer a synchronous dependency for every page render.
- Bedrock is invoked only for an explicitly requested investigation; deterministic calculations and detection continue to work without an LLM invocation.

## Consequences
The first deployment happens later than ADR-0004 proposed, but is gated by a complete, reproducible release candidate. The design must support account-specific preflight failures with actionable messages rather than failing midway through deployment. Any required paid-plan upgrade or spending beyond the user's stated budget requires explicit approval.

## Official references
- https://docs.aws.amazon.com/us_en/awsaccountbilling/latest/aboutv2/free-tier-plans.html
- https://aws.amazon.com/free/free-tier-faqs/
- https://aws.amazon.com/aws-cost-management/aws-cost-explorer/pricing/
- https://docs.aws.amazon.com/bedrock/latest/userguide/models-region-compatibility.html
- https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-amazon-nova-lite.html
