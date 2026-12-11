"""Exercise validator report limits and aggregate-only disclosure."""
from hashlib import sha256
import io
import json
import os
from pathlib import Path

from fastapi.testclient import TestClient
from openpyxl import Workbook
import pytest

from backend.app.config import Settings
from backend.app.main import create_app
from backend.app.services.clinical_validation import ValidationReportError, summarize_validation_report


def core_report():
    return json.dumps({
        'Conformance_Details': {'CORE_Engine_Version': '1.0.0', 'Standard': 'SDTMIG', 'Version': 'V3.4'},
        'Dataset_Details': [{'filename': 'DM', 'path': 'private-folder/dm.xpt'}],
        'Issue_Summary': [{'dataset': 'DM', 'core_id': 'CORE-000047', 'issues': 3}],
        'Rules_Report': [{'status': state} for state in ('ISSUE REPORTED', 'SUCCESS', 'SKIPPED', 'EXECUTION ERROR')],
        'Issue_Details': [{'USUBJID': 'sensitive-participant'}],
    }).encode()


def pinnacle_report(count=4):
    workbook = Workbook()
    workbook.active.title = 'Datasets Summary'
    summary = workbook.create_sheet('Issue Summary')
    summary.append(['Issue Summary'])
    summary.append(['Source', 'Pinnacle 21 ID', 'Message', 'Severity', 'Found'])
    summary.append(['DM'])
    summary.append([None, 'SD0001', 'Example finding', 'Error', count])
    details = workbook.create_sheet('Details')
    details.append(['Sensitive record'])
    output = io.BytesIO()
    workbook.save(output)
    workbook.close()
    return output.getvalue()


@pytest.mark.parametrize('source, filename, raw, count', [
    ('cdisc-core', 'synthetic.json', core_report(), 3),
    ('pinnacle21', 'synthetic.xlsx', pinnacle_report(), 4),
], ids=['core-json', 'pinnacle-xlsx'])
def test_upload_reports_only_aggregate_findings(tmp_path, source, filename, raw, count):
    settings = Settings(storage_dir=str(tmp_path), auth_mode='local', _env_file=None)
    with TestClient(create_app(settings)) as client:
        response = client.post(f'/api/v5/clinical-programming/validation-report/{source}',
                               files={'file': (filename, raw)})
        assert response.status_code == 200, response.text
        assert response.headers['cache-control'] == 'no-store'
        assert 'sensitive' not in response.text.lower() and 'private-folder' not in response.text
        result = response.json()
        assert result['reported_occurrences'] == count and result['issue_summary_rows'] == 1
        assert result['source_sha256'] == sha256(raw).hexdigest()
        assert result['issues'][0]['dataset'] == 'DM'
        if source == 'cdisc-core':
            assert result['rule_status_counts'] == {'ISSUE REPORTED': 1, 'SUCCESS': 1, 'SKIPPED': 1, 'EXECUTION ERROR': 1}


@pytest.mark.parametrize('source, raw', [
    ('cdisc-core', b'<html>error</html>'),
    ('cdisc-core', b'{"Issue_Summary": []}'),
    ('pinnacle21', b'Not a workbook'),
    ('pinnacle21', pinnacle_report('=2+2')),
], ids=['html-error', 'incomplete-core-report', 'unreadable-xlsx', 'formula-count'])
def test_rejects_malformed_validator_output(source, raw):
    with pytest.raises(ValidationReportError):
        summarize_validation_report(raw, source)


def test_reread_real_core_report():
    filename = os.getenv('CTI_TEST_CORE_REPORT')
    if not filename:
        pytest.skip('Set CTI_TEST_CORE_REPORT to the full CORE JSON report for the synthetic DM fixture.')
    data = summarize_validation_report(Path(filename).read_bytes(), 'cdisc-core')
    assert data['metadata'] == {'engine_version': '1.0.0', 'standard': 'SDTMIG', 'standard_version': 'V3.4', 'datasets': 1}
    assert data['rule_status_counts'] == {'SKIPPED': 395, 'SUCCESS': 153, 'ISSUE REPORTED': 14}
    assert data['issue_summary_rows'] == 14 and data['reported_occurrences'] == 20


def test_reread_real_pinnacle_report():
    filename = os.getenv('CTI_TEST_P21_REPORT')
    if not filename:
        pytest.skip('Set CTI_TEST_P21_REPORT to the Pinnacle 21 XLSX report for the synthetic DM fixture.')
    data = summarize_validation_report(Path(filename).read_bytes(), 'pinnacle21')
    assert data['metadata']['engine_version'] == '4.2.0'
    assert data['metadata']['engine_label'] == 'FDA 2508.1'
    assert 'MedDRA not configured' in data['metadata']['warnings']
    assert 'SNOMED not configured' in data['metadata']['warnings']
    assert data['issue_summary_rows'] == 23 and data['reported_occurrences'] == 24
    assert {issue['dataset'] for issue in data['issues']} == {'GLOBAL', 'DM'}
