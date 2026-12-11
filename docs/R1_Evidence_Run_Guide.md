# Run the R1 evidence update on Windows

## Start the workbench

Extract `Clinical_Trial_Intelligence_Latest_Updated_Project.zip` to a clean directory. Do not extract it over a working installation. Start Docker Desktop, enter the extracted project directory, and run `START_DOCKER_WINDOWS.bat`. Open [the local workbench](http://localhost:8000). On a first run, use the setup token generated in the local `.env` to create the owner account. For native Python 3.12 and PostgreSQL, use `SETUP_WINDOWS.bat` and `START_WINDOWS.bat`.

Open **Data Manager → Reviewer protocol evidence → Expanded R1 research evidence**. Select a cohort and 5, 10, or 20 reviews per 100. The workbench serves aggregate evidence produced by the analysis. The raw bundle is optional at startup. The original frozen prediction model remains active. Candidate refits are evaluated offline.

## Configure the environment

The included `.env.example` documents the same application options as the existing release. Docker uses the credentials generated locally. Native startup needs `DATABASE_URL` for an existing PostgreSQL database, `AUTH_MODE=session`, and a private setup token. The application uses `STORAGE_DIR` and `FRONTEND_DIST` for local storage and the compiled frontend. API keys and email verification settings are optional for this workflow. Keep `.env`, database credentials and tokens private. Set `TEST_DATABASE_URL` to a disposable PostgreSQL instance for the full integration suite.

## Verify and import the original archive

Original filename `R1_Clinical_Trial_Evidence_Data.zip`.

SHA-256 `f926c906c63b010c88e2e4982f92f41f8421090275feb665aa0e67557b4446e3`.

```powershell
Get-FileHash .\R1_Clinical_Trial_Evidence_Data.zip -Algorithm SHA256
python reviewer_validation/import_r1_evidence.py .\R1_Clinical_Trial_Evidence_Data.zip
```

The importer verifies path safety, CRC and every listed hash before writing `research_data/r1-2026-11-29`. It preserves the original archive. Use a fresh alternate `--destination` path when comparing versions. Keep the attribution and original guide in the extracted archive. The historical compilation is Anamnesis Data's Clinical Trials Version History, based on ClinicalTrials.gov, revision `3ed2eaf4a29e318030e95da1dd7b5b664fe9db12`. Its compiled history is under CC BY-NC 4.0 and distribution of sponsor PDFs may have separate restrictions. The original bundle is kept separate from the releases.

## Run analyses and tests

```powershell
python -m pip install -r requirements-r1.txt
python reviewer_validation/evaluate_r1.py --output research_data/r1-results
python reviewer_validation/export_r1_workbench.py research_data/r1-results frontend/src/components/r1WorkbenchEvidence.json
Push-Location frontend
npm ci
npm run build
Pop-Location
python -m pip install -r requirements-dev.txt
python -m pytest -q --noconftest tests/test_pci.py tests/test_review_workload.py reviewer_validation
```

The evaluation checks that each selected feature was designated a predictor and came from a strictly pre-start snapshot. The training comparison fits two offline logistic candidates with eventually observed labels, selects on 2021 average precision and evaluates the 2022–2023 comparison on matched resolved outcomes. Treat these as retrospective results. The hourly workload scenarios implemented in the prior release remain separately available. Use the batch replay CSV for the fixed per-100 analyses and the statistical intervals. Use `pytest -q tests reviewer_validation` against a disposable test database for full integration.
