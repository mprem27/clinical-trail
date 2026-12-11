# Manual testing guide

This is the V5.4.1 checkpoint guide. The sessions below were run in Chrome against a disposable PostgreSQL database. The remaining baseline pages have manual checks in RUN-AND-TEST.md. Extending this guide to each individual control remains part of release acceptance.

## V541-AUTH-01 · First-owner setup

- **Prerequisite.** Start a new installation in session mode with a disposable database and local storage. Open the URL reported after startup.
- **Steps.** In **Set up your workbench**, enter a name, an email such as owner-v541@example.invalid, a password of at least 12 characters and the private **Setup token** for the test instance. Select **Create owner account**. In **Projects**, enter Release QA in **Project name** and submit **Create project**.
- **Expected and observed.** The owner opens the new project's Overview. Both the tab title and visible page use the workbench name. The health API reports the internal version. Pass when the workbench opens and its visible branding contains no application release number.
- **Evidence.** See docs/v541-ui/owner-setup.png and docs/v541-ui/overview.png. The owner setup image was captured with the form empty.
- **Troubleshooting.** If **Welcome back** appears, the database already has an owner. Use a fresh database to test first-owner setup.

## V541-CDISC-01 · Missing CDISC credential

- **Prerequisite.** Sign in as the owner. Use a test installation with an empty CDISC_API_KEY.
- **Steps.** Open **More tools**, then **CDISC Standards**. Select **SDTM domain** in **Metadata type**. Enter 3.4 for **SDTMIG version** and DM for **Domain code**. Select **Retrieve metadata**.
- **Expected and observed.** The page displays instructions to set CDISC_API_KEY in the server configuration. It keeps the chosen version and domain. Pass when the message appears without a JSON metadata response or underlying credential. See docs/v541-ui/standards-setup.png.
- **Troubleshooting.** Confirm that the backend is serving the latest frontend build. The official browser link is available when the local key is unavailable.

## V541-CDISC-02 · Authorized metadata retrieval

- **Prerequisite.** Use a local test installation with an entitled CDISC_API_KEY entered in its private .env. Restart the backend.
- **Steps.** In **CDISC Standards**, select **Product catalog**, then **Retrieve metadata**. Open **Source checksum and JSON**. Repeat for **SDTM domain** with 3.4 and DM.
- **Expected.** The workbench shows the provider source, retrieval time and checksum. The metadata is readable as JSON. Pass when both results match the requested CDISC resource. The backend integration test reproduced this with simulated provider responses. The live credential path awaits execution.
- **Troubleshooting.** Check provider entitlement if the key is rejected. Check the guide version and case of the domain if the resource could not be found.

## V541-AUTH-02 · Sign-out and sign-in

- **Prerequisite.** Complete V541-AUTH-01.
- **Steps.** Select **Sign out** in the workspace. Attempt the standards route without a session. On **Welcome back**, enter the test address and an incorrect password, then select **Sign in**. Replace it with the correct password and repeat.
- **Expected and observed.** The private API returns HTTP 401 after logout. The invalid password displays an error. With the correct password, the existing project appears. Pass if all three outcomes match.
- **Troubleshooting.** A local development instance in AUTH_MODE=local bypasses the account screen. Use session mode for this test.

## V541-REG-01 · Live exact registry lookup

- **Prerequisite.** Open a project in the installed workbench. The backend needs network access to ClinicalTrials.gov.
- **Steps.** Open **More tools**, then **Research sources**. Keep **ClinicalTrials.gov** selected. Enter NCT04609904 in **Research search query** and select **Search source**. Open **Registry details** in the returned record.
- **Expected and observed.** One matching record displayed Phase 3, completed status and AstraZeneca sponsorship. Enrollment, conditions, interventions and source availability appear when reported. Confirm the NCT identifier by opening the original registry link. See docs/v541-ui/registry-lookup.png.
- **Troubleshooting.** Check the NCT ID and retry if the source is temporarily unavailable. Use the official registry page to compare values if an amended entry has changed since the recorded check.

## V541-REG-02 · Public source pages and saved citations

- **Prerequisite.** Open a project as an owner or researcher. Give the backend network access to the two public sources.
- **Steps.** In **Research sources**, search ClinicalTrials.gov for `stroke rehabilitation`. Select **Load more results** and inspect the returned NCT IDs. Select **Europe PMC**, search for `EXT_ID:38773058` and select **Save evidence** on the returned publication.
- **Expected and observed.** The new registry page adds distinct records. The publication links to Europe PMC and its control changes to **Saved**. The direct API replay also verified consecutive Europe PMC cursor pages with `stroke rehabilitation`. See `docs/v541-ui/registry-second-page.png`, `docs/v541-ui/europe-pmc-discovery.png` and `docs/v541-live-source-paging.json`.
- **Troubleshooting.** A source can return fewer pages for a narrow query. If a public source times out, retry the current search. Results already shown remain available for review.

## V541-CDISC-03 · CDASH, ADaM and terminology controls

- **Steps.** In **CDISC Standards**, select **CDASH domain** and check version 2.1 and VS. Select **ADaM structure** and check version 1.2 and ADSL. Select **Controlled terminology codelist** and check the SDTM standard, publication date and codelist code. Submit each type.
- **Expected and observed.** In the isolated credential-free installation, all three forms show instructions to configure `CDISC_API_KEY`. An authorized installation should instead show the retrieved metadata, source and checksum. See `docs/v541-ui/standards-terminology.png`.

## V541-PROT-01 · Protocol extraction and review

- **Prerequisite.** Open a test project as an owner or researcher.
- **Steps.** Open **Protocol Evidence**, enter a title and paste the illustrative protocol text from `scripts/test_v541_session.cjs`. Select **Extract & save evidence**. Open **Inclusion criteria · page 1**, then **Visit references**. Select **Re-extract stored document**, enter a **Review rationale** and select **Record review**.
- **Expected and observed.** The page shows the quoted eligibility text and visit markers. Repeated extraction of the same bytes reports the same result. The review records the chosen status. See `docs/v541-ui/protocol-outline.png`.
- **Troubleshooting.** A text-only sample belongs to page 1. Use a text PDF to verify physical pages and configure local OCR separately for scanned pages.

## V541-CLIN-01 · Generate participant mapping drafts

- **Prerequisite.** Configure the native R executable and its package library. Sign in as an owner or researcher in a test project.
- **Steps.** Open **More tools**, then **Clinical Programming**. Select **Download participant template** to inspect the column names. Upload `data/sample/clinical-subjects-synthetic.csv` and select **Generate DM and ADSL drafts**. Extract the downloaded ZIP. Repeat with a study registry CSV to check input protection.
- **Expected and observed.** The archive contains DM and ADSL CSV, XPT and Define-XML files, `participant-summary.csv`, `missing-inputs.csv`, `r-runtime.csv` and `manifest.json`. The summary contains three participants, two observed ages and a median of 49.5 years. The third participant has different planned and actual treatment values. The listing flags the second participant's missing treatment start. The registry CSV returns a template error. See `docs/v541-ui/clinical-programming.png`.
- **Troubleshooting.** Restart the backend after changing `CLINICAL_RSCRIPT` or `CLINICAL_R_LIBRARY`. Use the bundled synthetic CSV for smoke tests and select the installed R library that contains haven and admiral.

## V541-CLIN-02 · Review actual standards validation reports

- **Prerequisite.** Export `dm.xpt` in V541-CLIN-01 and follow the Windows validator steps. Keep the CORE JSON and Pinnacle 21 XLSX files from the same synthetic input.
- **Steps.** In **Clinical Programming**, open **Independent validation report**, select **CDISC CORE** and import the JSON file. Review the outcomes, dataset rules, occurrence counts and checksum. Change the **Validator** to **Pinnacle 21 Community** and import its XLSX file. Open the original workbook separately for its record-level details.
- **Expected and observed.** CORE v1.0.0 reports 14 issue summary rows, 20 occurrences, 153 successful rules and 395 skipped rules on the recorded input. Pinnacle 21 Community 4.2.0 reports 23 issue summary rows and 24 occurrences. Its desktop summary counted 23 generated messages. Chrome displayed the reported dictionary configuration limitations. Runs using another engine or terminology release may produce different counts. See `docs/v541-validator-replay.json`, `docs/v541-ui/clinical-core-report.png` and `docs/v541-ui/clinical-p21-report.png`.
- **Troubleshooting.** Keep the validators' original format. CORE raw JSON output omits the standard report sections and Pinnacle 21 CSV does not contain the XLSX workbook sheets. If rules were skipped, check the original validator configuration and required metadata and dictionaries.

## V541-CLIN-03 · Verify Define-XML and its transport dataset

- **Prerequisite.** Use the normal V541-CLIN-01 download, the local CORE Python environment and the pinned public Define-XML schema from the Windows guide.
- **Steps.** Run `scripts/verify_subject_metadata.py` on the archive. For the SDTMIG check, place `dm.xpt` and `dm-define.xml` in the same test folder and pass the XML file to CORE with `-dxp`.
- **Expected and observed.** The verification reads both XML files and matches their variables, labels, widths and filenames to the SAS transports. CORE reports Define-XML version 2.1.0. The retained result includes the remaining rule findings and one execution error. See `docs/v541-define-replay.json`.
