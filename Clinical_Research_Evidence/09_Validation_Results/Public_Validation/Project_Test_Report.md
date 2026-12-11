# v5.3.1 public validation test report

| Check | Result |
|---|---|
| Focused PCI and reviewer-validation unit tests | 35 passed |
| PostgreSQL full suite, initial test configuration | 575 passed and 7 skipped. Two wrong-password tests failed because the disposable server accepted all passwords under trust authentication. Two API setup errors reached the server connection limit. |
| PostgreSQL rerun with SCRAM and increased test capacity | All five targeted tests passed, including the four affected tests and the updated Validation Lab endpoint. |
| Shared frontend formulas | 26 fixture cases passed, along with invalid-input, custom-weight and planning/metric checks |
| React and TypeScript production build | Passed. Vite reports the existing large scene-vendor chunk. |
| Original risk cohort reproduction | Exact confusion counts at all three original frozen cutoffs in both cohorts. All 4,503 eligible baselines and 1,494 resolved labels reproduced. |
| Research source integrity | Public-download and supplied-document checksums recomputed before CSV export. |
| IEEE PDF compilation | Clean and marked sources compile to eight letter-size pages with no unresolved citation markers. Figure 7 remains readable across both columns on page 7. |
| Validation reports | Scientific, risk, PCI and reviewer-response PDFs generated and opened. |

PostgreSQL was provisioned locally in disposable test directories. The corrected configuration was used for the targeted rerun. R package commands were reviewed against the published documentation. The historical analysis executed with the pinned Python/Parquet archive path. The released application can run offline with the bundled research results. Public dataset acquisition and optional research reproduction are separate from normal use.
