# Workbench architecture

The browser uses React, TypeScript and Vite. The public FastAPI gateway owns session handling, project authorization, settings and route dispatch. The project research API uses SQLAlchemy with PostgreSQL and project-scoped file storage. Public source records and approved model artifacts retain checksums. Each prediction retains dataset and model identities. Candidate training is a separate research operation.

| Layer | Implementation to inspect |
|---|---|
| Workspace and navigation | frontend/src/App.tsx and frontend/src/v5/PlatformGate.tsx |
| Gateway, account, role and audit operations | backend/app/platform.py and backend/app/v52.py |
| Research routes and cohort API | backend/app/main.py and backend/app/v521_routes.py |
| Data ingestion | backend/app/services/data_service.py and clinicaltrials_service.py |
| Protocol extraction and review | backend/app/v5_protocol.py and backend/app/services/protocol_service.py |
| Saved inference and model approval | backend/app/v5_inference.py and src/clinical_trial_intelligence |
| Reviewer evidence and scientific scripts | reviewer_validation, examples and docs |
| Science Studio and source data | frontend/src/v5205 and backend/app/science_studio.py |
| Participant mapping | frontend/src/v5/ClinicalProgramming.tsx, backend/app/clinical_programming.py, backend/app/services/clinical_programming.py and scripts/clinical_subjects.R |
| Setup and dependency controls | scripts, requirements files, compose configuration and frontend/package-lock.json |

The clinical programming route accepts a de-identified one-study participant CSV. It validates the input schema, runs a fixed local R script with a bounded working directory and time limit, verifies both outputs with haven and returns a ZIP. Temporary datasets are deleted after the response is prepared. The project audit stores only record counts and digests. Registry records remain a separate study-level source.

The participant exports share versioned variable metadata in `configs/clinical_subject_variables.csv`. The R transport writer uses its variable labels. `backend/app/services/clinical_define.py` builds one Define-XML file per dataset with the supplied study ID, dataset scope, expected variable metadata and documented derivations. The manifest binds both XML files to the archive outputs. `scripts/verify_subject_metadata.py` checks the original hashes, CDISC schema, transport links, labels and widths offline.

R computes the participant table from the same DM rows used for transport. The table retains age missingness and separates an unknown sex value from a blank source field. The missing-input listing remains in the local download. Chat messages use a PostgreSQL insertion sequence for reliable ordering between records with identical timestamps. Records from prior releases preserve their previous timestamp ordering.

Independent validators run outside the Workbench. `backend/app/services/clinical_validation.py` reads CORE JSON and Pinnacle 21 XLSX summaries with file, decompression and row limits. It leaves record-level details in the original report. The browser gets aggregate findings, validator scope and the input checksum. The database audit retains the source type, checksum and counts.
