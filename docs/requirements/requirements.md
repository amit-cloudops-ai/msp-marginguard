# Requirements (v1)  Priority: M=must S=should C=could

| ID | Requirement | Pri | Verify |
|---|---|---|---|
| FR-01 | Import contracts/revenue CSV with validation and clear errors | M | test |
| FR-02 | Import timesheets, tickets, SLA CSVs | M | test |
| FR-03 | Read-only AWS Cost Explorer ingestion (one account) | M | integration |
| FR-04 | Per-customer gross margin with provenance and completeness | M | financial fixtures |
| FR-05 | Deterministic deterioration detection (baseline + thresholds) | M | fixtures |
| FR-06 | Investigation agent with evidence-cited findings | M | agent eval |
| FR-07 | Deterministic recovery simulator | M | fixtures |
| FR-08 | Recommendations with approve/reject + audit log | M | test |
| FR-09 | Executive overview + customer drilldown UI | M | e2e |
| NFR-01 | Tenant isolation enforced in backend | M | security tests |
| NFR-02 | No secrets in repo; least-privilege IAM | M | CI scan + review |
| NFR-03 | Public deployment, HTTPS, auth | M | deploy check |
| NFR-04 | Synthetic data labelled everywhere | M | UI check |
| NFR-05 | Investigation latency measured and reported | S | benchmark |
| NFR-06 | Accessible, responsive UI | S | manual |
| FR-10 | Multi-account / Organizations | - | OUT OF SCOPE |
| FR-11 | Auto-remediation / billing changes | - | OUT OF SCOPE |
