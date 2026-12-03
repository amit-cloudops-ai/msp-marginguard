# MarginGuard v1 — application security threat model

**Status:** code-review baseline for Phase E. This is not a certification of a deployed AWS environment.

## Security objectives

1. A tenant member can access only records belonging to a tenant for which that Cognito subject has an active membership.
2. A member can perform only operations permitted by the server-side tenant role.
3. Financial facts, source evidence and audit history cannot be silently overwritten through application APIs.
4. Untrusted imports, external AWS responses and model output cannot bypass canonical validation or trigger arbitrary side effects.
5. Credentials, external IDs, source files and provider error details are not exposed through browser responses or application logs.

## Assets and impact

| Asset | Confidentiality / integrity concern |
|---|---|
| Revenue, cost, labour and ticket records | Customer financial and operational confidentiality; manipulation can create false margin conclusions |
| Customer and contract records | Cross-customer disclosure and incorrect financial attribution |
| AWS Cost Explorer data and account connection metadata | Customer cloud-spend confidentiality; external ID and credentials must remain secret |
| Source CSV files and evidence | May contain sensitive commercial or employee data; preserve provenance and tenant boundary |
| Tenant membership and role records | Compromise can grant unauthorized read/write privileges |
| Recommendation and audit records | Approval decisions and correction history must remain attributable and tamper-evident |
| Cognito sessions | Stolen or misused token can impersonate a tenant member |
| Bedrock prompts and outputs | Prompt injection, unsupported conclusions, evidence disclosure and cost abuse |

## Trust boundaries

1. **Browser → API Gateway:** browser state and tenant selection are untrusted. API Gateway validates JWT issuer, signature, expiry and app client. Lambda additionally requires an access token and allowlisted Cognito client ID.
2. **Lambda → membership table:** the verified Cognito `sub` is the lookup partition. Only active membership records select tenant and role. Caller-supplied tenant IDs never establish authority.
3. **Lambda → tenant data table:** repository methods construct tenant partition keys from the resolved tenant context; foreign-key references are resolved inside that tenant.
4. **Lambda → S3:** raw uploads and Cost Explorer cache use tenant-prefixed object keys. Bucket policy denies insecure transport and blocks public access; server-side encryption and versioning are configured in IaC.
5. **Lambda → customer AWS account:** STS assumes a named read-only Cost Explorer role with an external ID. The connected account is not provisioned or modified by this application.
6. **Lambda → Bedrock/Strands:** the investigator receives bounded read-only tools and structured evidence context. The agent does not write financial records or execute AWS/customer operations. Human decisions are persisted separately.
7. **Application → audit records:** corrections, recommendation creation and decisions append new records with actor, reason and source evidence. Application routes expose read-only audit history.

## Threats and mitigations

| Threat | Primary controls | Evidence / residual |
|---|---|---|
| Forged, expired or wrong-type token | API Gateway JWT authorizer; Lambda access-token and client-ID checks | Authentication regression tests; live Cognito configuration is not deployed/verified |
| Cross-tenant IDOR | Server-resolved tenant; tenant partition keys; tenant-scoped references | Repository read/write tests and cross-tenant reference tests |
| Viewer/operator privilege escalation | Central route-level role checks; tenant-admin-only financial/account operations | Role matrix tests; live membership provisioning is not verified |
| CSV tenant spoofing / schema abuse | Server-owned import profile; tenant and canonical envelope fields forbidden; size/row/column/field/schema limits | CSV regression tests |
| CSV formula injection | Import treats cells as inert strings; there is no CSV export endpoint | Export neutralization is a release requirement before any export feature |
| Path traversal in S3 keys | Tenant identifier allowlist and generated batch ID | Raw archive path-prefix and invalid-tenant tests |
| Cross-tenant S3 cache leakage | Tenant-specific object key prefixes | S3 cache tests for two tenant IDs |
| Accidental secret disclosure | External IDs omitted from API responses; generic internal 500; log exception type only | Error-log regression test; secret scan in CI |
| Audit record mutation | Append-only application methods, conditional inserts, no delete API in application routes | Application-level tests; IAM/operator access review remains open |
| Malicious evidence / prompt injection | Evidence is treated as data; bounded read-only tool surface; structured output/evidence validation | Offline evaluation is synthetic; live model quality evaluation remains gated |
| Request flooding | Per-tenant fixed-window DynamoDB limiter and API Gateway throttling | Unit tests; production thresholds need cost/load review |
| Dependency compromise | Dependency vulnerability scan, Bandit, Gitleaks | CI security workflow; lockfile/hash pinning remains Phase G work |

## Explicit residual risks

- DynamoDB `UpdateItem` is restricted by IAM to tenant `RATE#` items and the `PK`, `SK`, `expires_at` and `request_count` attributes; `ReturnValues` is limited to `NONE`. This prevents the Lambda role from updating audit or financial records through that API. Business and audit writes still use conditional `PutItem` / `TransactWriteItems` in the shared table, and the application has no delete route or `DeleteItem` permission. The audit store is append-only at application level, not cryptographically immutable.
- Deployed IAM, Cognito, S3 bucket policy, DynamoDB encryption/PITR, API throttles, CloudWatch access and KMS grants have not been verified against a live account.
- Backup restoration, disaster recovery, cross-region recovery and operational incident response have not been exercised.
- Dependency lockfiles and hash-verified installation are not yet implemented; current audit checks the resolved third-party environment.
- Customer membership provisioning, revocation and offboarding remain administrator-managed. The application checks membership on each request, but the administrative lifecycle needs a separate operational control.
- Full browser-based end-to-end authorization coverage remains to be completed in the broader validation phase; Cognito session expiry and refresh behavior is covered by frontend unit tests.
- No production deployment or live Bedrock invocation has been performed.

## Security release gate

Phase E code completion requires all application-level tests, Ruff, cfn-lint, dependency audit, Bandit and secret scan to pass on the final branch and merged main. The residual AWS and operational risks above must be tracked into Phase H and must not be marked passed without owner-approved evidence.
