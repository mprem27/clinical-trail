"""Verify the workbench boundary with a simulated CDISC Library response."""
import hashlib
import json

from fastapi.testclient import TestClient
import httpx

from backend.app import cdisc_library
from backend.app.config import Settings
from backend.app.main import create_app


def workspace(tmp_path, **settings):
    return TestClient(create_app(Settings(
        storage_dir=str(tmp_path), auth_mode='local', _env_file=None, **settings,
    )))


def test_cdisc_metadata_requests_and_provenance(tmp_path, monkeypatch):
    retrieved = {'name': 'Simulated library response'}
    sent = []

    def reply(request):
        sent.append(request)
        return httpx.Response(200, json=retrieved)

    with httpx.Client(transport=httpx.MockTransport(reply)) as remote:
        monkeypatch.setattr(cdisc_library.httpx, 'stream', remote.stream)
        with workspace(tmp_path, cdisc_api_key='software-only-key') as app:
            assert app.get('/api/v5/standards/sdtm-domain', params={'version': 'other', 'domain': 'DM'}).status_code == 422
            assert app.get('/api/v5/standards/terminology-codelist', params={
                'standard':'sdtm', 'release':'2026-02-30', 'code':'C66731',
            }).status_code == 422
            assert not sent
            catalog = app.get('/api/v5/standards/catalog')
            response = app.get('/api/v5/standards/sdtm-domain', params={'version': '3.4', 'domain': 'dm'})
            cdash = app.get('/api/v5/standards/cdash-domain', params={'version':'2.1', 'domain':'vs'})
            adam = app.get('/api/v5/standards/adam-structure', params={'version':'1.2', 'structure':'adsl'})
            terms = app.get('/api/v5/standards/terminology-codelist', params={
                'standard':'sdtm', 'release':'2026-03-27', 'code':'c66731',
            })
    assert all(item.status_code == 200 for item in (catalog, response, cdash, adam, terms))
    assert [str(x.url) for x in sent] == [
        'https://library.cdisc.org/api/mdr/products',
        'https://library.cdisc.org/api/mdr/sdtmig/3-4/datasets/DM',
        'https://library.cdisc.org/api/mdr/cdashig/2-1/domains/VS',
        'https://library.cdisc.org/api/mdr/adam/adamig-1-2/datastructures/ADSL',
        'https://library.cdisc.org/api/mdr/ct/packages/sdtmct-2026-03-27/codelists/C66731',
    ]
    assert all(x.headers['api-key'] == 'software-only-key' for x in sent)
    assert response.headers['cache-control'] == 'no-store'
    assert 'software-only-key' not in response.text
    assert response.json()['metadata'] == retrieved
    assert response.json()['source_sha256'] == hashlib.sha256(json.dumps(retrieved, separators=(',', ':')).encode()).hexdigest()


def test_missing_key_returns_actionable_response(tmp_path):
    with workspace(tmp_path, cdisc_api_key='') as app:
        result = app.get('/api/v5/standards/catalog')
    assert result.status_code == 503
    assert 'CDISC_API_KEY' in result.json()['detail']


def test_library_entitlement_error_preserves_workbench_session(tmp_path, monkeypatch):
    with httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(403))) as remote:
        monkeypatch.setattr(cdisc_library.httpx, 'stream', remote.stream)
        with workspace(tmp_path, cdisc_api_key='software-only-key') as app:
            result = app.get('/api/v5/standards/catalog')
            bootstrap = app.get('/api/v5/bootstrap')
    assert result.status_code == 503
    assert 'entitlement' in result.json()['detail']
    assert bootstrap.status_code == 200
