# Tests and observations

| Date | Command or observation | Result |
|---|---|---|
| 2026-12-11 | Verify the V5.4.0 ZIP and its archived file manifest during the V5.4.1 baseline extraction | 1,204 payload checksums matched. |
| 2026-12-11 | Rscript --vanilla scripts/qc_v53_benchmark.R examples/registry-duration-v5205/held_out_predictions.csv | Passed. 8,299 retained trials, MAE 244.26 days, sensitivity 20.68% and precision 17.68%. The console emitted three locale startup warnings. |
| 2026-12-11 | Query R package availability with requireNamespace in R 4.6.1 | dplyr, haven, ggplot2, admiral, metacore, renv and testthat were unavailable on the observed library paths. |
| 2026-12-11 | python scripts/replay_v541_benchmark.py --output docs/v541-retrospective-replay.json | Passed. Test membership matched the frozen manifest. All observed outcome labels matched the 1,105-day cutoff. The JSON records source digests, metrics, Wilson intervals, duration bands and 5/10/20-per-100 review scenarios. |
| 2026-12-11 | npm audit, then npm audit fix with the existing version ranges | Three flagged packages were confirmed in the baseline lockfile. Compatible updates left zero reported advisories in this run. |
| 2026-12-11 | npm run build and npm test in frontend, using Chrome 159 for rendered tests | Production TypeScript and Vite build passed. 90 tests passed. The build reported bundle-size warnings. |
| 2026-12-11 | pytest -v tests/test_cdisc_library_v541.py tests/test_v5202_evidence.py | 25 passed with disposable PostgreSQL. CDISC responses were simulated. The backend key was sent to the fixed provider URL and excluded from the browser response. |
| 2026-12-11 | Rscript package verification with R_LIBS_USER set to the existing 4.6 user library | dplyr 1.2.1, haven 2.6.0, ggplot2 4.0.5, admiral 1.6.1 and metacore 0.3.0 loaded. renv and testthat were missing. |
| 2026-12-11 | Chrome session flow with one-time setup token and disposable storage | Owner setup, project creation, Overview, CDISC key error, logout, HTTP 401 and sign-in passed. Captured three screenshots. |
| 2026-12-11 | Live ClinicalTrials.gov v2 import adapter and exact source lookup | Both returned NCT04609904. The search included reported Phase 3, completed status and AstraZeneca sponsorship. See docs/v541-registry-lookup.json. |
| 2026-12-11 | scripts/test_v541_session.cjs with CTI_TEST_LIVE_REGISTRY=1 | Live registry details and the owner setup, login and logout flows passed in Chrome. |
| 2026-12-11 | Registry and workflow regression followed by targeted bookmark rerun | The broad run had 31 passes and two failures from including an empty trial field in legacy bookmark responses. Both failures passed after the serialization fix. All three bookmark checks in the rerun passed. |
| 2026-12-11 | extract_document on the supplied KALOS PDF | 192 pages, 19 excerpts and zero numeric PCI inputs. This is the current extraction baseline. |
| 2026-12-11 | python -m scripts.audit_protocol_extraction KALOS_NCT04609878_Protocol.pdf --output docs/v541-kalos-recovery.json | 192 pages with 191 layout recoveries and 126 excerpts. All references pointed to an extracted page. The audit recorded 32.515 seconds on this host. |
| 2026-12-11 | pytest -v tests/test_v5_protocol.py tests/test_workbench_540.py | 17 passed with disposable PostgreSQL. Covers layout fallback conditions, evidence references, document deduplication and existing workbench regressions. |

V5.4.0 verification is archived outside this worktree at outputs/Clinical-5.4.0-Verification.md.

## Structured protocol evidence and reviewer replay

| Check | Result |
|---|---|
| Production frontend build and tests | Build succeeded and all 90 frontend tests passed. |
| Protocol and workbench API tests | 20 passed against isolated PostgreSQL, including old-format stored evidence, archived human reviews, stale-review handling and source checksum validation. |
| Chrome protocol walkthrough | Imported a synthetic protocol, opened page-linked excerpts and visit markers, reran the same source and recorded a human-review test entry. |
| KALOS structured audit | 21 candidate heading locations across all 8 searched heading types and 15 visit references. Every structured heading or visit quote matched its extracted line. Key heading pages matched the local PDF contents. |
| R1 evidence replay | All 1,260 input payload checksums matched. The workload and PCI robustness tables matched the retained outputs byte for byte. See docs/v541-r1-replay.md. |

## Local participant mapping

| Check | Result |
|---|---|
| `pytest -v tests/test_clinical_programming.py tests/test_cdisc_library_v541.py tests/test_v5_protocol.py tests/test_workbench_540.py` | 28 passed with disposable PostgreSQL, `CTI_TEST_RSCRIPT` and `CTI_TEST_R_LIBRARY`. Includes real R integration, absent runtime, registry-shaped input rejection, duplicate participant rejection and malformed dates. |
| `npm run build` and `npm test` | Production build succeeded. All 90 tests passed. Bundle-size warnings remain. |
| `node scripts/test_v541_session.cjs` with `CTI_TEST_CLINICAL=1` and `CTI_TEST_PROTOCOL=1` | Authenticated Chrome run passed. The downloaded archive passed CRC and all SHA-256 checks. The synthetic rows preserved leading-zero IDs, missing age and missing treatment date, and distinguished planned and actual treatment. |

## Independent validators

| Check | Result |
|---|---|
| CORE SQL v1.0.0 against the synthetic DM transport | SDTMIG 3.4 returned 562 rule entries, 14 issue rows and 20 occurrences. The report retained 395 skipped rules. Define-XML and the study tagging file were absent. |
| Pinnacle 21 Community 4.2.0 against the same DM transport | FDA 2508.1, SDTM-IG 3.4 and terminology 2026-03-27 returned 23 summary rows and 24 occurrences. The original workbook records the dictionary configuration limitations. |
| Backend validator and R regressions | 36 passed with isolated PostgreSQL, native R and both actual validator reports. |
| Frontend build, tests and Chrome | The production build and all 90 tests passed using the installed Chrome. The authenticated browser imported and displayed the actual CORE and Pinnacle 21 reports and confirmed the R export and logout. |

## Public search and standards metadata

| Check | Result |
|---|---|
| Registry, bookmark, clinical programming and validator regression group | 65 passed with isolated PostgreSQL, installed R and the two original validator outputs. |
| Live ClinicalTrials.gov and Europe PMC cursor requests | Two distinct public result pages from each source. IDs and normalized payload checksums are retained in `docs/v541-live-source-paging.json`. |
| Authenticated Chrome | Opened the live NCT detail, loaded a second registry page and saved a Europe PMC publication. CDASH, ADaM and terminology controls reached the missing-key state. Chrome also passed sign-out and sign-in. |
| CDISC Library route construction | Verified the official OpenAPI paths and tested all five request types with a simulated entitled account. The API key was kept on the backend. |
| Frontend production build and test suite | Build succeeded and all 90 tests passed with the installed Chrome executable. |

## Define-XML and transport metadata

| Check | Result |
|---|---|
| `pytest -v tests/test_clinical_validation.py tests/test_clinical_programming.py` | 13 passed, using both original validator reports, native R and an isolated database. |
| `npm run build`, `npm test`, authenticated Chrome and `scripts/verify_subject_metadata.py` | Build and 90 frontend tests passed. The browser archive passed checksums, CDISC XSD and independent transport metadata checks for all 23 variables. |
| CORE SDTMIG 3.4 comparison on identical DM XPT bytes | With Define-XML 2.1.0, 181 rules succeeded, 367 were skipped, 13 reported issues and `CORE-002001` reported an execution error. Without Define-XML, 153 succeeded, 395 were skipped and 14 reported issues. See `docs/v541-define-replay.json`. |

The broader pre-Define-XML suite had 609 passes, seven skips, a persisted chat message ordering failure and a PostgreSQL connection-limit error in a direct registry test fixture. After the fixes, the affected 136-test assistant, research API and registry group had 131 passes and five Windows symlink skips on PostgreSQL limited to 20 connections.

The R and validator test group passed all 13 checks after the participant table and missing-input listing were added. The production build and all 90 frontend tests passed.

The authenticated browser downloaded the expanded participant archive. Its schema, checksums, transport labels and widths passed the offline verifier. The separate 38-check Chrome workspace replay also passed, including import corrections, trial 101 and whole-cohort scoring, data-linked animation, the dataset assistant and the Overview graph dialog at three widths. See `docs/v541-workspace-browser-results.json`.

## Current development checkpoint

| Check | Result |
|---|---|
| Full backend test suite with the optional SHAP packages, native R, original validator outputs and disposable PostgreSQL | 612 passed, six Windows symlink skips and two warnings in 468.80 seconds. Both previously failing tests passed. |
| `npm audit --json` with the pinned frontend lockfile | Zero reported advisories on 11 December 2026. |
| Fresh ZIP extraction, bundled `scripts/start.py` and authenticated Chrome | First-owner setup, project creation, clinical mappings, standards controls and sign-out and sign-in passed with the installed Python and R runtimes. Both exported Define-XML files passed the offline checker from the extracted package. |
| `docker compose config --quiet` | Configuration parsed successfully. The Docker Desktop daemon was unavailable for a container startup test. |
