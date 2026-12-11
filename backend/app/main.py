"""Clinical Trial Intelligence Workbench API (local-first research software)."""
from __future__ import annotations

from .version import VERSION

import csv
import hmac
import html
import io
import json
import threading
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

import pandas as pd
from threadpoolctl import threadpool_limits
from fastapi import APIRouter, BackgroundTasks, Depends, FastAPI, File, Form, Header, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, Response, FileResponse
from fastapi.staticfiles import StaticFiles

from .config import Settings, settings, PROJECT_ROOT
from .schemas import AssistantRequest, ClinicalTrialsImportRequest, ExperimentRequest, PredictionRequest, PhasePredictionRequest
from .services.clinicaltrials_service import RegistryImportError, fetch_trials
from .services.data_service import DatasetRegistry, DatasetValidationError, SAMPLE_ID, json_clean, now
from .services.assistant_service import AssistantUnavailable, assist, assistant_status
from .services.pci_service import METHODOLOGY, calculate_pci, calculate_pci_details
from .services.prediction_service import predict
from .services.phase_service import predict_phase_for_dataset
from .services.training_preflight import preflight


def create_research_app(config: Settings | None = None, *, training_slot=None) -> FastAPI:
    config = config or settings
    registry = DatasetRegistry(config)

    @asynccontextmanager
    async def lifespan(_app):
        # The documented single-process worker cannot resume Python jobs after
        # a restart. Preserve their history and make that terminal state visible.
        for record in registry.list_experiments():
            if record['status'] in ('queued', 'running'):
                record.update(status='failed', completed_at=now(), error='Server restarted before training completed. Start a new experiment to retry.')
                registry.save_experiment(record)
        try:
            yield
        finally:
            if registry.engine is not None:
                registry.engine.dispose()

    app = FastAPI(title='Clinical Trial Intelligence Workbench API', version=VERSION, description='Research decision support; not clinical or regulatory advice.', lifespan=lifespan)
    app.state.settings = config
    app.state.registry = registry
    training_slot = training_slot or threading.BoundedSemaphore(1)
    app.add_middleware(CORSMiddleware, allow_origins=[value.strip() for value in config.cors_origins.split(',') if value.strip()], allow_credentials=False, allow_methods=['GET', 'POST'], allow_headers=['Authorization', 'Content-Type'])

    def require_token(authorization: str | None = Header(default=None)):
        if config.api_bearer_token and (not authorization or not hmac.compare_digest(authorization, f'Bearer {config.api_bearer_token}')):
            raise HTTPException(401, 'A valid API bearer token is required.', headers={'WWW-Authenticate': 'Bearer'})

    api = APIRouter(prefix='/api/v1', dependencies=[Depends(require_token)])

    def dataset(dataset_id: str):
        value = registry.get_dataset(dataset_id)
        if value is None:
            raise HTTPException(404, 'Dataset not found.')
        return value

    def frame(dataset_id: str):
        dataset(dataset_id)
        try:
            return registry.frame(dataset_id)
        except (OSError, ValueError, KeyError) as exc:
            raise HTTPException(503, 'Dataset files are unavailable. Restore server storage from backup.') from exc

    def records(dataset_id: str):
        return json_clean(frame(dataset_id).to_dict(orient='records'))

    def row_for(dataset_id: str, nct_id: str):
        df = frame(dataset_id)
        rows = df[df['nct_id'].astype(str) == nct_id]
        if rows.empty:
            raise HTTPException(404, 'Study not found in the selected dataset.')
        return json_clean(rows.iloc[0].to_dict())

    def summary(row: dict):
        score, category, _ = calculate_pci(row)
        return {**row, 'pci': score, 'complexity': category, 'prolonged_risk': None}

    def source_metadata(value: dict):
        return {'dataset_id': value['id'], 'sha256': value['sha256'], 'source_name': value['source'], 'fixture': value['is_fixture'], 'baseline_provenance': False, 'snapshot': value['provenance']}

    @app.get('/api/v1/health')
    def health():
        key_configured = bool(config.openai_api_key.strip())
        routing = assistant_status(config)
        return {'status': 'ok', 'version': VERSION, 'ai_provider': routing['selected_label'] if routing['enabled'] else 'disabled', 'openai_configured': key_configured, 'assistant_enabled': routing['enabled'], 'assistant': routing, 'sample_data': getattr(registry, 'preferred_dataset_id', SAMPLE_ID) == SAMPLE_ID, 'default_dataset_id': getattr(registry, 'preferred_dataset_id', SAMPLE_ID), 'auth_required': bool(config.api_bearer_token), 'database': 'postgresql', 'configuration': {'storage_ready': registry.root.is_dir(), 'openai_key_present': key_configured, 'openai_model': config.openai_model, 'remote_auth_configured': bool(config.api_bearer_token)}}

    @api.get('/readiness')
    def readiness(dataset_id: str = SAMPLE_ID, enable_catboost: bool = False,
                  enable_accuracy_models: bool = False, catboost_search: Literal['basic', 'expanded'] = 'basic',
                  enable_design_models: bool = False, enable_design_catboost: bool = False,
                  duration_selection_metric: Literal['rmse', 'mae'] = 'rmse'):
        value = dataset(dataset_id)
        df = frame(dataset_id)
        metadata = source_metadata(value)
        options = dict(enable_catboost=enable_catboost, enable_accuracy_models=enable_accuracy_models, catboost_search=catboost_search,
                       enable_design_models=enable_design_models, enable_design_catboost=enable_design_catboost, duration_selection_metric=duration_selection_metric)
        requested = duration_config(options)
        return {'duration': preflight(df, metadata, 'duration', config.max_training_rows, config=requested),
                'phase': preflight(df, metadata, 'phase', config.max_training_rows, config=phase_config(options)),
                'starter_available': (PROJECT_ROOT / 'data/starter/trials.csv').is_file(),
                'openai_configured': bool(config.openai_api_key.strip()),
                'assistant_enabled': assistant_status(config)['enabled'],
                'storage_ready': registry.root.is_dir()}

    @api.post('/datasets/starter', status_code=201)
    def load_starter():
        existing = registry.get_dataset('clinicaltrials-starter-v3')
        if existing:
            return existing
        path = PROJECT_ROOT / 'data/starter/trials.csv'
        if not path.is_file():
            raise HTTPException(404, 'Starter data is absent. Run scripts/download_starter_data.py or import your own cohort.')
        provenance = json.loads((path.parent / 'metadata.json').read_text(encoding='utf-8'))
        try:
            return registry.register_bytes(path.read_bytes(), 'trials.csv', name='ClinicalTrials.gov starter cohort · v3',
                source='ClinicalTrials.gov v2 frozen starter subset', provenance=provenance, dataset_id='clinicaltrials-starter-v3')
        except (DatasetValidationError, RuntimeError) as exc:
            raise HTTPException(422, 'Starter data could not be loaded. Check the bundled snapshot and validation report.') from exc

    @api.get('/datasets')
    def datasets():
        return {'items': registry.list_datasets(), 'active_default': getattr(registry, 'preferred_dataset_id', SAMPLE_ID)}

    @api.post('/datasets/upload', status_code=201)
    async def upload_dataset(file: UploadFile = File(...), name: str | None = Form(default=None, max_length=120), preview: bool = Form(False), worksheet: str | None = Form(None), mapping: str = Form("{}"), deduplicate: bool = Form(False), corrections: str = Form('[]', max_length=200000)):
        raw = await file.read(config.max_upload_bytes + 1)
        await file.close()
        if len(raw) > config.max_upload_bytes:
            raise HTTPException(413, f'Upload exceeds {config.max_upload_bytes} bytes.')
        try:
            filename = file.filename or ''
            if not (preview or worksheet or mapping != '{}' or deduplicate or corrections != '[]'):
                return registry.register_bytes(raw, filename, name=name)
            sheets = []
            try:
                table = registry.parse_table(raw, filename, worksheet, sheets)
            except DatasetValidationError:
                if preview and sheets:
                    return {'columns':[], 'sheets':sheets, 'rows':[], 'total':0,
                            'issue':'This sheet could not be previewed. Select a worksheet with a single header row.'}
                raise
            if preview:
                return {'columns':list(table.columns), 'sheets':sheets, 'rows':json_clean(table.head(5).to_dict(orient='records')), 'total':len(table)}
            try:
                aliases = json.loads(mapping)
            except ValueError:
                raise HTTPException(422, 'Invalid column mapping.')
            if not isinstance(aliases,dict) or any(k not in table.columns or not isinstance(v,str) or not v.strip() for k,v in aliases.items()):
                raise HTTPException(422, 'Select an existing source column for each destination.')
            try:
                changes = json.loads(corrections)
            except ValueError:
                raise HTTPException(422,'Invalid row corrections.')
            if not isinstance(changes,list) or len(changes)>100:
                raise HTTPException(422,'Supply up to 100 row corrections per import.')
            if changes:
                table=table.astype(object).reset_index(drop=True)
            for item in changes:
                if not isinstance(item,dict) or set(item)!={'row','column','value'}:
                    raise HTTPException(422,'Each correction requires a source row, column and value.')
                row,column,value=item['row'],item['column'],item['value']
                if type(row) is not int or not 2<=row<=len(table)+1 or not isinstance(column,str) or column not in table.columns or not isinstance(value,str):
                    raise HTTPException(422,'A correction is outside the selected worksheet or file.')
                table.at[row-2,column]=value
            table = table.rename(columns=aliases)
            if table.columns.str.strip().duplicated().any():
                raise HTTPException(422,'Two source columns map to the same destination.')
            old_count = len(table)
            if deduplicate:
                table = table.drop_duplicates()
            provenance={'worksheet':worksheet or (sheets[0] if sheets else None),'mapping':aliases,
                        'identical_duplicates_removed':old_count-len(table),'source_cell_corrections':changes}
            return registry.register_bytes(raw, filename, name=name, canonical_frame=table, provenance=provenance)
        except DatasetValidationError as exc:
            raise HTTPException(422, {'message': str(exc), 'errors': exc.errors}) from exc
        except (OSError, RuntimeError) as exc:
            raise HTTPException(503, 'Dataset could not be saved. Check server storage availability.') from exc

    registry_download_lock = threading.Lock()

    @api.get('/datasets/import/checkpoint')
    def import_checkpoint(query: str, max_studies: int = 100):
        from .services.clinicaltrials_service import checkpoint_folder
        folder=checkpoint_folder(registry.root,query,max_studies)
        return {'saved_pages':sum(1 for _ in folder.glob('page-*.json'))}

    @api.post('/datasets/import/clinicaltrials', status_code=201)
    def import_clinicaltrials(req: ClinicalTrialsImportRequest):
        from .services.clinicaltrials_service import checkpoint_folder
        if not registry_download_lock.acquire(blocking=False):
            raise HTTPException(409,'Another registry download is running in this project.')
        folder = checkpoint_folder(registry.root,req.query,req.max_studies)
        try:
            if req.resume:
                if req.restart:
                    for page in folder.glob('page-*.json'):
                        page.unlink()
                raw,df,provenance=fetch_trials(req.query,req.max_studies,config.max_upload_bytes,folder)
            else:
                raw,df,provenance=fetch_trials(req.query,req.max_studies,config.max_upload_bytes)
            result=registry.register_bytes(raw,'clinicaltrials-v2.json',name=req.name or f'ClinicalTrials.gov: {req.query}',source='ClinicalTrials.gov v2',provenance=provenance,canonical_frame=df)
            if req.resume:
                for page in folder.glob('page-*.json'):
                    page.unlink()
            return result
        except RegistryImportError as exc:
            raise HTTPException(502, str(exc)) from exc
        except DatasetValidationError as exc:
            raise HTTPException(422, {'message': str(exc), 'errors': exc.errors}) from exc
        except (OSError, RuntimeError) as exc:
            raise HTTPException(503, 'Dataset could not be saved. Check server storage availability.') from exc

        finally:
            registry_download_lock.release()

    @api.get('/studies')
    def studies(dataset_id: str = SAMPLE_ID, q: str = Query('', max_length=120), phase: str | None = Query(None, max_length=80), status: str | None = Query(None, max_length=80), sort_by: Literal['nct_id', 'title', 'phase', 'status', 'enrollment', 'pci', 'start_date'] = 'nct_id', sort_dir: Literal['asc', 'desc'] = 'asc', offset: int = Query(0, ge=0), limit: int = Query(25, ge=1, le=100)):
        df = frame(dataset_id)
        if q:
            mask = df['nct_id'].astype(str).str.contains(q, case=False, regex=False, na=False) | df['title'].astype(str).str.contains(q, case=False, regex=False, na=False)
            df = df[mask]
        if phase:
            df = df[df['phase'].str.casefold() == phase.casefold()]
        if status:
            df = df[df['status'].str.casefold() == status.casefold()]
        if sort_by == 'pci':
            df = df.assign(pci=df.apply(lambda row: calculate_pci(row.to_dict())[0], axis=1))
        df = df.sort_values(sort_by, ascending=sort_dir == 'asc', na_position='last', kind='stable')
        rows = [summary(row) for row in json_clean(df.iloc[offset:offset + limit].to_dict(orient='records'))]
        # Listing remains a fast descriptive table; actual predictions and their
        # provenance are returned on study detail, never approximated here.
        return {'items': rows, 'total': len(df), 'offset': offset, 'limit': limit}

    @api.get('/studies/{nct_id}')
    def study(nct_id: str, dataset_id: str = SAMPLE_ID):
        value = dataset(dataset_id)
        row = row_for(dataset_id, nct_id)
        score, category, components = calculate_pci(row)
        return {'study': row, 'pci': calculate_pci_details(row), 'prediction': json_clean(predict(row, value, registry))}

    @api.get('/pci/{nct_id}')
    def pci(nct_id: str, dataset_id: str = SAMPLE_ID):
        row = row_for(dataset_id, nct_id)
        score, category, components = calculate_pci(row)
        return {'nct_id': nct_id, 'pci': score, 'category': category, 'components': components, 'methodology': METHODOLOGY}

    @api.post('/predictions')
    def prediction(req: PredictionRequest):
        value = dataset(req.dataset_id)
        return {'nct_id': req.nct_id, **json_clean(predict(row_for(req.dataset_id, req.nct_id), value, registry, req.model_name))}

    @api.post('/phase-predictions')
    def phase_prediction(req: PhasePredictionRequest):
        value = dataset(req.dataset_id)
        return json_clean(predict_phase_for_dataset(row_for(req.dataset_id, req.nct_id), value, registry))

    from functools import lru_cache

    @lru_cache(maxsize=12)
    def cohort_summary(dataset_id, digest):
        reference_summary = registry.reference_overview(dataset_id)
        if reference_summary is not None:
            return reference_summary
        df = frame(dataset_id)
        scores = df.apply(lambda row: calculate_pci(row.to_dict())[0], axis=1)
        return {'total_studies':len(df),'median_pci':round(float(scores.median()),2),
                'phase_counts':df['phase'].fillna('Not reported').value_counts().to_dict(),
                'status_counts':df['status'].fillna('Unknown').value_counts().to_dict(),
                'enrollment_total':float(pd.to_numeric(df['enrollment'],errors='coerce').sum()),
                'pci_distribution':[{'nct_id':row['nct_id'],'title':row['title'],'pci':score} for row,score in zip(df.head(100).to_dict('records'),scores.head(100))]}

    @api.get('/overview')
    def overview(dataset_id: str = SAMPLE_ID):
        value = dataset(dataset_id)
        reference_summary = cohort_summary(dataset_id, value['sha256'])
        resolver = getattr(registry, 'approved_model_resolver', None)
        if resolver and not value['is_fixture']:
            try:
                available = bool(resolver(task='duration', model_name='recommended'))
            except (HTTPException, ValueError, OSError):
                available = False
        elif value['is_fixture']:
            available = False
        else:
            available = predict(frame(dataset_id).iloc[0].to_dict(), value, registry).get('status') == 'available'
        return json_clean({'dataset': value, **reference_summary, 'quality': value['quality'], 'predictions_available': available, 'methodology': METHODOLOGY})

    def duration_config(record):
        from src.clinical_trial_intelligence.research import ExperimentConfig
        return ExperimentConfig(enable_catboost=bool(record.get('enable_catboost', False)),
                                catboost_search=record.get('catboost_search', 'basic'),
                                enable_accuracy_models=bool(record.get('enable_accuracy_models', False)),
                                enable_design_models=bool(record.get('enable_design_models', False)),
                                enable_design_catboost=bool(record.get('enable_design_catboost', False)),
                                duration_selection_metric=record.get('duration_selection_metric', 'rmse'))

    def phase_config(record):
        from src.clinical_trial_intelligence.phase_model import PhaseConfig
        return PhaseConfig(enable_design_models=bool(record.get('enable_design_models', False)),
                           enable_design_catboost=bool(record.get('enable_design_catboost', False)))

    def run_training(record: dict, df: pd.DataFrame, metadata: dict):
        record.update(status='running', started_at=now())
        try:
            registry.save_experiment(record)
            output = registry.artifact_path(record['id'])
            # Bound native BLAS/OpenMP work even if the operator bypasses the
            # launcher or this process already imported scientific libraries.
            with threadpool_limits(limits=1):
                if record.get('task') == 'phase':
                    from src.clinical_trial_intelligence.phase_model import train_phase_experiment
                    manifest = train_phase_experiment(df, output, source_metadata=metadata, config=phase_config(record))
                else:
                    from src.clinical_trial_intelligence.research import train_experiment
                    manifest = train_experiment(df, output, source_metadata=metadata,
                                                config=duration_config(record))
            metrics_path = output / ('phase_metrics.json' if record.get('task') == 'phase' else 'metrics.json')
            metrics = json.loads(metrics_path.read_text(encoding='utf-8')) if metrics_path.exists() else manifest.get('metrics', {})
            record.update(status='completed', completed_at=now(), manifest=manifest, metrics=metrics, error=None)
        except ValueError as exc:
            record.update(status='failed', completed_at=now(), error=str(exc)[:1200])
        except Exception:
            record.update(status='failed', completed_at=now(), error='Training failed. Inspect the local server logs and data quality; no predictions were published.')
            import logging
            logging.getLogger(__name__).exception('Experiment %s failed', record['id'])
        finally:
            try:
                registry.save_experiment(record)
            finally:
                training_slot.release()

    @api.get('/experiments')
    def experiments(dataset_id: str | None = None):
        if dataset_id:
            dataset(dataset_id)
        return {'items': registry.list_experiments(dataset_id)}

    def queue_experiment(req, background, task):
        value = dataset(req.dataset_id)
        df = frame(req.dataset_id)
        metadata = source_metadata(value)
        requested = (duration_config if task == 'duration' else phase_config)(req.model_dump())
        check = preflight(df, metadata, task, config.max_training_rows, config=requested)
        if not check['ready']:
            raise HTTPException(422, check['reason'])
        if not training_slot.acquire(blocking=False):
            raise HTTPException(409, 'An experiment is already running on this server. Wait for it to finish.')
        record = {'id': uuid.uuid4().hex, 'task': task, 'dataset_id': value['id'], 'dataset_sha256': value['sha256'], 'status': 'queued', 'created_at': now(), 'error': None, 'metrics': None, 'manifest': None,
                  'enable_catboost': bool(getattr(req, 'enable_catboost', False)) if task == 'duration' else False,
                  'catboost_search': getattr(req, 'catboost_search', 'basic') if task == 'duration' else 'basic',
                  'enable_accuracy_models': bool(getattr(req, 'enable_accuracy_models', False)) if task == 'duration' else False,
                  'enable_design_models': req.enable_design_models, 'enable_design_catboost': req.enable_design_catboost,
                  'duration_selection_metric': req.duration_selection_metric}
        try:
            registry.save_experiment(record)
            background.add_task(run_training, record.copy(), df, metadata)
        except Exception:
            training_slot.release()
            raise
        return record

    @api.post('/experiments', status_code=202)
    def launch_experiment(req: ExperimentRequest, background: BackgroundTasks):
        return queue_experiment(req, background, 'duration')

    @api.post('/phase-experiments', status_code=202)
    def launch_phase_experiment(req: ExperimentRequest, background: BackgroundTasks):
        return queue_experiment(req, background, 'phase')

    @api.get('/experiments/{experiment_id}/files/{filename}')
    def experiment_file(experiment_id: str, filename: str, column_names: Literal['labelled','legacy'] = 'labelled'):
        run = registry.get_experiment(experiment_id)
        if not run or run['status'] != 'completed':
            raise HTTPException(404, 'Completed experiment not found.')
        allowed = {'manifest.json', 'metrics.json', 'held_out_predictions.csv', 'cohort_exclusions.csv', 'temporal_exclusions.csv',
                   'phase_manifest.json', 'phase_metrics.json', 'phase_held_out_predictions.csv', 'phase_cohort_exclusions.csv'}
        if filename not in allowed:
            raise HTTPException(404, 'Report not found.')
        directory = registry.artifact_path(experiment_id)
        path = directory / filename
        if directory.is_symlink() or path.is_symlink() or not path.is_file():
            raise HTTPException(404, 'Report not found.')
        if filename.endswith('.csv'):
            rows = list(csv.reader(io.StringIO(path.read_text(encoding='utf-8'))))
            if filename == 'held_out_predictions.csv' and rows and column_names == 'labelled':
                rows[0] = ['training_relative_pci' if name == 'pci' else name for name in rows[0]]
            stream = io.StringIO(newline='')
            csv.writer(stream).writerows([[safe_cell(cell) for cell in row] for row in rows])
            return Response(stream.getvalue(), media_type='text/csv', headers={'Content-Disposition': f'attachment; filename="{filename}"'})
        return FileResponse(path, filename=filename, media_type='application/json')

    @api.get('/experiments/{experiment_id}')
    def experiment(experiment_id: str):
        result = registry.get_experiment(experiment_id)
        if result is None:
            raise HTTPException(404, 'Experiment not found.')
        return result

    @api.post('/assistant')
    def assistant(req: AssistantRequest):
        value = dataset(req.dataset_id)
        context = {'dataset': {'name': value['name'], 'source': value['source'], 'rows': value['row_count'], 'is_fixture': value['is_fixture'], 'warnings': value['quality']['warnings']}, 'pci_methodology': METHODOLOGY}
        if req.nct_id:
            selected = study(req.nct_id, req.dataset_id)
            context['selected_study'] = selected
        try:
            result = assist(config, req.message, context, req.provider)
        except AssistantUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc
        return result

    def safe_cell(value):
        if isinstance(value, str) and value.lstrip(' \t\r\n').startswith(('=', '+', '-', '@')):
            return "'" + value
        return value

    @api.get('/exports/studies.csv')
    def export_csv(dataset_id: str = SAMPLE_ID, column_names: Literal['labelled','legacy'] = 'labelled'):
        rows = [summary(row) for row in records(dataset_id)]
        if column_names == 'labelled':
            for row in rows:
                row['fixed_reference_pci'] = row.pop('pci')
        stream = io.StringIO(newline='')
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows({key: safe_cell(value) for key, value in row.items()} for row in rows)
        return Response(content='\ufeff' + stream.getvalue(), media_type='text/csv', headers={'Content-Disposition': 'attachment; filename="clinical-trial-studies.csv"', 'X-Content-Type-Options': 'nosniff'})

    @api.get('/exports/studies.json')
    def export_json(dataset_id: str = SAMPLE_ID):
        return Response(content=json.dumps({'dataset': dataset(dataset_id), 'studies': records(dataset_id)}, ensure_ascii=False, allow_nan=False), media_type='application/json', headers={'Content-Disposition': 'attachment; filename="clinical-trial-studies.json"'})

    @api.get('/exports/report.html', response_class=HTMLResponse)
    def export_report(dataset_id: str = SAMPLE_ID):
        value = dataset(dataset_id)
        rows = [summary(row) for row in records(dataset_id)]
        escape = lambda v: html.escape(str(v), quote=True)
        cells = ''.join('<tr>' + ''.join(f'<td>{escape(row.get(key, ""))}</td>' for key in ('nct_id', 'title', 'phase', 'status', 'pci', 'complexity')) + '</tr>' for row in rows)
        content = f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Clinical Trial Intelligence Workbench</title><style>body{{font:15px system-ui;max-width:1100px;margin:40px auto;color:#142d41}}table{{border-collapse:collapse;width:100%}}th,td{{padding:9px;text-align:left;border-bottom:1px solid #dce3e7}}small{{color:#536474}}</style></head><body><h1>Clinical Trial Intelligence Workbench</h1><h2>{escape(value['name'])}</h2><p>{'SOFTWARE TEST FIXTURES — not research evidence.' if value['is_fixture'] else 'Research dataset — assess provenance and quality before interpretation.'}</p><p>Source: {escape(value['source'])}; records: {len(rows)}; captured: {escape(value['created_at'])}</p><p><small>SHA-256: {escape(value['sha256'])}</small></p><p>{escape(METHODOLOGY)}</p><p>Model predictions are available separately only after compatible training. This descriptive report does not infer outcome probabilities.</p><table><thead><tr><th>Study ID</th><th>Title</th><th>Phase</th><th>Status</th><th>Fixed-reference PCI</th><th>Complexity</th></tr></thead><tbody>{cells}</tbody></table><h2>Data quality</h2><ul>{''.join('<li>' + escape(warning) + '</li>' for warning in value['quality']['warnings'])}</ul><p>Research decision support only; not clinical or regulatory advice.</p></body></html>'''
        return HTMLResponse(content=content, headers={'Content-Disposition': 'attachment; filename="clinical-trial-report.html"', 'Content-Security-Policy': "default-src 'none'; style-src 'unsafe-inline'", 'X-Content-Type-Options': 'nosniff'})

    app.include_router(api)
    from .model_analysis_routes import attach_model_analysis
    attach_model_analysis(app, registry, require_token)
    from .model_quality_routes import attach_model_quality
    attach_model_quality(app, registry, require_token)
    from .v4_routes import attach_v4_routes
    attach_v4_routes(app, registry, config)
    from .v521_routes import attach_v521_routes
    attach_v521_routes(app, registry, config)
    dist = config.path(config.frontend_dist)
    if dist.is_dir() and (dist / 'index.html').is_file():
        app.mount('/', StaticFiles(directory=dist, html=True), name='frontend')
    return app


def create_app(config: Settings | None = None) -> FastAPI:
    from .platform import create_app as create_platform_app
    return create_platform_app(config)


app = create_app()
