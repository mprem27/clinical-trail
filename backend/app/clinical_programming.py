"""Authorized participant-data programming endpoints."""
from threading import BoundedSemaphore
from typing import Literal

from fastapi import FastAPI, File, HTTPException, Request, Response, UploadFile
from starlette.concurrency import run_in_threadpool

from .services.clinical_programming import (
    ClinicalInputError, ClinicalRuntimeError, FIELDS, MAX_BYTES, build_subject_bundle, find_rscript,
)
from .services.clinical_validation import MAX_REPORT_BYTES, ValidationReportError, summarize_validation_report


def attach_clinical_programming(app: FastAPI) -> None:
    config = app.state.settings
    slots = BoundedSemaphore(2)

    @app.get('/api/v5/clinical-programming/status')
    def status(request: Request):
        app.state.require_project(request, roles={'owner', 'researcher'})
        return {'rscript_available': find_rscript(config.clinical_rscript) is not None, 'columns': list(FIELDS)}

    @app.post('/api/v5/clinical-programming/subject-mapping')
    async def subject_mapping(request: Request, file: UploadFile = File(...)):
        project = app.state.require_project(request, roles={'owner', 'researcher'})
        user = app.state.current_user(request)
        if not (file.filename or '').lower().endswith('.csv'):
            raise HTTPException(422, 'Upload a participant data CSV.')
        executable = find_rscript(config.clinical_rscript)
        if executable is None:
            raise HTTPException(503, 'Set CLINICAL_RSCRIPT to the local Rscript executable.')
        try:
            raw = await file.read(MAX_BYTES + 1)
        finally:
            await file.close()
        if not slots.acquire(blocking=False):
            raise HTTPException(429, 'The local R worker is busy. Retry when a mapping completes.')
        try:
            bundle, manifest = await run_in_threadpool(build_subject_bundle, raw, executable, config.clinical_r_library)
        except ClinicalInputError as exc:
            raise HTTPException(422, str(exc)) from None
        except ClinicalRuntimeError as exc:
            raise HTTPException(503, str(exc)) from None
        finally:
            slots.release()
        app.state.audit(project['id'], user['id'], 'clinical.subject_mapping',
                        {'rows': manifest['rows'], 'input_sha256': manifest['input_sha256'],
                         'r_program_sha256': manifest['r_program_sha256']})
        return Response(bundle, media_type='application/zip',
                        headers={'Content-Disposition': 'attachment; filename=clinical-subject-mapping.zip',
                                 'Cache-Control': 'no-store'})

    @app.post('/api/v5/clinical-programming/validation-report/{source}')
    async def validation_report(source: Literal['cdisc-core', 'pinnacle21'], request: Request,
                                response: Response, file: UploadFile = File(...)):
        project = app.state.require_project(request, roles={'owner', 'researcher'})
        user = app.state.current_user(request)
        extension = '.json' if source == 'cdisc-core' else '.xlsx'
        try:
            if not (file.filename or '').lower().endswith(extension):
                raise HTTPException(422, f'Upload the original {extension} validator report.')
            raw = await file.read(MAX_REPORT_BYTES + 1)
        finally:
            await file.close()
        if not slots.acquire(blocking=False):
            raise HTTPException(429, 'Clinical processing is busy. Retry when an active request completes.')
        try:
            data = await run_in_threadpool(summarize_validation_report, raw, source)
        except ValidationReportError as exc:
            raise HTTPException(422, str(exc)) from None
        finally:
            slots.release()
        app.state.audit(project['id'], user['id'], 'clinical.validation_report',
                        {key: data[key] for key in ('source', 'source_sha256', 'issue_summary_rows',
                                                   'reported_occurrences', 'rule_status_counts')})
        response.headers['Cache-Control'] = 'no-store'
        return data
