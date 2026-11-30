# Repository and dependency audit

**Audited:** 30 November 2026  
**Scope:** tracked repository tree on `chore/production-readiness-plan`, Python packaging, financial engine/tests, GitHub Actions workflow, repository guidance and documentation references. No local environment, AWS account, deployment, or external service was executed.

## Executive result

The repository is a small foundation, not yet an application. Its current executable Python surface is limited to the financial engine and its tests. No production runtime dependencies are declared. The declared dependencies are development tools (`pytest`, `ruff`, and `jsonschema` for canonical Draft 2020-12 schema validation). The existing CI run on the initial `main` commit completed successfully, but that run predates this audit branch and does not validate the changes in this branch.

## Inventory

- Python package source: `backend/marginguard/financial/`
- Tests: `backend/tests/financial/test_engine.py`
- Packaging and tooling: `pyproject.toml`, `Makefile`
- CI: `.github/workflows/ci.yml`
- Project/architecture/requirements/decision docs: `docs/`
- No frontend, API, infrastructure-as-code, ingestion adapters, agent implementation, generated data, or runtime service code is present in the audited tree.
- No `requirements.txt`, `poetry.lock`, `uv.lock`, `Pipfile.lock`, or other Python dependency lockfile is present.

## Findings and disposition

| ID | Finding | Severity | Disposition |
|---|---|---:|---|
| AUD-01 | Runtime dependency list is empty; current engine uses only the Python standard library. | Informational | Keep runtime dependencies empty until actual runtime code requires them. |
| AUD-02 | Development dependencies use open-ended lower bounds (`pytest>=8`, `ruff>=0.5`) and are not lockfile-pinned. CI can resolve different versions on different dates. | Medium | Record as a reproducibility gap. Add a lockfile when choosing/standardising the project package manager; do not add an unused dependency manager solely to create a lockfile. |
| AUD-03 | GitHub Actions uses major-version action tags (`checkout@v4`, `setup-python@v5`) rather than immutable commit SHAs. | Medium | Record supply-chain hardening work; do not invent action SHAs. Pin verified SHAs as a dedicated workflow hardening change. |
| AUD-04 | Workflow had no explicit least-privilege token permissions or concurrency policy. | Medium | Fix in the CI workflow: read-only contents permission and cancel superseded runs. |
| AUD-05 | CI only tests Python 3.12, while package metadata allows Python 3.11+. | Low | Keep 3.12 as the supported CI target for now; change `requires-python` when a deliberate compatibility matrix is added. |
| AUD-06 | `Makefile` expects `.venv` to exist before test/lint. | Low | Document setup prerequisite; CI installs directly and is unaffected. |
| AUD-07 | README quick start and the tracked documentation paths are consistent for the referenced project brain/status/change protocol/setup docs. | Pass | No broken README path was found in the audited tree. |
| AUD-08 | ADR index described ADR-0005 and ADR-0006 as open decisions even though both documents are accepted and present. | Medium | Correct the ADR index. |
| AUD-09 | Setup guide still described the repository as private and eligibility as pending; actual repository metadata reports public, and the owner confirmed eligibility/registration in the project conversation. | Medium | Correct stale setup and status statements; keep external confirmation details out of source control. |
| AUD-10 | ADR-0004 says deploy early, while accepted ADR-0005 explicitly supersedes its timing. | Medium | Keep ADR-0004 as historical record; clarify the supersession in the ADR index/status. |
| AUD-11 | Synthetic-data spec refers to a generator and ground-truth file that are not in the tracked tree. | Low | Mark both as planned, not implemented. |
| AUD-12 | Existing CI success belongs to initial `main` commit `7ca81ff`; no CI run yet proves the audit branch. | Medium | Validated on 30 Nov 2026: pull-request CI passed lint and all 41 unit tests on the financial-engine changes. |

## Dependency policy

1. Do not add runtime libraries for functionality that can be delivered safely with the standard library.
2. Add a production dependency only with a concrete import/use site, a documented reason, licence review, vulnerability review, and tests.
3. Treat development tools separately from production runtime dependencies.
4. Introduce a lockfile and hash-verified install strategy when a package manager is selected for the full application; ensure CI installs from that lockfile.
5. Add automated vulnerability and licence checks when third-party runtime dependencies are introduced. The schema-validation development dependency is covered by CI tests; it is not a runtime dependency.
6. Avoid claiming the current repository is dependency-free: the development toolchain has third-party dependencies, including transitive dependencies.

## CI and repository hardening applied in this audit

- Explicit `contents: read` workflow permission.
- Concurrency group cancels superseded branch/PR runs.
- Setup guide and status corrected to match the repository's actual state and confirmed project facts.
- ADR index corrected.
- Financial engine contract and regression tests expanded.

## Not covered / next audit boundary

This is a complete audit of the current tracked foundation, not a production-readiness certification. There are no frontend/backend service dependencies, infrastructure templates, container images, Lambda packages, or deployed resources to audit yet. Re-run dependency, licence, secret, IaC, container and runtime security audits when those components enter the repository.
