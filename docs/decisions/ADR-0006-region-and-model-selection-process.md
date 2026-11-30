# ADR-0006 Region and Bedrock model selection process

Status: Accepted (30 Nov 2026)
Decision type: Selection process; exact model remains open.

## Context
Bedrock model availability differs by region and inference mode. The application is intended for an India-based operator and initially uses ap-south-1 as the candidate application region. The exact AWS account entitlements and model access have not been checked.

## Decision
- Candidate application region: ap-south-1.
- Do not hardcode a foundation model until the model evaluation and deployment preflight are complete.
- Evaluate Amazon Nova Lite as the first candidate because AWS documents an APAC inference profile that includes ap-south-1. The APAC profile can route requests to multiple APAC destination regions; this routing and its data residency implications must be explicitly documented before use.
- Compare at least one alternative supported model against the same tool-use and structured-output evaluation set.
- Select based on reliable tool calling, schema adherence, factual grounding, latency, price, quotas and regional/data-residency acceptability—not benchmark claims alone.
- Store model ID, inference profile ID, region, prompt version and evaluation version in investigation metadata.
- Bedrock calls are optional to core financial calculations and deterministic alerts. If Bedrock is unavailable or throttled, the system must return deterministic findings and an explicit AI-unavailable state, not fail the profitability dashboard.

## References
- https://docs.aws.amazon.com/bedrock/latest/userguide/models-region-compatibility.html
- https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-amazon-nova-lite.html
