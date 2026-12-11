"""Verify isolated R output and the participant-data boundary."""
import csv
import hashlib
import io
import json
import os
from pathlib import Path
from xml.etree import ElementTree
import zipfile

from fastapi.testclient import TestClient
import pytest

from backend.app.config import PROJECT_ROOT, Settings
from backend.app.main import create_app
from backend.app.services.clinical_programming import ClinicalInputError, validate_subject_csv


SAMPLE = PROJECT_ROOT / 'data' / 'sample' / 'clinical-subjects-synthetic.csv'


@pytest.mark.parametrize('bad, message', [
    (b'nct_id,title,enrollment\nNCT00000001,Research results,100\n', 'participant template'),
    (None, 'duplicates a participant'),
    (b'2025-02-30', 'full calendar date'),
])
def test_rejects_aggregate_or_inconsistent_participant_rows(bad, message):
    raw = SAMPLE.read_bytes()
    if bad is None:
        raw = raw + raw.splitlines()[1] + b'\n'
    elif bad == b'2025-02-30':
        raw = raw.replace(b'2025-01-10', bad)
    else:
        raw = bad
    with pytest.raises(ClinicalInputError, match=message):
        validate_subject_csv(raw)


def test_missing_local_r_reports_configuration(tmp_path):
    settings = Settings(storage_dir=str(tmp_path), auth_mode='local',
                        clinical_rscript=str(tmp_path / 'Rscript.exe'), _env_file=None)
    with TestClient(create_app(settings)) as client:
        assert not client.get('/api/v5/clinical-programming/status').json()['rscript_available']
        response = client.post('/api/v5/clinical-programming/subject-mapping',
                               files={'file': ('subjects.csv', SAMPLE.read_bytes(), 'text/csv')})
        assert response.status_code == 503
        assert 'CLINICAL_RSCRIPT' in response.json()['detail']


def test_live_r_returns_verified_subject_drafts(tmp_path):
    executable = os.getenv('CTI_TEST_RSCRIPT', '')
    if not executable or not Path(executable).is_file():
        pytest.skip('Set CTI_TEST_RSCRIPT and optionally CTI_TEST_R_LIBRARY to run the native R integration.')
    settings = Settings(storage_dir=str(tmp_path), auth_mode='local',
                        clinical_rscript=executable, clinical_r_library=os.getenv('CTI_TEST_R_LIBRARY', ''),
                        _env_file=None)
    raw = SAMPLE.read_bytes()
    with TestClient(create_app(settings)) as client:
        endpoint = '/api/v5/clinical-programming/subject-mapping'
        rejected = client.post(endpoint, files={'file': ('registry.csv', b'nct_id,title\nNCT00000001,Fixture', 'text/csv')})
        assert rejected.status_code == 422
        response = client.post(endpoint, files={'file': ('subjects.csv', raw, 'text/csv')})
        assert response.status_code == 200, response.text[:500]
        assert response.headers['content-type'] == 'application/zip'
        assert response.headers['cache-control'] == 'no-store'
    with zipfile.ZipFile(io.BytesIO(response.content)) as output:
        manifest = json.loads(output.read('manifest.json'))
        assert manifest['rows'] == 3 and manifest['transport_version'] == 5
        assert manifest['input_sha256'] == hashlib.sha256(raw).hexdigest()
        assert set(output.namelist()) == {'dm.csv', 'dm.xpt', 'dm-define.xml', 'adsl.csv', 'adsl.xpt',
                                        'adsl-define.xml', 'r-runtime.csv', 'manifest.json',
                                        'participant-summary.csv', 'missing-inputs.csv'}
        assert manifest['define_xml']['context'] == 'Other'
        for file, digest in manifest['files'].items():
            assert hashlib.sha256(output.read(file)).hexdigest() == digest
        assert output.read('dm.xpt').startswith(b'HEADER RECORD')
        assert output.read('adsl.xpt').startswith(b'HEADER RECORD')
        rows = list(csv.DictReader(io.StringIO(output.read('adsl.csv').decode('utf-8'))))
        assert [row['TRTSDT'] for row in rows] == ['2025-01-10', '', '2025-01-16']
        assert rows[0]['SUBJID'] == '001' and rows[2]['AGE'] == ''
        assert rows[2]['TRT01P'] == 'Example A' and rows[2]['TRT01A'] == 'Example B'
        summary = list(csv.DictReader(io.StringIO(output.read('participant-summary.csv').decode('utf-8'))))
        assert [(row['SCOPE'], row['PARTICIPANTS']) for row in summary] == [
            ('Overall', '3'), ('Planned arm', '2'), ('Planned arm', '1'),
        ]
        assert summary[0]['AGE_OBSERVED'] == '2' and summary[0]['AGE_MISSING'] == '1'
        assert summary[0]['AGE_MEDIAN'] == '49.5' and summary[0]['FIRST_TREATMENT_DATE_RECORDED'] == '2'
        assert summary[2]['AGE_SD'] == ''
        missing = list(csv.DictReader(io.StringIO(output.read('missing-inputs.csv').decode('utf-8'))))
        assert [row['FIRST_TREATMENT_DATE_MISSING'] for row in missing] == ['FALSE', 'TRUE', 'FALSE']
        namespaces = {'odm':'http://www.cdisc.org/ns/odm/v1.3', 'def':'http://www.cdisc.org/ns/def/v2.1',
                      'xlink':'http://www.w3.org/1999/xlink'}
        for stem in ('dm', 'adsl'):
            root = ElementTree.fromstring(output.read(f'{stem}-define.xml'))
            assert root.attrib[f'{{{namespaces["def"]}}}Context'] == 'Other'
            leaf = root.find('.//def:leaf', namespaces)
            assert leaf.attrib[f'{{{namespaces["xlink"]}}}href'] == f'{stem}.xpt'
            header = next(csv.reader(io.StringIO(output.read(f'{stem}.csv').decode('utf-8'))))
            assert header == [node.attrib['Name'] for node in root.findall('.//odm:ItemDef', namespaces)]
