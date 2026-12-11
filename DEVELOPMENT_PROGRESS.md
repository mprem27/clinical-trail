# Development progress

## 2026-12-11 initial audit

- Verified the SHA-256 of the delivered V5.4.0 ZIP and its 1,204 project file checksums during extraction into Clinical-5.4.1.
- Initialized an independent local Git repository on codex/cti-5.4.1. The named upstream repository is reachable through the GitHub connector with pull access.
- Located the original acceptance PDF, original DOCX, DATA.zip, current review evidence archive and manual protocol directory.
- Ran the existing base-R benchmark verifier on the shipped prediction CSV. It reproduced 8,299 trials, 244.26 days MAE, 20.68% sensitivity and 17.68% precision at score cutoff 0.50. Command and scope appear in TEST_RESULTS.md.
- Verified Python 3.12.10, Node 22.23.3, R 4.6.1 and Chrome 159. Setting R_LIBS_USER to the user's existing Windows R 4.6 library made dplyr, haven, ggplot2, admiral and metacore available.
- Checked Context7, Consensus, Hugging Face, Neon and SAS to Databricks connectors. Integration findings are in RESOURCE_REGISTRY.md.

## 2026-12-11 initial implementation

- Recorded the baseline in local Git as eaf9de6.
- Updated backend and frontend release metadata to 5.4.1. The login, workspace, preview, default tab and HTML report use the requested application name without release badges.
- Added server-side Hugging Face and CDISC credential placeholders. Added a CDISC Standards screen with owner-scoped catalog and SDTMIG domain retrieval, explicit provider errors and checksummed responses.
- Added the frozen Python replay and generated docs/v541-retrospective-replay.json. Verified the 1,105-day cutoff and reported review budgets of 5, 10 and 20.
- Fixed three reported npm advisories within existing dependency ranges. The post-update npm audit found zero advisories. The production build and all 90 frontend tests passed.
- The API regression rerun passed 25 tests using isolated PostgreSQL, including server configuration and CDISC API behavior with simulated remote responses.
- A session-mode Chrome walkthrough passed owner setup, project creation, branding, the Standards missing-key state, logout, unauthorized API access and login. Screenshots and instructions are in docs/v541-ui and COMPLETE_MANUAL_TESTING_GUIDE.md.

## 2026-12-11 registry discovery

- Added exact identifier search and recorded registry details to Research sources. Saved citations continue to use the server-retrieved source record.
- Ran the existing registry importer and improved lookup against NCT04609904. Both returned the expected study. The recorded source shows Phase 3, completed status and AstraZeneca sponsorship. See docs/v541-registry-lookup.json.
- Ran the Chrome walkthrough with CTI_TEST_LIVE_REGISTRY=1. The application displayed the trial details and the screenshot is saved in docs/v541-ui/registry-lookup.png.
- The broad registry and workflow run initially had 31 passes and two saved-evidence compatibility failures. Preserved the earlier bookmark shape when trial metadata is absent. All three bookmark tests passed in the rerun, including both original failures.
- Reproduced the KALOS extraction limitation. All 192 pages loaded with 19 excerpts and zero numeric PCI inputs.

## 2026-12-11 protocol text recovery

- Inspected the rendered KALOS contents page. Default pypdf and PDFium embedded extraction split many words into disconnected fragments. Added a bounded layout-mode fallback using the existing pypdf dependency.
- Ran the supplied KALOS PDF through the updated extractor. The source hash and 192 physical pages were preserved. Layout mode was selected for 191 pages and the retained page-linked excerpts rose from 19 to 126. Automatic numeric PCI fields remain unavailable on this file.
- Ran the protocol and Workbench regression group against isolated PostgreSQL. All 17 tests passed.

## 2026-12-11 protocol reviews and R1 replay

- Added structured section candidates and explicit visit markers. Heading and visit excerpts link to physical PDF pages and extracted lines. The original score still uses only its defined inputs.
- Added checksummed re-extraction, archived extraction payloads and revision-specific reviews. Verified that an old review stays attached to its archived extraction and a stale review cannot be submitted to the current revision.
- The KALOS audit found 21 candidate section locations and 15 visit references. Tested the workbench flow in Chrome on a synthetic document. All 20 backend and 90 frontend tests in the executed groups passed.
- Replayed original R1 evidence after verifying all 1,260 payload files. Both the budget and PCI robustness CSV files matched the reported artifacts. The operational and exact-edition validation limitations remain recorded.

## 2026-12-11 local participant mapping

- Implemented the Clinical Programming screen and role-scoped endpoints in `frontend/src/v5/ClinicalProgramming.tsx` and `backend/app/clinical_programming.py`. The service validates participant CSVs and rejects trial registry imports. `scripts/clinical_subjects.R` maps DM and derives ADSL treatment dates with admiral. haven reopens both SAS V5 transports and checks every column and value before the download is released.
- Resolved a native R process crash that occurred after writing both output datasets. The Windows environment now passes required processor metadata along with the existing runtime paths. Provider credentials stay outside the R process environment.
- Verified 28 backend checks, 90 frontend checks and the production build. Chrome downloaded the archive as an authenticated owner. Verified archive CRC, the input and all five artifact checksums, and observed and missing treatment dates in the browser download.
- Located the installed Pinnacle 21 Community executable and confirmed file version 4.2.0.5013. Local SDTM validation and report review are the next milestone.

## 2026-12-11 independent validator reports

- Ran the Verisian CORE SQL v1.0.0 source release with `core.py validate -s sdtmig -v 3-4 -mem -of JSON` on the DM XPT downloaded from the synthetic participant test. The report records 153 successful, 395 skipped and 14 issue-reporting rules. It contains 20 reported occurrences.
- Opened the installed Pinnacle 21 Community 4.2.0.5013 application. FDA 2508.1 and SDTM-IG 3.4 validated the same XPT. The workbook records 23 summary rows and 24 occurrences. Pinnacle's completion screen reported 23 generated messages and 290 checks. The original report flags two unavailable licensed dictionaries.
- Implemented authenticated, bounded report import and checksum display. Added tests for malformed reports, grouped XLSX issue rows and record-level field exclusion. Verified both original report files through Chrome and captured the results in `docs/v541-ui`. Normalized results and source digests are in `docs/v541-validator-replay.json`.
- Rebuilt the UI, executed all 90 frontend tests with the installed Chrome executable and passed 36 backend checks. Next, finish and verify live research source pagination and Europe PMC citations.

## 2026-12-11 public search and standards metadata

- Added ClinicalTrials.gov and Europe PMC paging with fixed provider URLs, bounded cursor inputs and deduplication in the results view. ClinicalTrials.gov records now show available study dates, eligibility, outcome measures and locations. Public search retries one transient provider failure and keeps the original evidence timestamp and citation.
- Verified two distinct live pages from each provider using `stroke rehabilitation`. Tested two ClinicalTrials.gov pages in Chrome and saved a live Europe PMC publication from an exact identifier search. See `docs/v541-live-source-paging.json` and the corresponding screenshots.
- Checked the official CDISC Library OpenAPI contract. Added CDASHIG domain, ADaMIG data structure and dated terminology codelist requests through the existing owner-only library gateway. Simulated responses verified the route, version and checksum behavior. Chrome verified the controls and missing-credential state. Live CDISC retrieval still needs an entitled local key.

## 2026-12-11 traceable clinical dataset metadata

- Added a single variable metadata specification for both R transport labels and Define-XML, including date derivation, dataset keys and input origins. Both files use Define-XML context `Other`. The verification manifest checks both XML files and records the mapping specification checksum.
- Downloaded the official CDISC Data Definition Engine schema source at commit `85aa3c4fbb0ecc2c916fd7dc872d781b57630386`. Ran `scripts/verify_subject_metadata.py` against a Chrome export. Both XML files passed the schema and agreed with all 14 DM and nine ADSL transport names, labels and widths.
- Ran the same DM XPT through CORE with and without its Define-XML. The count of rules skipped specifically because Define-XML was absent fell by 28. The metadata run reported 13 issue rows and one engine execution error in `CORE-002001`. The rule requested metadata for absent DMDUR. Recorded the exact report and scope in `docs/v541-define-replay.json`.
- All 13 targeted backend checks and 90 frontend tests passed. Chrome downloaded and verified the expanded archive through the normal authenticated route.

## 2026-12-11 assistant persistence and participant summaries

- Fixed same-timestamp message ordering through an additive PostgreSQL migration. Both streamed and non-streamed chat reads use the sequence. Feedback resolves the completed question that preceded each reply. Older records retain their existing history order.
- Closed direct registry connections at the end of their integration tests. The affected assistant, research API and registry tests passed against PostgreSQL limited to 20 connections. The group reported 131 passes and five Windows symlink skips.
- Added participant summaries overall and by planned arm, and a missing-input listing. The synthetic transfer test verified the overall count, observed and missing ages, median, treatment-date counts and missing-input flags. Native R and backend tests for the workflow passed.
- The authenticated browser downloaded the expanded archive, which passed the metadata and checksum verifier. All 38 baseline workspace checks also passed in Chrome, including 101-row scoring and dynamic animation on the selected data.

## 2026-12-11 development package verification

- The full backend rerun passed 612 tests with the optional SHAP runtime. Six symlink checks skipped because this Windows test process could not create symlinks. The two previous failures were resolved.
- Created and independently verified the development archive. Replayed first-owner setup, clinical export, standards controls and login/logout from a fresh extraction using the bundled Windows Python launcher entry point and the installed runtimes.
- Verified the Compose configuration and the current npm lockfile audit. Docker Desktop was unavailable for live container verification.

Next, connect the existing Research Hub, evidence tools and Clinical Programming workflows into a project-scoped clinical trial lifecycle view. Additional clinical inputs, local biomedical model evaluation and final release acceptance remain open.
