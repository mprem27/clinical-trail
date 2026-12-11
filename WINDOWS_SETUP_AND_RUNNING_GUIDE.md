# Windows setup and running guide

This guide covers the current V5.4.1 development checkpoint. Development folder is C:\Users\malep\Documents\ChatGPT\project\Clinical-5.4.1.

## Open the project

Open Windows PowerShell and change into the project.

```powershell
Set-Location -LiteralPath 'C:\Users\malep\Documents\ChatGPT\project\Clinical-5.4.1'
py -3.12 --version
node --version
```

The development host reported Python 3.12.10, Node 22.23.3, PostgreSQL 18, R 4.6.1 and Chrome 159. Docker is an optional launch path.

## Native installation

1. Run `.\SETUP_WINDOWS.bat`. This invokes the bundled Python setup script and creates a project-local virtual environment. For development tests run `py -3.12 scripts\setup.py --dev`.
2. Start PostgreSQL and run `.\CONNECT_DATABASE_WINDOWS.bat`. Use a database intended for this installation. Follow the prompts to enter connection details. The application stores the database configuration in the local `.env`.
3. Run `.\START_WINDOWS.bat`. Open [the workbench](http://localhost:8000) after the service starts. The [health endpoint](http://localhost:8000/api/v1/health) reports the internal release.
4. If the first-owner setup screen appears, enter a name, email and server-generated setup token. Copy the token privately from the project's `.env`. Choose a password with at least 12 characters. Create your owner account and then create a project.
5. To stop the native service, press Ctrl+C in its terminal. For a restart run the same launcher. Keep the database and its associated workbench storage for recovery.

For a new Docker installation, use `.\START_DOCKER_WINDOWS.bat` with Docker Desktop running. The usual URL is the same. Stop the services with `docker compose stop`.

## Frontend development

```powershell
Set-Location frontend
npm ci
npm run build
```

Run the backend from the project folder. The prebuilt interface is served by the same local HTTP service. For frontend development with Vite, start `npm run dev` from the frontend folder and use the URL the console prints.

## R and optional credentials

Use the installed Rscript to check the selected local R library.

```powershell
$env:R_LIBS_USER = Join-Path $env:LOCALAPPDATA 'R\win-library\4.6'
& 'C:/Program Files/R/R-4.6.1/bin/Rscript.exe' --vanilla -e '.libPaths(); print(sapply(c("dplyr","haven","ggplot2","admiral","metacore"),requireNamespace,quietly=TRUE))'
```

The existing frozen research models are bundled. In **Models**, inspect the artifact ID and training source before scoring. The current CDISC Standards page uses the server-only `CDISC_API_KEY` when the account has active API access. Paste it into the project's private `.env` in a local editor and restart the server. `HF_TOKEN` is reserved for the local model integration. Enter neither value into the browser.

To enable **Clinical Programming** in the native installation, set `CLINICAL_RSCRIPT` to the full path of your Rscript executable and set `CLINICAL_R_LIBRARY` to the library from the package check. For example, an R 4.6 installation uses `C:/Program Files/R/R-4.6.1/bin/Rscript.exe` and the `R/win-library/4.6` folder under your local application data. Restart and follow V541-CLIN-01 in the manual guide. Both haven and admiral must load from the configured library.

## Local standards validators

For the CORE SDTM smoke test, get the [tagged SQL engine source](https://github.com/verisianHQ/cdisc-rules-engine/releases/tag/v1.0.0) and use a separate environment in its extracted folder. Export `dm.xpt` from the bundled synthetic participant CSV and place it in a dedicated input directory. Use the release's temporary database option for this test. The SQL engine's dedicated database is separate from the Workbench database.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe core.py validate -s sdtmig -v 3-4 -d 'C:\path\to\dm-inputs' -mem -of JSON -o 'C:\path\to\dm-core-report'
```

For Pinnacle 21 Community, use the installed **Validator**, select **SAS Transport (XPORT)** and choose the standard and configuration appropriate for the data. The smoke test used **SDTM-IG 3.4 (FDA)** with the same synthetic `dm.xpt`. Retain the original XLSX for configuration information and record-level review. Use V541-CLIN-02 to import each report. [Pinnacle 21 Validator instructions](https://help.pinnacle21.certara.net/en/articles/9800250-using-p21-community)

To verify the XML metadata, keep the relative directory tree from the [pinned CDISC schema source](https://github.com/cdisc-org/data-definition-engine/tree/85aa3c4fbb0ecc2c916fd7dc872d781b57630386/schemas) intact. From the Workbench folder, use the CORE environment's Python interpreter so `xmlschema` and `pyreadstat` are available.

```powershell
& 'C:\path\to\core\.venv\Scripts\python.exe' scripts\verify_subject_metadata.py 'C:\path\to\clinical-subject-mapping.zip' --schema 'C:\path\to\schema-source\schemas\define\2.1\define2-1-0.xsd'
```

For a separate CORE SDTMIG check, extract `dm.xpt` and `dm-define.xml` to the same test directory. Add `-dxp 'C:\path\to\dm-inputs\dm-define.xml'` to the CORE command. Use the research drafts with context `Other`. Submission metadata and any required study-level documents depend on the specific trial and receiving authority.

## Troubleshooting

- **No database connection.** Check the PostgreSQL service and the database configured for this folder. Avoid printing the connection string in test logs.
- **Port already in use.** Stop the previous workbench or configure a distinct `API_PORT` for this installation.
- **No CDISC metadata.** Check the API entitlement and local key and restart the backend. The Standards page also links to the official standards browser.
- **R packages unavailable.** Compare the R executable and the library paths shown by the verification command. RStudio can use a different R executable.
- **Older browser interface.** Build the UI from the current project and restart the backend using this folder.
