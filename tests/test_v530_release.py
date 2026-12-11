import re
import time

from fastapi.testclient import TestClient

from backend.app.main import create_app
from backend.app import v52
from test_v5_platform import PASSWORD, config_at, setup


def test_password_recovery_single_use_and_revokes_sessions(tmp_path, monkeypatch):
    outbox = []
    monkeypatch.setattr(v52, 'send_account_email', lambda config,email,subject,message: outbox.append(message))
    app = create_app(config_at(tmp_path, mail_api_key='mock-test-key', mail_from='cti@example.org', public_base_url='https://cti.example.org'))
    with TestClient(app) as client:
        setup(client)
        cookie = client.cookies.get('cti_session')
        unknown = client.post('/api/v5/auth/forgot-password', json={'email':'missing@example.org'})
        known = client.post('/api/v5/auth/forgot-password', json={'email':'owner@example.org'})
        assert known.status_code == unknown.status_code == 202
        assert known.json() == unknown.json()
        assert len(outbox)==1
        token = re.search(r'token=([A-Za-z0-9_-]{43})', outbox[0])[1]
        assert token not in known.text
        app.state.platform_store.execute('UPDATE v53_password_resets SET expires_at=:past', {'past':time.time()-1})
        reset = {'token':token,'new_password':'the replacement password 123'}
        assert client.post('/api/v5/auth/reset-password',json=reset).status_code==400
        assert client.post('/api/v5/auth/forgot-password', json={'email':'owner@example.org'}).status_code==202
        reset['token']=re.search(r'token=([A-Za-z0-9_-]{43})',outbox[-1])[1]
        assert client.post('/api/v5/auth/reset-password',json=reset).status_code==200
        assert client.post('/api/v5/auth/reset-password',json=reset).status_code==400
        with TestClient(app, cookies={'cti_session':cookie}) as other:
            assert other.get('/api/v5/auth/me').status_code==401
        login = {'email':'owner@example.org','password':PASSWORD}
        assert client.post('/api/v5/auth/login',json=login).status_code==401
        login['password']=reset['new_password']
        assert client.post('/api/v5/auth/login',json=login).status_code==200


def test_validation_lab_serves_frozen_reviewer_results(tmp_path):
    with TestClient(create_app(config_at(tmp_path))) as client:
        setup(client)
        project = client.post('/api/v5/projects', json={'name': 'Reviewer evidence'}).json()
        response = client.get('/api/v1/reviewer-validation', headers={'X-Project-ID': project['id']})
        assert response.status_code == 200
        evidence = response.json()
        assert evidence['source_records'] == 101135
        assert evidence['temporal']['overall']['verified_baselines'] == 4503
        assert evidence['paired_reassessment']['matched_count'] == 4629
        assert evidence['expert_pci']['archive_linked_n'] == 14
        assert evidence['workload']['panel_minutes_per_full_feasibility_discussion'] == 90
        assert evidence['expert_version_audit']['verified_exact_rated_versions'] == 0
        public = evidence['public_validation']
        assert public['matched_rating_records'] == 243
        assert public['exact_rated_revision_matches'] == 0
        assert public['cohort_scenario_passes'] == 0
        assert {row['year']: row['known_misses'] for row in public['risk_cohorts']} == {'2022': 365, '2023': 267}
        cutoffs = [
            [point['point']['cutoff'] for point in cohort['risk_operating_points']]
            for cohort in evidence['temporal']['cohorts'].values()
        ]
        assert cutoffs == [[0.65, 0.47, 0.34], [0.65, 0.47, 0.34]]


def test_matching_filtered_completeness_and_listing(tmp_path):
    app=create_app(config_at(tmp_path))
    with TestClient(app) as client:
        setup(client)
        project=client.post('/api/v5/projects',json={'name':'Reporting checks'}).json()
        client.headers['X-Project-ID']=project['id']
        uploaded=client.post('/api/v1/datasets/upload',files={'file':('trial.csv',b'nct_id,title,phase,enrollment\nNCT1,One,PHASE2,\nNCT2,Two,PHASE2,0\nNCT3,Three,PHASE3,20\n','text/csv')})
        assert uploaded.status_code in {200,201}, uploaded.text
        dataset=uploaded.json()['id']
        phase='PHASE2'
        graph=client.post('/api/v1/overview/graphs',json={'dataset_id':dataset,'graphs':['missingness'],'phase':phase}).json()
        table=client.get(f'/api/v1/clinical-tables/{dataset}',params={'phase':phase}).json()
        listing=client.get(f'/api/v1/clinical-tables/{dataset}',params={'phase':phase,'field':'enrollment'}).json()
        assert table['cohort_rows']==graph['row_count']==2
        assert table['completeness']==graph['computed_data']['missingness']['fields']
        assert listing['missing_rows']==1 and [row['nct_id'] for row in listing['items']]==['NCT1']
        assert table['characteristics'][0]['median_reported_enrollment']==0
        assert client.get('/api/v1/exports/studies.csv',params={'dataset_id':dataset}).text.splitlines()[0].endswith('fixed_reference_pci')
