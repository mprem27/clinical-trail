"""Project-bound protocol evidence, version comparison and human review."""
from __future__ import annotations
import hashlib
import json
import re
import uuid
from typing import Literal
from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from .services.data_service import now
from .services.protocol_service import MAX_PROTOCOL_BYTES, extract_document, availability_audit, compare_texts, domain_score


class TextProtocol(BaseModel):
    model_config = ConfigDict(extra='forbid')
    title: str = Field(min_length=1, max_length=180)
    text: str = Field(min_length=20, max_length=250_000)
    group_id: str | None = Field(default=None, max_length=64, pattern=r'^[a-zA-Z0-9_-]+$')


class Review(BaseModel):
    model_config = ConfigDict(extra='forbid')
    status: Literal['accepted', 'corrected', 'rejected']
    notes: str = Field(min_length=5, max_length=4000)
    fields: dict = Field(default_factory=dict, max_length=20)
    source_pages: dict[str, int] = Field(default_factory=dict, max_length=20)
    extraction_revision: int | None = Field(default=None, ge=1)


class Reextract(BaseModel):
    model_config = ConfigDict(extra='forbid')
    expected_revision: int = Field(ge=1)


class Availability(BaseModel):
    prediction_at: str = Field(max_length=40)
    feature_timestamps: dict[str, str | None] = Field(max_length=100)


class Rubric(BaseModel):
    scores: dict[str, float | None] = Field(max_length=7)
    weights: dict[str, float] = Field(max_length=7)


def attach_protocol_routes(app):
    store = app.state.platform_store
    store.execute('CREATE TABLE IF NOT EXISTS v5_protocols (id VARCHAR(64) PRIMARY KEY, project_id VARCHAR(64) NOT NULL, group_id VARCHAR(64) NOT NULL, title TEXT NOT NULL, created_at TEXT NOT NULL, payload TEXT NOT NULL)')
    store.execute('CREATE TABLE IF NOT EXISTS v5_protocol_reviews (id VARCHAR(64) PRIMARY KEY, project_id VARCHAR(64) NOT NULL, protocol_id VARCHAR(64) NOT NULL, user_id VARCHAR(64) NOT NULL, created_at TEXT NOT NULL, payload TEXT NOT NULL)')
    store.execute('CREATE INDEX IF NOT EXISTS v5_protocols_project ON v5_protocols(project_id,created_at)')
    store.execute('''
        CREATE TABLE IF NOT EXISTS v541_protocol_extractions (
            project_id VARCHAR(64) NOT NULL,
            protocol_id VARCHAR(64) NOT NULL REFERENCES v5_protocols(id),
            revision INTEGER NOT NULL CHECK (revision > 0),
            extracted_at TEXT NOT NULL,
            payload TEXT NOT NULL,
            PRIMARY KEY (project_id, protocol_id, revision)
        )
    ''')
    router = APIRouter(prefix='/api/v5', tags=['Protocol evidence'])

    def get(pid, docid, revision=None, include_history=True):
        params = {'id': docid, 'pid': pid}
        records = store.execute('SELECT * FROM v5_protocols WHERE id=:id AND project_id=:pid', params, True)
        if not records:
            raise HTTPException(404, 'Protocol not found in this project.')
        value = records[0]
        payload = json.loads(value.pop('payload'))
        current_revision = payload.get('extraction_revision', 1)
        current_time = payload.get('extracted_at', value['created_at'])
        selected_revision = current_revision if revision is None else revision
        if selected_revision != current_revision:
            archived = store.one('''
                SELECT payload FROM v541_protocol_extractions
                WHERE project_id=:pid AND protocol_id=:id AND revision=:rev
            ''', {**params, 'rev': selected_revision})
            if archived is None:
                raise HTTPException(404, 'Extraction revision not found.')
            payload = json.loads(archived['payload'])
        reviews = read_revision_reviews(store, pid, docid, selected_revision)
        result = {**value, **payload, 'reviews': reviews, 'extraction_revision': selected_revision,
                  'current_extraction_revision': current_revision}
        if include_history:
            history = store.execute('''
                SELECT revision, extracted_at FROM v541_protocol_extractions
                WHERE project_id=:pid AND protocol_id=:id ORDER BY revision DESC
            ''', params, True)
            result['extraction_history'] = [{'revision': current_revision, 'extracted_at': current_time}, *history]
        if reviews:
            latest = reviews[0]['payload']
            result['review_status'] = latest['status']
            result['reviewed_features'] = {**result['features'], **latest['fields']}
        from .services.pci_service import calculate_pci_details
        fields=result.get('reviewed_features', result['features'])
        result['pci_profile']=calculate_pci_details(fields)
        return result

    def save(req, title, raw, filename, group_id=None):
        project = app.state.require_project(req, roles={'owner', 'researcher'})
        user = app.state.current_user(req)
        if group_id:
            prior = store.execute('SELECT id FROM v5_protocols WHERE group_id=:gid AND project_id=:pid', {'gid': group_id, 'pid': project['id']}, True)
            if not prior:
                raise HTTPException(404, 'Version family not found in this project.')
        digest=hashlib.sha256(raw).hexdigest()
        prior = store.execute("SELECT id FROM v5_protocols WHERE project_id=:pid AND CAST(payload AS jsonb)->>'source_sha256'=:digest AND (:family='' OR group_id=:family) ORDER BY created_at LIMIT 1",
                              {'pid':project['id'],'digest':digest,'family':group_id or ''}, True)
        if prior:
            return get(project['id'], prior[0]['id'])
        try:
            payload = extract_document(raw, filename)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        # Persist extracted evidence remotely when PostgreSQL is configured;
        # preserve original bytes in the project artifact volume.
        registry = app.state.project_registry(project['id'])
        directory = registry.root / 'protocols'
        directory.mkdir(exist_ok=True)
        document_id = uuid.uuid5(uuid.NAMESPACE_URL, project['id']+'|'+(group_id or '')+'|'+digest).hex
        suffix = '.pdf' if filename.lower().endswith('.pdf') else '.txt'
        (directory / (document_id + suffix)).write_bytes(raw)
        payload['original_filename'] = filename.replace('\\', '/').split('/')[-1][:200]
        stamp = now()
        payload.update(extraction_revision=1, extracted_at=stamp)
        store.execute('INSERT INTO v5_protocols(id,project_id,group_id,title,created_at,payload) VALUES (:id,:pid,:gid,:title,:stamp,:payload) ON CONFLICT (id) DO NOTHING', {'id': document_id, 'pid': project['id'], 'gid': group_id or document_id, 'title': title, 'stamp': stamp, 'payload': json.dumps(payload, allow_nan=False)})
        app.state.audit(project['id'], user['id'], 'protocol.import', {'protocol_id': document_id, 'source_sha256': payload['source_sha256']})
        return get(project['id'], document_id)

    @router.get('/protocols')
    def protocols(req: Request):
        project = app.state.require_project(req)
        rows = store.execute('SELECT id FROM v5_protocols WHERE project_id=:pid ORDER BY created_at DESC', {'pid': project['id']}, True)
        result = []
        for row in rows[:200]:
            item = get(project['id'], row['id'], include_history=False)
            result.append({k: v for k, v in item.items() if k not in {'text', 'pages', 'evidence', 'reviews', 'outline'}})
        return {'items': result}

    @router.post('/protocols/text', status_code=201)
    def text_protocol(req: Request, value: TextProtocol):
        return save(req, value.title, value.text.encode(), 'protocol.txt', value.group_id)

    @router.post('/protocols/upload', status_code=201)
    async def upload(req: Request, file: UploadFile = File(...), title: str = Form(..., min_length=1, max_length=180), group_id: str | None = Form(None)):
        app.state.require_project(req, roles={'owner', 'researcher'})
        raw = await file.read(MAX_PROTOCOL_BYTES + 1)
        await file.close()
        from starlette.concurrency import run_in_threadpool
        return await run_in_threadpool(save, req, title, raw, file.filename or '', group_id)

    @router.get('/protocols/compare')
    def compare(req: Request, older: str, newer: str):
        project = app.state.require_project(req)
        first, second = get(project['id'], older), get(project['id'], newer)
        return {**compare_texts(first['text'], second['text']), 'older': {'id': older, 'sha256': first['source_sha256']}, 'newer': {'id': newer, 'sha256': second['source_sha256']}}

    @router.get('/protocols/{docid}')
    def protocol(req: Request, docid: str):
        return get(app.state.require_project(req)['id'], docid)

    @router.get('/protocols/{docid}/extractions/{revision}')
    def extraction(req: Request, docid: str, revision: int):
        return get(app.state.require_project(req)['id'], docid, revision)

    @router.post('/protocols/{docid}/reextract')
    def reextract(req: Request, docid: str, value: Reextract):
        project = app.state.require_project(req, roles={'owner', 'researcher'})
        pid = project['id']
        user = app.state.current_user(req)
        doc = get(pid, docid, include_history=False)
        if doc['extraction_revision'] != value.expected_revision:
            raise HTTPException(409, 'The extraction changed. Reopen the protocol and try again.')
        filename = doc['original_filename']
        suffix = '.pdf' if filename.lower().endswith('.pdf') else '.txt'
        path = app.state.project_registry(pid).root / 'protocols' / (doc['id'] + suffix)
        try:
            if path.is_symlink() or not path.is_file():
                raise OSError('Protocol source missing')
            with path.open('rb') as stream:
                raw = stream.read(MAX_PROTOCOL_BYTES + 1)
        except OSError:
            raise HTTPException(409, 'The original protocol file is unavailable. Re-extraction requires the stored source.') from None
        if len(raw) > MAX_PROTOCOL_BYTES or hashlib.sha256(raw).hexdigest() != doc['source_sha256']:
            raise HTTPException(409, 'The stored file does not match the protocol source checksum.')
        try:
            refreshed = extract_document(raw, filename)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None

        params = {'id': docid, 'pid': pid}
        with store.transaction() as conn:
            row = conn.execute(text('''
                SELECT created_at, payload FROM v5_protocols WHERE id=:id AND project_id=:pid FOR UPDATE
            '''), params).mappings().one()
            old = json.loads(row['payload'])
            revision = old.get('extraction_revision', 1)
            if revision != value.expected_revision:
                raise HTTPException(409, 'The extraction changed. Reopen the protocol and try again.')
            changed = any(old.get(key) != new_value for key, new_value in refreshed.items())
            if changed:
                conn.execute(text('''
                    INSERT INTO v541_protocol_extractions (project_id,protocol_id,revision,extracted_at,payload)
                    VALUES (:pid,:id,:rev,:stamp,:payload)
                '''), {**params, 'rev': revision, 'stamp': old.get('extracted_at', row['created_at']), 'payload': row['payload']})
                refreshed.update(original_filename=filename, extraction_revision=revision + 1, extracted_at=now())
                conn.execute(text('UPDATE v5_protocols SET payload=:payload WHERE id=:id AND project_id=:pid'),
                             {**params, 'payload': json.dumps(refreshed, allow_nan=False)})
        if changed:
            app.state.audit(pid, user['id'], 'protocol.reextract',
                            {'protocol_id': docid, 'source_sha256': doc['source_sha256'], 'extraction_revision': revision + 1})
        return get(pid, docid)

    @router.post('/protocols/{docid}/review')
    def review(req: Request, docid: str, value: Review):
        project = app.state.require_project(req, roles={'owner', 'reviewer'})
        user = app.state.current_user(req)
        doc = get(project['id'], docid)
        allowed = {'phase', 'enrollment', 'number_of_arms', 'primary_outcomes', 'secondary_outcomes', 'criteria_count','text_complexity'}
        if not set(value.fields).issubset(allowed):
            raise HTTPException(422, 'Corrections must use documented phase/enrollment/arm/outcome/criteria fields.')
        for key, val in value.fields.items():
            if key == 'phase':
                if val not in {'EARLY_PHASE1', 'PHASE1', 'PHASE2', 'PHASE3', 'PHASE4', 'NA', 'Not reported'}:
                    raise HTTPException(422, 'Unsupported phase correction.')
            elif key == 'text_complexity':
                import math
                if isinstance(val,bool) or not isinstance(val,(int,float)) or not math.isfinite(val) or val<0:
                    raise HTTPException(422,'Text complexity must be a finite non-negative value.')
            elif isinstance(val, bool) or not isinstance(val, int) or not 0 <= val <= 10_000_000:
                raise HTTPException(422, 'Count corrections must be finite non-negative integers.')
        if value.status == 'corrected' and not value.fields:
            raise HTTPException(422, 'Supply corrected fields with a corrected review.')
        for field, page in value.source_pages.items():
            if field not in value.fields or not 1 <= page <= len(doc.get('pages', [])):
                raise HTTPException(422,'Specify a page in this protocol for each referenced correction.')
        revision = value.extraction_revision if value.extraction_revision is not None else 1
        record = {**value.model_dump(), 'extraction_revision': revision}
        params = {'pid': project['id'], 'doc': docid}
        with store.transaction() as conn:
            current = conn.execute(text('''
                SELECT payload FROM v5_protocols WHERE project_id=:pid AND id=:doc FOR UPDATE
            '''), params).scalar_one()
            if json.loads(current).get('extraction_revision', 1) != revision:
                raise HTTPException(409, 'The extraction changed. Reopen the current revision before recording a review.')
            conn.execute(text('''
                INSERT INTO v5_protocol_reviews (id,project_id,protocol_id,user_id,created_at,payload)
                VALUES (:id,:pid,:doc,:uid,:stamp,:payload)
            '''), {**params, 'id': uuid.uuid4().hex, 'uid': user['id'], 'stamp': now(), 'payload': json.dumps(record, allow_nan=False)})
        app.state.audit(project['id'], user['id'], 'protocol.review',
                        {'protocol_id': docid, 'status': value.status, 'source_sha256': doc['source_sha256'], 'extraction_revision': revision})
        return get(project['id'], docid)

    @router.post('/protocols/availability/audit')
    def audit(req: Request, value: Availability):
        app.state.require_project(req)
        try:
            return availability_audit(value.prediction_at, value.feature_timestamps)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None

    @router.post('/protocols/complexity/rubric')
    def rubric(req: Request, value: Rubric):
        app.state.require_project(req)
        try:
            return domain_score(value.scores, value.weights)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None

    app.include_router(router)


def read_revision_reviews(store, project_id: str, document_id: str, revision: int) -> list:
    rows = store.execute('''
        SELECT * FROM v5_protocol_reviews
        WHERE project_id=:pid AND protocol_id=:id
          AND COALESCE(CAST(payload AS jsonb)->>'extraction_revision', '1')=:rev
        ORDER BY created_at DESC, id DESC
    ''', {'pid': project_id, 'id': document_id, 'rev': str(revision)}, True)
    return [{**row, 'payload': json.loads(row['payload'])} for row in rows]


def retrieve_project_evidence(app, project_id: str, query: str) -> list:
    """Small lexical retrieval, explicitly not a biomedical embedding index."""
    rows = app.state.platform_store.execute('SELECT id,title,payload FROM v5_protocols WHERE project_id=:pid ORDER BY created_at DESC', {'pid': project_id}, True)
    terms = set(re.findall(r'[a-zA-Z]{4,}', query.lower()))
    found = []
    for row in rows[:40]:
        doc = json.loads(row['payload'])
        revision = doc.get('extraction_revision', 1)
        reviews = read_revision_reviews(app.state.platform_store, project_id, row['id'], revision)
        status = reviews[0]['payload']['status'] if reviews else 'pending'
        if status == 'rejected' or (revision > 1 and not reviews):
            continue
        for e in doc['evidence']:
            score = sum(t in e['quote'].lower() for t in terms)
            if score:
                found.append((score, {'document_id': row['id'], 'title': row['title'], 'page': e['page'], 'section': e['section'], 'text': e['quote'], 'source_sha256': doc['source_sha256'], 'review_status': status, 'extraction_revision': revision}))
    found.sort(key=lambda item: item[0], reverse=True)
    return [item[1] for item in found[:5]]
