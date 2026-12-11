# Clinical Trial Intelligence Workbench 5.4.1
## Run on Windows
1. Extract the entire ZIP to a short path, such as `C:\CTI\v541`. Open the inner folder containing `START_DOCKER_WINDOWS.bat`. Keep the previous installation and its private configuration in their own folder.
2. Install Python 3.12 with the Windows launcher and start Docker Desktop in Linux-container mode. Wait for the engine to be ready. First-time dependency and image downloads require internet access.
3. Double-click **START_DOCKER_WINDOWS.bat**. Wait for the healthy service message. Open **http://localhost:8000**. Check **http://localhost:8000/api/v1/health** for version **5.4.1**.
4. For a fresh installation, use the private `SETUP_TOKEN` in the generated `.env` to create the first owner. Choose a password of at least 12 characters. Sign in and open or create a project. Select the public registry cohort. The sample fixture is for software checks.
5. To stop, run `docker compose stop` from that folder. To resume, run the launcher again. Existing study records and accounts live in the database and storage volumes.
6. For a native Windows installation, install Python 3.12 and PostgreSQL, run **SETUP_WINDOWS.bat**, **CONNECT_DATABASE_WINDOWS.bat**, then **START_WINDOWS.bat**. The ZIP includes the built interface. Node is needed for frontend development and browser tests.

See [Windows setup and running guide](WINDOWS_SETUP_AND_RUNNING_GUIDE.md) for R, CDISC credentials and the local validator tools. See the [manual testing guide](COMPLETE_MANUAL_TESTING_GUIDE.md) for authenticated, live-source and participant-data checks.

### First workflow
Open **More tools → Data Manager**. Select a study-level CSV or Excel workbook. Choose **Preview and map columns**, select the worksheet if applicable, and map the study identifier to `nct_id` and title to `title`. Preview shows the first five rows. Choose whether to remove identical rows, then **Validate & import**. For a reported row error, expand **Correct source cells before import**, select the source row and column, enter the replacement value, and queue the correction. Validation is repeated on import. The import records changes separately from the original bytes. Imported source bytes are retained. This importer expects one record per study. Patient case reports, individual observations and participant identifiers need a different data model.

Automatic prediction is a preview. In **Prediction Studio**, choose **One study by NCT ID**, **Filtered cohort** or **Entire dataset** and click **Predict now**. Filters use the exact recorded phase/status, ignoring case. Cohort runs process 100 records at a time. Keep the tab open. The status counts show how much was processed. **Stop after this page** preserves completed pages. **CSV** exports the processed run while it is open. Selecting a saved page exports that page. A refresh retains the saved pages on the server and clears the combined in-browser export. The **Evidence** and **PDF** buttons show the displayed page. Always read the model name, branch, source, input coverage and evidence mode.

For ClinicalTrials.gov, enter a query and a maximum in Data Manager. Requests stay within the server import-size limit. A retry with the same query and maximum reuses complete downloaded pages. **Restart from the first registry page** starts a fresh acquisition. The final imported dataset contains the original responses. Results reflect the registry snapshot at acquisition time.

### Protocols and animations
In **Protocol Evidence**, upload a public text PDF and give it a title. The application extracts page-linked evidence on a worker thread. Limits are 25 MiB, 400 pages and 2 million extracted PDF characters, subject to the server upload limit. Importing the same bytes twice in the same project and version family reopens the existing document. Review candidate fields and quotations. When correcting a field, enter its page in the source-page box, for example `{"enrollment": 12}`. These citations are saved with the review. The fixed-reference PCI panel shows coverage and the possible complete score when inputs are missing. A study-ID match alone cannot verify a rated revision.

For scanned pages on native Windows, install Tesseract and put its executable on PATH. From the project folder run `.venv\Scripts\python -m pip install -r requirements-ocr.txt`. Set `CTI_PROTOCOL_OCR=1` in the environment used to launch the backend and restart. OCR runs locally on pages with little embedded text. Inspect OCR against the source page. Standard Docker setup uses embedded PDF text. The optional OCR runtime needs an image with both Tesseract and the optional Python packages.

Open **Science Studio** with no study selected to see cohort scenes. Select a trial to see study-level content. Use the step controls to inspect values and the caption beneath each scene. A dataset with sparse fields will produce fewer evidence scenes. Manual biological illustrations are educational. For official data values use the evidence scenes.

## Test every application section
For a quick Prediction Studio check, import 101 rows and compare the preview with **Entire dataset**. The preview processes the first 100. The full-cohort CSV should include study 101 exactly once and identify the same saved model on every row. Each batch verifies and loads the model once. Keep the tab open until the full export finishes.

Use a separate test project and public or synthetic files. The table lists manual acceptance checks. The automated browser runner also opens every listed route and checks critical workflows. External integrations require separate configuration.

| Section | Test action | Expected result |
|---|---|---|
| Overview | Filter by phase, customize graphs, apply, reorder and reopen. Repeat at 390, 768 and 1366 px. | Controls stay reachable. Phase/status govern graphs and tables. Search applies to study rows. |
| Overview → Clinical tables | Open disposition and completeness, inspect a missing-field listing and export characteristics. | Source, included and excluded counts reconcile. Exports identify source and filters. |
| Studies | Search an NCT ID, open it, select a second study and compare. | IDs, titles, dates, PCI components and missing fields belong to the selected records. |
| Prediction Studio | Import at least 101 rows. Compare preview, study 101, filtered and complete runs. Export CSV. | Preview covers 100, selected mode scores the target, and complete export has one row for each matching trial. Inspect blocked/unavailable counts in strict pretrial mode. |
| Protocol Evidence | Upload a long document, re-upload it, inspect source pages, record a correction as owner/reviewer and compare two revisions. | Re-upload returns the same ID. Evidence identifies pages. Corrections and version comparisons retain provenance. |
| Scenarios | Open a study, alter one supported input and compare with the baseline. | Scenario inputs and model scope are identified. The original study remains available. |
| Models | Inspect active duration and phase models. In a disposable project, activate an approved alternative and reopen. | Identity, training source and metrics are visible. The project remembers the owner selection. |
| Assistant | Run all three **Ask about this dataset** questions. Compare counts to Clinical tables and look up an NCT ID. | The local lookup works without a provider. For optional provider chat, test a grounded question and a disconnected-provider error separately. |
| Settings | Inspect model quality and source identity. In authenticated mode test password reset using a configured test mailbox. | Quality results identify their cohort. The reset link is single use and the new password works. |
| Science Studio | Compare enrollment-only, dated and sparse inputs. Switch study and dataset. Play, pause, save draft, reload and export. | Values and captions follow their source. The study ID changes and missing values stay explicit. |
| Research home | Follow the shortcuts to the registry and study workspace. | Shortcuts open the indicated section in the same project. |
| Research sources | Search ClinicalTrials.gov, load another page and open a trial. Search Europe PMC and save a publication. | Unique records, source attribution and the saved citation appear. Network failures produce an understandable status. |
| Saved library | Save a supported source, reopen the tab and reload. | The entry belongs to the current project and opens the original source. |
| Research Hub | Request study evidence and inspect similarity results. | Results name the selected study and comparison population. |
| Complexity Lab | Inspect a record with a missing component and one with a reported zero. | Coverage distinguishes missing fields from observed zero burden. |
| Formula Studio | Change a supported input and compare displayed component arithmetic. | The displayed method and weights account for the score. |
| Experiments | As owner, run readiness before training. Use an eligible cohort for a real run. | Readiness flags inadequate data. Completed experiments retain training source and metrics. |
| Validation Lab | Open duration, risk and phase evaluations. | Denominators, units and evaluation splits remain distinct. |
| Phase Academy | Select two different phases and use the lesson navigation. | The lesson changes to the selected phase. |
| Phase Model | Apply the approved classifier to an eligible study. | The output identifies its task, model and predicted class or gives an unavailable reason. |
| Data Manager | Try CSV, Excel, flat JSON, Parquet, paste and an allowed public HTTPS link. Try an invalid date and a duplicate ID. Interrupt a registry import after one page and retry. | Valid inputs retain provenance. Invalid rows produce actionable errors. Only complete registry pages are reused. |
| AI Pipeline | Select a study with a saved prediction, then switch studies. | Evidence and model branch follow the current study. |
| Trial Timeline | Compare exact and partial start/completion dates. | Dates preserve source precision. Estimated dates are identified. |
| Explainability | Compare a constant baseline and a model with feature contributions. | Feature contributions appear only when supplied by the selected model. |
| Recruitment | Inspect a study with actual enrollment and one with only planned enrollment. | Labels preserve the distinction. Missing recruitment history stays unavailable. |
| What-If Lab | Change one scenario input, then restore the original. | Baseline and scenario are labelled separately and show their inputs. |
| Data Fusion | Open a study supported by a composite model. | Component information corresponds to the model returned for that study. |
| CDISC Standards | Check catalog, SDTM, CDASH, ADaM and dated terminology controls with the owner account. | An entitled key returns the selected metadata and source checksum. The missing-key state provides setup guidance. |
| Clinical Programming | Use the synthetic participant CSV to generate DM, ADSL, Define-XML and summary exports. Import the original CORE or Pinnacle 21 report. | The export passes its offline verification. The report shows original findings and limitations. |
| Access Control | Test owner, researcher, reviewer and viewer accounts. Try a write as viewer and a cross-project lookup. | Only authorized actions succeed. Project data stays scoped. |

### Automated checks
For backend tests, point `TEST_DATABASE_URL` at a **disposable PostgreSQL database**. The tests create and release isolated schemas. In the project folder:

```powershell
py -3.12 scripts\setup.py --dev
.\TEST_WINDOWS.bat tests reviewer_validation
```

For frontend tests and a production build, use Node 22 in the `frontend` folder:

```powershell
npm ci
npx playwright install chromium
npm test
npm run build
```

For a live browser run, start a separate **loopback-only development installation** with `APP_ENV=development`, `AUTH_MODE=local`, a test PostgreSQL database and separate storage. Keep deployment accounts in session mode. With its project picker available, run from the project root:

```powershell
$env:CTI_TEST_URL='http://127.0.0.1:8000'
$env:CTI_TEST_REPORT="$PWD\browser-results.json"
node scripts\test_workspace.cjs
```

The browser check imports 101 synthetic records and writes prediction history in that test project. Its result is evidence about application behavior. For an installed Edge browser, set `CTI_CHROMIUM_PATH` to its executable instead of installing Chromium.

### Model comparison and backup
Run `python -m scripts.compare_development_v53 --output development-rerun.json` from the project folder with the research dependencies installed. Choose a fresh output filename. Compare against `docs/v540-development-comparison.json`. These are retrospective development comparisons on known tuning partitions. Read the separate duration, risk and phase metrics. The shipped model choices preserve the approved artifacts.

To test restoration, stop application writers, back up PostgreSQL with `pg_dump -Fc`, and copy the matching study file storage, protocol originals, artifacts, results and private configuration. Restore the database with `pg_restore` into a new empty test database, restore its matching files, and start a separate instance pointing to them. Compare a dataset checksum, a saved prediction and a reviewed protocol with the originals. Never run a restore rehearsal against your working database.

### Troubleshooting
- **No prediction** — select a genuine dataset, verify the active approved model and check the row's input coverage. Strict pretrial mode needs feature timestamps.
- **Registry import stops** — retry the same query and maximum. If a saved page token expired, select restart. Narrow the query if it exceeds the byte limit.
- **PDF has little text** — inspect the original page, then enable local OCR if required. Review every OCR-derived value.
- **Reset email or provider chat unavailable** — verify mail/provider configuration in the installation's private settings. Dataset lookup requires neither.
- **Large run appears slow** — check the processed count and keep the tab open. The prebuilt 3D renderer is loaded when a 3D view is opened.

