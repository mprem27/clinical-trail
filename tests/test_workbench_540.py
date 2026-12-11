"""Release regressions using public records and explicitly synthetic import fixtures."""
import io
from pathlib import Path
import json
import pytest
import pandas as pd
from fastapi.testclient import TestClient
from backend.app.main import create_app
from backend.app.config import Settings, PROJECT_ROOT
from backend.app.services.protocol_service import extract_document

@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(Settings(storage_dir=str(tmp_path),auth_mode='local',_env_file=None))) as api:
        yield api

def test_study_101_uses_approved_registry_and_filters(client):
    table=pd.read_csv(PROJECT_ROOT/'data/starter/trials.csv').head(101)
    ds=client.post('/api/v1/datasets/upload',files={'file':('records.csv',table.to_csv(index=False).encode())}).json()
    base={'dataset_id':ds['id'],'task':'duration','limit':1}
    trial=table.iloc[100].nct_id
    for selection in [{'nct_id':trial},{'offset':100}]:
        response=client.post('/api/v5/inference/batch',json={**base,**selection})
        assert response.status_code==201,response.text
        run=response.json()
        assert run['items'][0]['nct_id']==trial and run['model']['id']=='registry-duration-v5205'
    filtered=client.post('/api/v5/inference/batch',json={**base,'phase':table.iloc[0].phase})
    assert filtered.status_code==201
    assert filtered.json()['selection']['matched']==int(table.phase.eq(table.iloc[0].phase).sum())

def test_sheet_mapping_and_exact_duplicates(client):
    book=io.BytesIO()
    with pd.ExcelWriter(book,engine='openpyxl') as writer:
        pd.DataFrame([{'Note':'Cover'}]).to_excel(writer,sheet_name='Cover',index=False)
        pd.DataFrame([{'ID':'NCT00000001','Label':'Software fixture'}]*2).to_excel(writer,sheet_name='Trials',index=False)
    files={'file':('check.xlsx',book.getvalue())}
    preview=client.post('/api/v1/datasets/upload',files=files,data={'preview':'true','worksheet':'Trials'}).json()
    assert preview['sheets']==['Cover','Trials'] and preview['total']==2
    upload=client.post('/api/v1/datasets/upload',files=files,data={'worksheet':'Trials','mapping':json.dumps({'ID':'nct_id','Label':'title'}),'deduplicate':'true'})
    assert upload.status_code==201,upload.text
    assert upload.json()['row_count']==1 and upload.json()['provenance']['identical_duplicates_removed']==1


@pytest.mark.parametrize("task", ["duration", "phase"])
def test_batch_loads_once_and_preserves_single_study_predictions(client, monkeypatch, task):
    import joblib
    from unittest.mock import Mock
    from backend.app.services.data_service import json_clean
    from backend.app.services.phase_service import normalize_phase_input
    from src.clinical_trial_intelligence.phase_model import predict_phase
    from src.clinical_trial_intelligence.research import predict_trial

    registry = client.app.state.project_registry("local")
    service = client.app.state.model_registry
    chosen = service.resolve("local", registry, task=task, model_id="active")
    rows = json_clean(pd.read_csv(PROJECT_ROOT / "data/starter/trials.csv").head(2).to_dict("records"))
    expected = [
        predict_phase(normalize_phase_input(row, chosen["manifest"]), chosen["directory"])
        if task == "phase" else predict_trial(row, chosen["directory"], chosen["branch"])
        for row in rows
    ]
    assert all(item["status"] == "available" for item in expected)
    load = Mock(wraps=joblib.load)
    monkeypatch.setattr(joblib, "load", load)
    result = service.infer_rows("local", registry, rows, {"id": "regression"}, task=task)
    assert load.call_count == 1
    assert [item["prediction"] for item in result["items"]] == json_clean(expected)

def test_protocol_duplicate_and_page_evidence(client):
    data={'title':'Software regression','text':'Target enrollment: 120\nNumber of arms: 3\nPrimary endpoints: 2'}
    a=client.post('/api/v5/protocols/text',json=data);b=client.post('/api/v5/protocols/text',json=data)
    assert a.status_code==b.status_code==201 and a.json()['id']==b.json()['id']
    assert a.json()['evidence'][0]['page']==1
    review={'status':'corrected','notes':'Checked the source page','fields':{'enrollment':130},'source_pages':{'enrollment':1}}
    url='/api/v5/protocols/'+a.json()['id']+'/review'
    checked=client.post(url,json=review)
    assert checked.status_code<300 and checked.json()['reviews'][0]['payload']['source_pages']=={'enrollment':1}
    assert client.post(url,json={**review,'source_pages':{'enrollment':2}}).status_code==422


def test_reextract_archives_the_earlier_human_review(client):
    from backend.app.v5_protocol import retrieve_project_evidence

    sample = ('STUDY DESIGN\nA randomized study for a software test.\n'
              'Target enrollment: 120\nSchedule of activities\nVisit 2 at Week 4.')
    uploaded = client.post('/api/v5/protocols/text', json={'title': 'Old protocol', 'text': sample})
    assert uploaded.status_code == 201, uploaded.text
    doc = uploaded.json()
    path = '/api/v5/protocols/' + doc['id']
    store = client.app.state.platform_store
    archived_format = {'key': doc['id']}
    # Match the shape of an extraction saved before the outline and revision fields existed.
    row = store.one('SELECT payload FROM v5_protocols WHERE id=:key', archived_format)
    old = json.loads(row['payload'])
    for key in ('outline', 'extraction_revision', 'extracted_at'):
        del old[key]
    store.execute('UPDATE v5_protocols SET payload=:payload WHERE id=:key',
                  {**archived_format, 'payload': json.dumps(old)})
    review = {'status': 'corrected', 'notes': 'Checked enrollment on page one.',
              'fields': {'enrollment': 130}, 'source_pages': {'enrollment': 1}}
    previous = client.post(path + '/review', json=review).json()
    assert previous['reviewed_features']['enrollment'] == 130
    assert retrieve_project_evidence(client.app, doc['project_id'], 'enrollment')

    response = client.post(path + '/reextract', json={'expected_revision': 1})
    assert response.status_code == 200, response.text
    current = response.json()
    assert current['source_sha256'] == doc['source_sha256']
    assert [r['revision'] for r in current['extraction_history']] == [2, 1]
    assert current['extraction_revision'] == 2 and current['review_status'] == 'pending'
    assert 'reviewed_features' not in current and current['reviews'] == []
    assert not retrieve_project_evidence(client.app, doc['project_id'], 'enrollment')
    assert current['outline']['visits'][0]['label'] == 'Visit 2'
    original = client.get(path + '/extractions/1').json()
    assert original['reviews'] == previous['reviews']
    assert original['reviewed_features']['enrollment'] == 130
    assert original['current_extraction_revision'] == 2
    assert 'outline' not in original

    assert client.post(path + '/review', json=review).status_code == 409
    assert client.post(path + '/reextract', json={'expected_revision': 1}).status_code == 409
    same = client.post(path + '/reextract', json={'expected_revision': 2})
    assert same.json()['extraction_revision'] == 2
    result = client.post(path + '/review', json={**review, 'extraction_revision': 2})
    assert result.status_code == 200
    assert result.json()['reviewed_features']['enrollment'] == 130
    assert client.get(path + '/extractions/1').json()['reviews'] == previous['reviews']


def test_reextract_validates_original_bytes(client):
    uploaded = client.post('/api/v5/protocols/text', json={
        'title': 'Original', 'text': 'Study design\nAn illustrative protocol with simulated data.',
    }).json()
    protocol_dir = client.app.state.project_registry(uploaded['project_id']).root / 'protocols'
    (protocol_dir / (uploaded['id'] + '.txt')).write_text('Different original text.', encoding='utf-8')
    response = client.post('/api/v5/protocols/' + uploaded['id'] + '/reextract', json={'expected_revision': 1})
    assert response.status_code == 409
    assert 'checksum' in response.json()['detail']


def test_corrections_preserve_original_upload(client):
    import hashlib
    raw=b'nct_id,title,enrollment\nNCT00000001,Software test,invalid\n'
    files={'file':('test.csv',raw)}
    assert client.post('/api/v1/datasets/upload',files=files).status_code==422
    change=[{'row':2,'column':'enrollment','value':'9'}]
    response=client.post('/api/v1/datasets/upload',files=files,data={'corrections':json.dumps(change)})
    assert response.status_code==201,response.text
    dataset=response.json()
    assert dataset['sha256']==hashlib.sha256(raw).hexdigest() and dataset['provenance']['source_cell_corrections']==change
    record=client.get('/api/v1/studies/NCT00000001',params={'dataset_id':dataset['id']}).json()
    assert record['study']['enrollment']==9


def test_registry_resume_replays_intact_pages(tmp_path,monkeypatch):
    import httpx
    from backend.app.services import clinicaltrials_service as source
    attempts=[]
    def record(identifier):
        return {'protocolSection':{'identificationModule':{'nctId':identifier,'briefTitle':'Software fixture'}}}
    def reply(request):
        token=request.url.params.get('pageToken')
        attempts.append(token)
        if len(attempts)==2:
            return httpx.Response(503)
        if token is None:
            return httpx.Response(200,json={'studies':[record('NCT00000001')],'nextPageToken':'second'})
        return httpx.Response(200,json={'studies':[record('NCT00000002')]})
    factory=httpx.Client
    monkeypatch.setattr(source.httpx,'Client',lambda **kwargs:factory(transport=httpx.MockTransport(reply),**kwargs))
    with pytest.raises(source.RegistryImportError):
        source.fetch_trials('software',2,100000,tmp_path)
    assert len(list(tmp_path.glob('page-*.json')))==1
    raw,frame,info=source.fetch_trials('software',2,100000,tmp_path)
    assert attempts==[None,'second','second']
    assert list(frame.nct_id)==['NCT00000001','NCT00000002']
    assert len(json.loads(raw)['raw_response_pages'])==info['response_pages']==2

