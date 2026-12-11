"""v5.2.0.2 evidence APIs: actual source aggregates and saved-model outputs."""
from __future__ import annotations

import hmac
import hashlib
import logging
import json
from collections import OrderedDict
from functools import lru_cache
from pathlib import Path
from threading import Lock

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from .schemas_v4 import DatasetId, ScenarioRequest, StudyId
from .v4_routes import SafeValidationRoute
from .services.cohort_graphs import (
    GRAPH_IDS, GRAPH_TYPES, aggregate_graphs, completeness, filter_cohort,
    recruitment_summary, reported_mask,
)
from .services.bundled_reference import REFERENCE_ID
from .services.data_service import json_clean
from .services.prediction_service import predict
from .services.research_workspace import ResearchWorkspace, ResearchWorkspaceError
from .services.shap_adapter import explain_prediction
from .services.visualization_service import pipeline_status, study_visualization

LOGGER = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def registry_benchmark():
    from csv import DictReader
    root = Path(__file__).resolve().parents[2]
    report = json.loads((root/'examples/v530/registry-retrospective.json').read_text(encoding='utf-8'))
    rows = []
    predictions = root/'examples/registry-v5205/duration/held_out_predictions.csv'
    with predictions.open('rb') as file:
        if hashlib.file_digest(file,'sha256').hexdigest()!=report['input_sha256']:
            raise ValueError('The saved prediction file does not match the benchmark source.')
    with predictions.open(encoding='utf-8', newline='') as file:
        for row in DictReader(file):
            if row['split']=='test' and row['model_name']==report['branch']:
                rows.append({'nct_id':row['nct_id'],'actual_days':float(row['actual_duration_days']),
                             'predicted_days':float(row['predicted_duration_days']),
                             'risk_score':float(row['prolonged_probability']), 'training_relative_pci':float(row['pci'])})
    if len(rows)!=report['test_trials'] or len({row['nct_id'] for row in rows})!=len(rows):
        raise ValueError('The saved benchmark listing does not match the report.')
    return report, rows

# The compatibility endpoint uses the identical source-bound research schema.
WhatIfRequest = ScenarioRequest


class SHAPRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    dataset_id: DatasetId
    nct_id: StudyId
    model_name: str = Field(default='recommended', min_length=1, max_length=100)


class GraphSelectionRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    dataset_id: DatasetId
    graphs: list[str] = Field(max_length=30)
    phase: str | None = Field(default=None, max_length=80)
    status: str | None = Field(default=None, max_length=80)


def attach_v521_routes(app, registry, config):
    service = getattr(app.state, 'research_workspace', None) or ResearchWorkspace(registry)
    app.state.research_workspace = service
    graph_cache = OrderedDict()
    table_cache = OrderedDict()
    graph_cache_lock = Lock()

    def require_token(authorization: str | None = Header(default=None)):
        if config.api_bearer_token:
            expected = f'Bearer {config.api_bearer_token}'.encode('utf-8')
            supplied = (authorization or '').encode('utf-8')
            if not hmac.compare_digest(supplied, expected):
                raise HTTPException(401, 'A valid API bearer token is required.', headers={'WWW-Authenticate': 'Bearer'})

    router = APIRouter(prefix='/api/v1', dependencies=[Depends(require_token)],
                       tags=['Evidence'], route_class=SafeValidationRoute)

    def dataset(dataset_id):
        value = registry.get_dataset(dataset_id)
        if value is None:
            raise HTTPException(404, 'Dataset not found.')
        return value

    def frame(dataset_id):
        dataset(dataset_id)
        try:
            return registry.frame(dataset_id)
        except (OSError, ValueError, KeyError):
            raise HTTPException(503, 'Dataset files are unavailable.') from None

    def run(operation):
        try:
            return json_clean(operation())
        except ResearchWorkspaceError as exc:
            raise HTTPException(exc.status, str(exc)) from None
        except HTTPException:
            raise
        except Exception:
            LOGGER.exception('Evidence operation failed.')
            raise HTTPException(503, 'Evidence is temporarily unavailable. Check source storage and saved artifacts.') from None

    @router.post('/whatif')
    def whatif(req: ScenarioRequest):
        return run(lambda: service.create_scenario(service.snapshot(req.dataset_id, req.nct_id), req))

    @router.get('/model-branches')
    def model_branches():
        resolver = getattr(registry, 'approved_model_resolver', None)
        if resolver is None:
            return {'items': [], 'status': 'unavailable', 'reason': 'An approved project model is required.'}
        try:
            approved = resolver(task='duration', model_name='recommended')
            models = approved['manifest'].get('models', {})
            return {'status': 'available', 'model_id': approved['id'], 'recommended': approved['branch'],
                    'items': [{'id': name, 'label': value.get('display_name', name),
                               'input_mode': value.get('input_mode'), 'family': value.get('family')}
                              for name, value in models.items()]}
        except HTTPException:
            return {'items': [], 'status': 'unavailable', 'reason': 'No compatible approved duration model is available.'}

    @router.post('/explain')
    def explain(req: SHAPRequest):
        def operation():
            snapshot = service.snapshot(req.dataset_id, req.nct_id)
            prediction = predict(snapshot.study, snapshot.dataset, registry, req.model_name)
            return {'nct_id': req.nct_id, 'dataset_id': req.dataset_id,
                    'model_name': prediction.get('model_name'), 'prediction': prediction,
                    'provenance': snapshot.provenance, **explain_prediction(prediction, snapshot.study)}
        return run(operation)

    @router.post('/assistant/feedback', deprecated=True)
    def legacy_feedback():
        raise HTTPException(410, 'Use project-scoped /api/v5/messages/{message_id}/feedback for an actual saved assistant message.')

    @router.get('/graph-types')
    def graph_types():
        return {'graph_types': GRAPH_TYPES}

    @router.post('/overview/graphs')
    def graphs(req: GraphSelectionRequest):
        unknown = sorted(set(req.graphs) - GRAPH_IDS)
        if unknown:
            raise HTTPException(422, {'message': 'Unknown graph type.', 'graphs': unknown})
        def operation():
            ds = dataset(req.dataset_id)
            identifiers = tuple(dict.fromkeys(req.graphs))
            cache_key = (req.dataset_id, ds['sha256'], req.phase, req.status, identifiers)
            cacheable = bool(ds['sha256']) and not {'model_comparison','timeline_gantt'}.intersection(identifiers)
            if cacheable:
                with graph_cache_lock:
                    if cache_key in graph_cache:
                        graph_cache.move_to_end(cache_key)
                        return graph_cache[cache_key]
            df = frame(req.dataset_id)
            source_rows = len(df)
            df = filter_cohort(df, req.phase, req.status)
            experiments = registry.list_experiments(req.dataset_id) if 'model_comparison' in req.graphs else []
            resolver = getattr(registry, 'approved_model_resolver', None) if 'model_comparison' in req.graphs else None
            if resolver is not None:
                try:
                    approved = resolver(task='duration', model_name='recommended')
                    manifest = approved['manifest']
                    experiments = [*experiments, {'id': approved['id'], 'status': 'completed', 'task': 'duration',
                                                  'manifest': manifest,
                                                  'dataset_sha256': next((manifest.get('source_metadata', {}).get(key)
                                                                          for key in ('sha256', 'source_sha256', 'canonical_sha256')
                                                                          if manifest.get('source_metadata', {}).get(key)), None)}]
                except Exception:
                    pass
            result = aggregate_graphs(df, identifiers, dataset=ds, source_rows=source_rows,
                                      filters={'phase': req.phase, 'status': req.status}, experiments=experiments)
            if cacheable:
                with graph_cache_lock:
                    graph_cache[cache_key] = result
                    graph_cache.move_to_end(cache_key)
                    if len(graph_cache)>8:
                        graph_cache.popitem(last=False)
            return result
        return run(operation)

    @router.get('/clinical-tables/{dataset_id}')
    def clinical_tables(dataset_id: DatasetId, phase: str | None = Query(None, max_length=80),
                        status: str | None = Query(None, max_length=80), field: str | None = Query(None, max_length=120),
                        offset: int = Query(0, ge=0), limit: int = Query(25, ge=1, le=100)):
        def operation():
            source = dataset(dataset_id)
            key = (dataset_id,source.get('canonical_sha256') or source['sha256'],phase,status)
            if field is None:
                with graph_cache_lock:
                    if key in table_cache:
                        table_cache.move_to_end(key)
                        return table_cache[key]
            df = frame(dataset_id)
            cohort = filter_cohort(df, phase, status)
            scope = {'dataset_id': dataset_id, 'source_sha256': source['sha256'], 'source_rows': len(df),
                     'cohort_rows': len(cohort), 'excluded_by_filters': len(df) - len(cohort),
                     'filters': {'phase': phase, 'status': status}}
            if field is not None:
                if field not in cohort.columns:
                    raise HTTPException(422, 'Choose a field from this dataset.')
                missing = cohort.loc[~reported_mask(cohort[field]), ['nct_id', 'title', 'phase', 'status']]
                return {**scope, 'field': field, 'missing_rows': len(missing),
                        'items': missing.iloc[offset:offset+limit].to_dict(orient='records')}
            from src.clinical_trial_intelligence.research import normalize_design_phase
            phases = cohort['phase'].map(normalize_design_phase)
            characteristics = []
            for group, records in cohort.groupby(phases, sort=True):
                enrollment = records['enrollment'].where(reported_mask(records['enrollment']))
                recorded = enrollment.dropna()
                characteristics.append({'phase': group, 'trials': len(records), 'enrollment_reported': len(recorded),
                                        'median_reported_enrollment': float(recorded.median()) if len(recorded) else None})
            result = {**scope, 'characteristics': characteristics, 'completeness': completeness(cohort),
                    'units': {'counts': 'trials', 'enrollment': 'participants'},
                    'missingness_rule': 'Null, blank, Unknown and Not reported are missing. Numeric zero is reported.'}
            with graph_cache_lock:
                table_cache[key] = result
                if len(table_cache)>12:
                    table_cache.popitem(last=False)
            return result
        return run(operation)

    @router.get('/clinical-tables/{dataset_id}/benchmark')
    def clinical_benchmark(dataset_id: DatasetId, offset: int = Query(0, ge=0), limit: int = Query(25, ge=1, le=100)):
        if dataset_id != REFERENCE_ID:
            raise HTTPException(404, 'This frozen test-cohort report belongs to the bundled registry.')
        dataset(dataset_id)
        def operation():
            report,rows=registry_benchmark()
            return {**report, 'dataset_id':dataset_id,'items':rows[offset:offset+limit]}
        return run(operation)

    @router.get('/reviewer-validation')
    def reviewer_validation():
        evidence = Path(__file__).resolve().parents[2] / 'examples/v531'
        def operation():
            screen = json.loads((evidence / 'registry-posting-screen.json').read_text(encoding='utf-8'))
            for field, filename in (
                ('temporal', 'independent-results.json'),
                ('paired_reassessment', 'paired-reassessment.json'),
                ('expert_pci', 'published-pci-results.json'),
                ('workload', 'risk-workload.json'),
                ('expert_version_audit', 'expert-score-version-summary.json'),
                ('public_validation', 'public-validation-summary.json'),
            ):
                path = evidence / filename
                if path.is_file():
                    screen[field] = json.loads(path.read_text(encoding='utf-8'))
            return screen
        return run(operation)

    @router.get('/recruitment/{dataset_id}')
    def recruitment(dataset_id: DatasetId):
        return run(lambda: {'dataset_id': dataset_id, **recruitment_summary(frame(dataset_id))})

    @router.get('/pipeline-status')
    def pipeline(dataset_id: DatasetId | None = None):
        if dataset_id:
            dataset(dataset_id)
        return run(lambda: pipeline_status(registry.list_experiments(dataset_id)))

    @router.get('/visualizations/study')
    def visualizations(dataset_id: DatasetId, nct_id: StudyId,
                       model_name: str = Query(default='recommended', min_length=1, max_length=80, pattern=r'^[a-z0-9_]+$')):
        def operation():
            snapshot = service.snapshot(dataset_id, nct_id)
            workspace = service.workspace(snapshot)
            if model_name != 'recommended':
                workspace['duration'] = predict(snapshot.study, snapshot.dataset, registry, model_name)
            return study_visualization(workspace)
        return run(operation)

    app.include_router(router)
    return router
