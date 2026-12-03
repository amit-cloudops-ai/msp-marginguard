# Phase E — Security test matrix and hardening

## Objective

Prove that authenticated users can access only the data and operations allowed by their active tenant membership and role. Keep financial and audit records tenant-scoped, validate untrusted input, reduce information leakage, and continuously scan the source and dependency graph.

## Role matrix

| Capability | tenant_admin | operator | viewer |
|---|---:|---:|---:|
| Read customer, findings, recommendation and audit views | Allow | Allow | Allow |
| Import canonical CSV records | Allow | Allow | Deny |
| Calculate and persist customer profitability | Allow | Allow | Deny |
| Detect findings | Allow | Allow | Deny |
| Run read-only evidence investigation | Allow | Allow | Deny |
| Run recovery simulation | Allow | Allow | Deny |
| Create recommendation | Allow | Allow | Deny |
| Approve/reject recommendation | Allow | Allow | Deny |
| Connect AWS account | Allow | Deny | Deny |
| Correct financial cost record | Allow | Deny | Deny |
| Allocate shared cost | Allow | Deny | Deny |
| Select another tenant | Only with active membership | Only with active membership | Only with active membership |

All authorization decisions are made server-side from the verified Cognito subject and active membership records. Request body tenant identifiers are never authoritative.

## Required security test matrix

| ID | Area | Attack / boundary | Expected result |
|---|---|---|---|
| E-AUTH-01 | Authentication | Missing claims, ID token, missing subject | 401 |
| E-AUTH-02 | Authentication | Unapproved Cognito app client | 401 |
| E-TEN-01 | Membership | No active membership | 403 |
| E-TEN-02 | Membership | Suspended membership | 403 |
| E-TEN-03 | Membership | User selects a tenant without membership | 403 |
| E-TEN-04 | Membership | User has multiple active memberships and omits selection | 403 |
| E-TEN-05 | Membership | Viewer has one active membership | Resolve tenant for read-only routes |
| E-RBAC-01 | RBAC | Viewer attempts CSV import | 403 |
| E-RBAC-02 | RBAC | Viewer attempts cost sync or profitability write | 403 |
| E-RBAC-03 | RBAC | Viewer attempts finding generation, investigation, simulation or recommendation decision | 403 |
| E-RBAC-04 | RBAC | Operator attempts account link, cost correction or shared allocation | 403 |
| E-RBAC-05 | RBAC | Unknown role | Deny by default |
| E-DATA-01 | DynamoDB | Cross-tenant get | Query only the selected tenant partition |
| E-DATA-02 | DynamoDB | Cross-tenant list | Query only the selected tenant partition |
| E-DATA-03 | DynamoDB | Cross-tenant write payload | Reject before transaction |
| E-DATA-04 | DynamoDB | Cross-tenant foreign-key reference | Reject; no record persisted |
| E-S3-01 | S3 | Raw upload | Tenant-prefixed object key and server-side encryption |
| E-S3-02 | S3 | Cache | Tenant-prefixed object key |
| E-IN-01 | Input | Oversized, malformed, non-UTF-8 or compressed CSV | Reject before persistence |
| E-IN-02 | Input | Duplicate headers, overflow cells, excessive columns/field length | Reject before persistence |
| E-IN-03 | Input | Caller supplies tenant_id or canonical envelope fields | Reject; server generates identity |
| E-LOG-01 | Logging | Internal exception contains provider details | Return generic 500; log exception type only |
| E-AUD-01 | Audit | Correction / decision | Append a new immutable event; never overwrite an earlier decision |
| E-SCAN-01 | Supply chain | Vulnerable Python dependency | CI fails at configured severity |
| E-SCAN-02 | SAST | High-confidence Python security finding | CI fails |
| E-SCAN-03 | Secrets | Credential/token in tracked source | CI fails |

## Controls and evidence boundaries

- DynamoDB tenant partition keys are derived from the server-resolved tenant context.
- Membership records are queried by the verified Cognito `sub`; tenant selection is checked against active membership.
- Read-only viewers may resolve a tenant, but every write route separately checks its required role.
- Raw upload archives use `tenants/{tenant_id}/imports/...`; Cost Explorer cache is tenant-prefixed.
- The API validates access-token use and approved app-client identity in addition to API Gateway JWT validation.
- Audit evidence is append-only at application level. The deployed IAM policy and operational access model still require a separate review.
- The current application has no CSV export endpoint. Spreadsheet formula neutralization is a mandatory acceptance criterion before adding one; imported strings are not evaluated as formulas by the service.
- PITR, S3 versioning, retention and TLS-only access are defined in the SAM template. Live backup restore and deployed policy verification are release-gated.

## Exit criteria

Phase E is complete only when:
1. Every row in the matrix is implemented or explicitly marked not applicable with a reason.
2. Cross-tenant read/write/reference isolation and the full role matrix have automated tests.
3. Input validation, generic error responses and log redaction have regression tests.
4. Dependency, SAST and secret scanning run in GitHub Actions with no unresolved high/critical findings.
5. Ruff, cfn-lint, the full Python suite, frontend CI and security workflow pass on the final PR head and after merge.
6. `docs/STATUS.md` records exact commit/PR and CI evidence.
7. AWS-specific controls are clearly marked unverified until owner-approved AWS preflight; they are not simulated or claimed as passed.


## Execution evidence — Phase E complete

- Backend CI: Ruff passed, cfn-lint passed, 211 Python tests passed, deterministic synthetic dataset generation passed, and offline synthetic end-to-end demonstration passed.
- Security CI: pip-audit dependency audit, Bandit Python static analysis and Gitleaks secret scan all passed.
- Frontend CI: 8 unit tests passed; Astro type check and production build passed. Cognito tests cover missing users, invalid/expired sessions, refreshed session use and refresh failures.
- IAM least-privilege regression tests verify that broad DynamoDB `UpdateItem` permission is absent and the remaining permission is limited to tenant rate-limit counters, the required attributes and no returned values.
- Merged PRs: [#12](https://github.com/amit-cloudops-ai/msp-marginguard/pull/12) and [#13](https://github.com/amit-cloudops-ai/msp-marginguard/pull/13).

**Boundary:** these are repository and CI results. They do not prove live AWS account configuration or a backup restore. Those remain in Phase H and require explicit AWS approval.
