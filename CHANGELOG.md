# v5.4.1 — development

- Created an independent development checkout from the verified v5.4.0 release.
- Standardized the application name and removed the release label from the workspace and preview.
- Added optional backend-only credential placeholders for Hugging Face and CDISC Library.
- Added a CDISC Standards page for the product catalog and SDTMIG domain metadata through the backend.
- Replayed the frozen duration and risk benchmark with confidence intervals and explicit 5, 10 and 20 reviews per 100 screened.
- Updated the dependency lockfile with compatible versions addressing advisories for cross-spawn, follow-redirects and Vite.
- Extended ClinicalTrials.gov search with an exact NCT lookup and source-linked phase, recruitment status, enrollment, sponsor, conditions, interventions, results and document availability.
- Added layout-mode PDF extraction for pages with substantial word fragmentation, retaining physical page references and the source file hash.
- Added protocol section previews, explicit visit references and re-extraction revisions with separately retained human reviews.
- Reproduced the R1 review-budget and PCI sensitivity tables from verified evidence inputs.
- Added an authenticated local participant CSV workflow for DM and ADSL mapping drafts, SAS V5 transport round-trip verification and a checksummed download.
- Added independent validation report import for CORE JSON and Pinnacle 21 Community XLSX. The view preserves validator outcomes and configuration limitations and displays aggregate findings with a source checksum.
- Added paginated ClinicalTrials.gov and Europe PMC search, source-linked literature bookmarks and additional registry details for study dates, eligibility, outcomes and locations.
- Added versioned CDASH domain, ADaM structure and controlled terminology requests to the CDISC Standards screen.
- Added matching Define-XML 2.1 research drafts to DM and ADSL exports and verified their schema, transport labels and variable widths.
- Added a participant table by planned arm and a missing-input listing to the clinical programming archive.
- Fixed persisted assistant message order and feedback question selection when timestamps match.

# v5.4.0 — 6 December 2026

- Added data previews and corrections, resumable registry imports, full-cohort prediction, page-linked protocol evidence and dataset-driven visualizations.
- Verified the packaged application with a disposable database, 38 browser checks and a backup restoration.

# v5.0.0 — 9 October 2026

Separate v5 release preserving the v4 copy. Adds project/session roles, durable chat, more imports, approved saved-model inference independent of candidate training, activation/rollback, source-linked protocol review, prediction evidence and trial-journey animation. Includes actual fitted artifacts, nine duration branches, research model cards, prebuilt UI and a 28-page operating guide. See docs/RELEASE_V5_VERIFICATION.md for measured checks and untested integrations.

---

# v3.0.0 · 2026-10-08

- Added deterministic Extra Trees and Random Forest duration/risk branches, validation-only recommendation, reliability/scatter diagnostics and phase subgroups.
- Added separate temporal phase classifier and animated Phase Academy with quiz and reduced-motion support.
- Added 800 authentic registry records, preserved raw responses/checksums and offline replay/downloader.
- Added starter loader, readiness endpoint, model selector, evidence downloads and installation diagnostics.
- Included actual retrospective model example artifacts and detailed reproduction/upgrade guidance.
- Hardened Unicode/punctuation phase redaction and calendar-day duration splitting during review.

# v2.0.0

- Replaced heuristic risk output with actual trained model artifacts and explicit unavailable states.
- Added immutable dataset registry, validation, provenance, Parquet and ClinicalTrials.gov ingestion.
- Added AACT flat-file verification and canonical extraction with strict record validation.
- Added temporally separated, outcome-purged structured/text/multimodal experiments and reproducible evidence.
- Added exact linear explanations, model threshold and cohort-membership disclosure.
- Added optional real SHAP, pinned BioBERT embedding and Cox survival modules.
- Built a responsive six-screen React workspace, comparison, scenario controls and exports.
- Added server-only OpenAI Responses assistant and optional shared-token API protection.
- Added prebuilt UI, Windows/Unix launchers, Docker, CI and complete operating documentation.

No scientific performance is claimed from bundled fixtures or software tests.
