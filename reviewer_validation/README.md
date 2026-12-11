# Reviewer validation and collection tools

## Use the workbench and forms

Launch the workbench with `START_DOCKER_WINDOWS.bat` as documented in the project run guide. Open `reviewer-forms.html` in a modern browser for the capacity calculator, standard and AI-assisted review observations, and independent PCI ratings. The form generates CSV locally and stores no submissions on a shared service. For the exact-version assessment the browser hashes the selected protocol PDF and compares it with the assigned hash before enabling CSV export.

The Excel workbooks are under `forms/` in the delivery ZIP. The capacity workbook calculates whole review slots and reviews per 100 from measured inputs. Save separate files for each reviewer, or use the HTML form for single observations. The coordinator can convert completed Excel sheets to CSV with `python reviewer_validation/form_to_csv.py completed.xlsx completed.csv`. Fill row 6 onward and retain the headings on row 5.

## Run the measured workflow evaluation

1. Assign reviews to the standard and AI-assisted modes before collecting outcomes. Record the assignment method, reviewer roles, review order, and any prior exposure to the same trial. For a paired comparison retain the same assignment ID.
2. Record person-minutes actually spent. For each detected issue have an independent adjudicator record whether it was actionable, what action followed, and whether an alert was unnecessary. Describe actionability and the follow-up period before starting the study.
3. Record actual spare working hours, incoming trials, minutes per attendee and attendance by site and week. Published benchmark times can inform scenarios. Such scenarios belong outside measured-capacity files.
4. Merge completed CSVs with one header and use the import command. The import computes review capacity, mode-specific times and counts, and paired differences. Randomization, complete follow-up and adjudication records are needed for claims about intervention benefit.

```powershell
python reviewer_validation/Risk_Capacity_Validation.py import-measured measured-capacity.csv actionability.csv workflow-results.json
```

## Run an independent PCI assessment

Send each reviewer only the blinded assignment CSV or the assigned subset, `reviewer-forms.html`, and the empty expert form. Keep the study-team abstraction sheet, calculated PCI values and returned ratings on the coordinator side. The reviewers work independently. Prefer at least two qualified reviewers on every protocol. Use the public document URL and SHA-256 in the assignment, with the archived copy available locally if the upstream document changes.

A separate abstractor enters the PCI components and the PDF page supporting each value using `PCI_Protocol_Abstraction_Template.csv`. For eligibility, count explicitly listed criteria at the top level and document the interpretation of nested rules. For text complexity, apply the project's eligibility mean-words-per-sentence measure and cite source pages. Define arms, endpoints and planned enrollment from the same file. Leave unavailable components blank. The importer rejects mismatched assignment hashes and duplicate reviewer rows.

```powershell
$r = 'reviewer_validation/results'
python reviewer_validation/PCI_Expert_Validation.py analyze "$r/Protocol_Version_Manifest.csv" blinded-ratings.csv protocol-inputs.csv pci-results.json
python reviewer_validation/PCI_Expert_Validation.py audit-external external-revision-linkage.csv external-revision-audit.csv
```

Separate templates preserve Minnesota review measurements and 3CTN, Willigers, and Italian OPAL linkage evidence. An attested external match must still be checked against the original rating source and dated PDF. The tools preserve each source's original rating scale.

## Reproduce the risk and protocol experiments

The bundled CSVs and lock are ready to read. Create a fresh analysis directory before fitting again. Commands below are run from the project root. Historical inputs require the already pinned ClinicalTrials.gov history archive. Public PDFs can be reacquired with the collector. The downloaded sponsor documents stay in the local evidence directory and are identified by checksum.

```powershell
python -m pip install -r requirements-research.txt
python -m pip install pymupdf==1.26.7
$prior = 'Clinical_Research_Evidence/09_Validation_Results/Public_Validation/results'
$archive = 'V5.3.1_Review_Evidence/archive'
$baseline = 'V5.3.1_Review_Evidence/verified-independent/baseline.json'
$output = 'reviewer-validation-rerun'
New-Item -ItemType Directory -Path $output
python reviewer_validation/Risk_Capacity_Validation.py prepare $archive "$output/Historical_Training_Development.jsonl"
python reviewer_validation/Risk_Capacity_Validation.py lock $prior $output
$sha = (Get-FileHash "$output/Risk_Capacity_Lock.json" -Algorithm SHA256).Hash.ToLower()
python reviewer_validation/Risk_Capacity_Validation.py evaluate $prior $baseline $output --lock-sha256 $sha
python reviewer_validation/protocol_sample.py $output
python reviewer_validation/evidence_templates.py $output
```

Use the results and blocker report for the distinction between retrospective model performance, scenario assumptions, and independent human assessments still to collect.
