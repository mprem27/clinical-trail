"""Extract bounded, dataset-level summaries from external validator reports."""
from collections import Counter
from hashlib import sha256
from io import BytesIO
from itertools import islice
import json
import re
from zipfile import BadZipFile, ZipFile

from defusedxml.common import DefusedXmlException
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException


MAX_REPORT_BYTES = 5 * 1024 * 1024
MAX_REPORT_ROWS = 10_000
MAX_ISSUE_PREVIEW = 200
CORE_STATES = {'SUCCESS', 'ISSUE REPORTED', 'SKIPPED', 'EXECUTION ERROR'}
P21_COLUMNS = {
    'dataset': {'dataset', 'datasetname', 'domain', 'source'},
    'rule': {'pinnacle21id', 'p21id', 'ruleid', 'issueid', 'id'},
    'count': {'count', 'found', 'issues', 'issuecount', 'occurrences'},
    'severity': {'severity', 'type'},
}


class ValidationReportError(ValueError):
    pass


def summarize_validation_report(raw: bytes, source: str) -> dict:
    if not raw or len(raw) > MAX_REPORT_BYTES:
        raise ValidationReportError('Provide a validator report up to 5 MiB.')
    if source == 'cdisc-core':
        metadata, issues, outcomes = _core_summary(raw)
    elif source == 'pinnacle21':
        metadata, issues, outcomes = _p21_summary(raw)
    else:
        raise ValidationReportError('Select the validator that exported the report.')
    return {
        'source': source,
        'source_sha256': sha256(raw).hexdigest(),
        'metadata': metadata,
        'rule_status_counts': dict(outcomes),
        'issue_summary_rows': len(issues),
        'reported_occurrences': sum(issue['count'] for issue in issues),
        'issues': issues[:MAX_ISSUE_PREVIEW],
    }


def _label(value, *, optional=False) -> str:
    if optional and value in (None, ''):
        return ''
    # Keep only aggregate identifiers. Record values, local paths and free-form messages are excluded.
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_. ()-]{0,79}', value):
        raise ValidationReportError('Invalid dataset or rule identifier in the report summary.')
    return value


def _issue(dataset, rule, count, severity='') -> dict:
    if type(count) is float and count.is_integer():
        count = int(count)
    if type(count) is not int or not 1 <= count <= 100_000_000:
        raise ValidationReportError('Invalid occurrence count in the report summary.')
    return {'dataset': _label(dataset), 'rule': _label(rule), 'count': count,
            'severity': _label(severity, optional=True)}


def _core_summary(raw: bytes) -> tuple[dict, list[dict], Counter]:
    try:
        report = json.loads(raw)
    except (ValueError, UnicodeError, RecursionError):
        raise ValidationReportError('Upload a valid CDISC CORE JSON report.') from None
    if not isinstance(report, dict):
        raise ValidationReportError('Upload a CDISC CORE conformance report with a rule report.')
    conformance = report.get('Conformance_Details')
    entries = [report.get(key) for key in ('Dataset_Details', 'Issue_Summary', 'Rules_Report')]
    if not isinstance(conformance, dict) or any(
        not isinstance(rows, list) or len(rows) > MAX_REPORT_ROWS or
        any(not isinstance(row, dict) for row in rows) for rows in entries
    ):
        raise ValidationReportError('The CORE report is missing summary sections or exceeds 10,000 rows per section.')
    datasets, summaries, rules = entries
    if not datasets or not rules:
        raise ValidationReportError('The CORE export must include a dataset and at least one reported rule.')
    metadata = {
        'engine_version': _label(conformance.get('CORE_Engine_Version')),
        'standard': _label(conformance.get('Standard')),
        'standard_version': _label(conformance.get('Version')),
        'datasets': len(datasets),
    }
    outcomes = Counter(row.get('status') if isinstance(row.get('status'), str)
                       and row['status'] in CORE_STATES else 'OTHER' for row in rules)
    issues = [_issue(row.get('dataset'), row.get('core_id'), row.get('issues')) for row in summaries]
    return metadata, issues, outcomes


def _worksheet_columns(values) -> dict:
    names = [re.sub(r'[^a-z0-9]', '', value.lower()) if isinstance(value, str) else '' for value in values]
    return {key: next((index for index, name in enumerate(names) if name in aliases), None)
            for key, aliases in P21_COLUMNS.items()}


def _p21_rows(sheet) -> list[dict]:
    rows = sheet.iter_rows(min_row=1, max_col=50, values_only=True)
    for values in islice(rows, 15):
        columns = _worksheet_columns(values)
        if all(columns[key] is not None for key in ('dataset', 'rule', 'count')):
            break
    else:
        raise ValidationReportError('The Pinnacle 21 Issue Summary needs dataset, rule ID and count columns.')
    results = []
    group = None
    for index, values in enumerate(rows):
        if index >= MAX_REPORT_ROWS:
            raise ValidationReportError('The Issue Summary exceeds the 10,000-row import limit.')
        dataset, rule, count = (values[columns[key]] for key in ('dataset', 'rule', 'count'))
        if dataset is None and rule is None and count is None:
            continue
        if dataset is not None and rule is None and count is None:
            group = _label(dataset)
            continue
        severity = values[columns['severity']] if columns['severity'] is not None else None
        results.append(_issue(dataset or group, rule, count, severity))
    return results


def _p21_metadata(sheet) -> dict:
    metadata = {}
    warnings = []
    for (value,) in sheet.iter_rows(max_row=50, max_col=1, values_only=True):
        if not isinstance(value, str):
            continue
        version = re.fullmatch(r'Software Version:\s*([0-9][0-9.]{0,15})', value)
        engine = re.fullmatch(r'Validation Engine Name:\s*([A-Za-z0-9 .-]{1,25})', value)
        if version:
            metadata['engine_version'] = version.group(1)
        if engine:
            metadata['engine_label'] = engine.group(1)
        if value.startswith('Problems with your Validator installation detected'):
            warnings.append('The original report flags validator configuration limitations.')
        if value in {'MedDRA not configured', 'SNOMED not configured'}:
            warnings.append(value)
    return {**metadata, 'warnings': warnings}


def _p21_summary(raw: bytes) -> tuple[dict, list[dict], Counter]:
    try:
        with ZipFile(BytesIO(raw)) as archive:
            parts = archive.infolist()
            if len(parts) > 250 or sum(part.file_size for part in parts) > 40 * 1024 * 1024:
                raise ValidationReportError('The expanded Pinnacle 21 workbook exceeds the report limits.')
            if any(part.filename.lower().endswith('vbaproject.bin') or part.flag_bits & 1 for part in parts):
                raise ValidationReportError('Upload an unencrypted, macro-free Pinnacle 21 workbook.')
        book = load_workbook(BytesIO(raw), read_only=True, keep_links=False)
        try:
            sheets = {name.strip().lower(): name for name in book.sheetnames}
            if 'issue summary' not in sheets or not {'datasets summary', 'dataset summary'} & sheets.keys():
                raise ValidationReportError('The workbook needs Pinnacle 21 dataset and Issue Summary worksheets.')
            issues = _p21_rows(book[sheets['issue summary']])
            metadata = _p21_metadata(book[sheets['validation summary']]) if 'validation summary' in sheets else {}
        finally:
            book.close()
    except (BadZipFile, DefusedXmlException, InvalidFileException, IndexError, KeyError, OSError, SyntaxError) as exc:
        raise ValidationReportError('Upload a readable Pinnacle 21 XLSX validation report.') from exc
    return metadata, issues, Counter()
