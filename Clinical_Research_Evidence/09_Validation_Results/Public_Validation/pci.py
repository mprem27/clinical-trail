"""Extract independent 3CTN ratings and evaluate fixed PCI on public registry snapshots."""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from itertools import chain
import json
from pathlib import Path
import re
import sys

import numpy as np
import pandas as pd
import pymupdf
from scipy.stats import kendalltau, rankdata, spearmanr
from sklearn.metrics import cohen_kappa_score, confusion_matrix

from collect import ROOT
from collect import RAW, fetch

WORKSPACE = ROOT.parents[2]
PROJECT = WORKSPACE if (WORKSPACE / 'configs/formulas.json').exists() else WORKSPACE / 'Clinical-5.3.1'
EVIDENCE = WORKSPACE / 'V5.3.1_Review_Evidence'
ARCHIVE = EVIDENCE / 'archive'
RESULTS = ROOT / 'results'
sys.path[:0] = [str(PROJECT / 'scripts'), str(PROJECT)]

from archive_review import BASELINE, POSTING, archive_predictors, archive_rows, public_date
from backend.app.services.pci_service import PCI_SPEC, calculate_pci_details
from published_pci_review import expert_scores, listed_criteria
from src.clinical_trial_intelligence.nlp.text_features import text_complexity

NCT = re.compile(r'\bNCT\s*(\d{8})\b', re.I)
PERIOD = re.compile(r'Trials Added to the 3CTN Portfolio in (Y\d+(?:Q\d+)?)\s*\(([^)]+)\)', re.I)
ISO_DATE = re.compile(r'\b20\d{2}-\d{2}-\d{2}\b')
ORDINAL = {'Low': 0, 'Standard': 1, 'High': 2}
PCI_CAT = {'Low': 0, 'Medium': 1, 'High': 2}
COMPONENTS = {part['key']: part for part in PCI_SPEC['components']}
STRUCTURED = ['enrollment', 'number_of_arms', 'primary_outcomes', 'secondary_outcomes']
SIX = list(COMPONENTS)
LABELS = ('sponsor_protocol_label', 'phase', 'disease_category', 'rating', 'registry_link_label')


def dump(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False), encoding='utf-8')


def clean(text):
    return ' '.join((text or '').split())


def reporting_dates(text):
    text = re.sub(r'\bSept\b', 'Sep', text)
    raw = re.split(r'\s*[-–—−]\s*', text.strip())
    if len(raw) != 2:
        return None, None
    lhs, rhs = raw
    if ',' not in lhs:
        lhs += ', ' + rhs[-4:]
    dates = []
    for value in (lhs, rhs):
        for fmt in ('%B %d, %Y', '%b %d, %Y', '%B %d,%Y', '%b %d,%Y'):
            try:
                dates.append(datetime.strptime(value, fmt).date().isoformat())
                break
            except ValueError:
                continue
        else:
            return None, None
    return dates


def extract():
    RESULTS.mkdir(exist_ok=True)
    manifest = json.loads((ROOT / 'source-manifest.json').read_text(encoding='utf-8'))
    sources = {row['file_path']: row for row in manifest if row.get('file_path')}
    extracted, audit, rejects = [], [], []
    for path in sorted((RAW / '3ctn').glob('*.pdf')):
        rows_start = len(extracted)
        with pymupdf.open(path) as document:
            for page in document:
                page_text = clean(page.get_text())
                match = PERIOD.search(page_text)
                if not match or 'trial short title' not in page_text.lower():
                    continue
                period, period_text = match.groups()
                begin, end = reporting_dates(period_text)
                for table in page.find_tables().tables:
                    cells = [[clean(item) for item in row if clean(item)] for row in table.extract()]
                    if not cells or not any('trial short title' in cell.lower() for cell in cells[0]):
                        continue
                    header = ' '.join(cells[0]).lower()
                    order = list(LABELS)
                    if 'phase' in header and 0 <= header.find('disease site') < header.find('phase'):
                        order[1:3] = ['disease_category', 'phase']
                    if 'canadian trial' in header:
                        order.insert(4, 'registry_status')
                    for index, row in enumerate(cells[1:], 1):
                        if row == ['phase', 'rating', 'status'] or not row:
                            continue
                        provenance = {'report': path.name, 'report_pdf_page': page.number + 1, 'table_row': index,
                                      'reporting_period': period, 'reporting_period_text': period_text,
                                      'period_begin': begin, 'period_end': end,
                                      'source_url': sources[path.relative_to(ROOT).as_posix()]['source_url']}
                        if len(row) == len(order) - 1 and NCT.search(row[-1]):
                            if len(row) > 2 and row[-2] in ORDINAL:
                                row.insert(-1, '')
                        if len(row) != len(order):
                            rejects.append({**provenance, 'cells': row})
                            continue
                        record = dict(zip(order, row, strict=True))
                        link = record['registry_link_label']
                        nct = NCT.search(link)
                        record.update(provenance, nct_id='NCT' + nct[1] if nct else None,
                                      substudy_marker=link[nct.end():].strip() if nct else '',
                                      source_type='quarterly_report', exact_rated_revision=None)
                        extracted.append(record)
        audit.append({'filename': path.name, 'extracted_rows': len(extracted) - rows_start})
    pd.DataFrame(extracted).to_csv(RESULTS / '3ctn-ratings-all-reports.csv', index=False)
    dump(RESULTS / '3ctn-report-extraction-audit.json', {'files': audit, 'rows_requiring_reconciliation': rejects})
    by_key = defaultdict(list)
    for row in extracted:
        label = re.sub(r'[^a-z0-9]+', '', row['sponsor_protocol_label'].lower())
        if row['nct_id']:
            # Keep separate consortium labels and lettered registry substudies.
            key = row['nct_id'], row['substudy_marker'].upper(), label
            by_key[key].append(row)
    cohort = []
    for key, rows in sorted(by_key.items()):
        first = min(rows, key=lambda row: (row['period_end'] or '9999', row['report']))
        cohort.append({**first, 'identifier': '|'.join(key), 'reported_count': len(rows),
                       'repeated_rating_conflict': len({row['rating'] for row in rows}) != 1,
                       'reported_in': '; '.join(dict.fromkeys(row['report'] for row in rows))})
    pd.DataFrame(cohort).to_csv(RESULTS / '3ctn-ratings-cohort.csv', index=False)
    print(f'{len(extracted)} raw ratings, {len(cohort)} distinct NCT/label/substudy records, {len(rejects)} reconciliation rows')


def load_cohort():
    return pd.read_csv(RESULTS / '3ctn-ratings-cohort.csv', keep_default_na=False)


def current_registry():
    ids = sorted(set(load_cohort().nct_id))
    arguments = [(f'https://clinicaltrials.gov/api/v2/studies/{key}', f'registry/current/{key}.json', 'json') for key in ids]
    with ThreadPoolExecutor(max_workers=7) as pool:
        entries = list(pool.map(lambda item: fetch(*item), arguments))
        protocol_args = []
        for item in entries:
            if not item['file_path']:
                continue
            response = json.loads((ROOT / item['file_path']).read_text(encoding='utf-8'))
            key = response['protocolSection']['identificationModule']['nctId']
            if Path(item['file_path']).stem != key:
                raise ValueError('ClinicalTrials.gov API response trial ID mismatch.')
            for document in response.get('documentSection', {}).get('largeDocumentModule', {}).get('largeDocs', []):
                name = document.get('filename', '')
                if document.get('hasProtocol') and re.fullmatch(r'[A-Za-z0-9_]+\.pdf', name):
                    url = f'https://cdn.clinicaltrials.gov/large-docs/{key[-2:]}/{key}/{name}'
                    protocol_args.append((url, f'registry/protocols/{key}-{name}', 'pdf'))
        results = list(pool.map(lambda item: fetch(*item), protocol_args))
    dump(ROOT / 'registry-protocol-source-manifest.json', entries + results)
    print(f'{sum(bool(item["file_path"]) for item in entries)} current registry records and '
          f'{sum(bool(item["file_path"]) for item in results)} protocol PDFs verified.')


def components(registry):
    eligibility = registry['eligibility_criteria'] or ''
    return {**{key: registry.get(key) for key in STRUCTURED if key != 'enrollment'},
            'enrollment': registry.get('planned_enrollment'),
            'criteria_count': listed_criteria(eligibility),
            'text_complexity': text_complexity(eligibility)['avg_sentence_words'] if eligibility else None}


def score(values):
    base = dict(values, criteria_count=None, text_complexity=None)
    four, six = calculate_pci_details(base), calculate_pci_details(values)
    normalized = {key: six['components'][part['label']] / part['weight'] for key, part in COMPONENTS.items()}
    return {**values, 'fixed_observed_points': six['score'], 'available_points': six['max_attainable_points'],
            'fixed_four': four['score'] if four['max_attainable_points'] == 65 else None,
            'four_category': four['category'] if four['max_attainable_points'] == 65 else None,
            'fixed_six': six['score'] if six['max_attainable_points'] == 100 else None,
            'six_category': six['category'] if six['max_attainable_points'] == 100 else None,
            **{f'normalized_{key}': value for key, value in normalized.items()}}


def choose_versions(rows, versions, field):
    chosen = {}
    for row in rows:
        boundary = date.fromisoformat(row[field]) if row[field] else None
        key = row['nct_id']
        available = [version for version in versions[key] if public_date(version) <= boundary] if boundary else []
        if available:
            chosen[key] = max(available, key=lambda version: (public_date(version), version['nct_version']))
    return chosen


def measure(frame, mode):
    target = frame.rating.map(ORDINAL).to_numpy()
    score_values = frame['fixed_' + mode].to_numpy()
    predicted = frame[mode + '_category'].map(PCI_CAT).to_numpy()
    if len(frame) < 4 or len(set(target)) < 2 or len(set(score_values)) < 2:
        return {'n': len(frame), 'ordinal_statistics': None}
    n = len(frame)
    actual = (spearmanr(score_values, target).statistic, kendalltau(score_values, target).statistic,
              cohen_kappa_score(target, predicted, labels=[0, 1, 2], weights='quadratic'),
              np.mean(target == predicted))
    if frame.nct_id.duplicated().any():
        raise ValueError('The comparison needs one row per independent trial ID.')
    rng = np.random.default_rng(531)
    intervals = []
    for index in rng.integers(n, size=(2000, n)):
        x, y, z = score_values[index], target[index], predicted[index]
        if len(set(y)) < 2 or len(set(x)) < 2:
            continue
        intervals.append((spearmanr(x, y).statistic, kendalltau(x, y).statistic,
                          cohen_kappa_score(y, z, labels=[0, 1, 2], weights='quadratic'), np.mean(y == z)))
    ci = np.quantile(np.asarray(intervals), [.025, .975], axis=0).T if intervals else np.full((4, 2), np.nan)
    keys = ('spearman_rho', 'kendall_tau_b', 'quadratic_weighted_kappa', 'exact_class_agreement')
    fields = STRUCTURED if mode == 'four' else SIX
    component_values = frame[['normalized_' + key for key in fields]].to_numpy()
    weights = np.array([COMPONENTS[key]['weight'] for key in fields])
    perturbations = {'equal_weights': np.ones(len(weights))}
    for index, field in enumerate(fields):
        for factor in (0.75, 1.25):
            variant = weights.astype(float)
            variant[index] *= factor
            perturbations[f'{field}_times_{factor}'] = variant
    target_rank = rankdata(target)
    sensitivity = {name: float(np.corrcoef(rankdata(component_values @ w), target_rank)[0, 1])
                   for name, w in perturbations.items()}
    return {'n': n, 'rating_counts': dict(Counter(frame.rating)), 'confusion_rows_3ctn_columns_pci': confusion_matrix(
                target, predicted, labels=[0, 1, 2]).tolist(),
            'ordinal_statistics': {key: {'estimate': float(value), 'bootstrap_95_ci': [float(v) for v in interval]}
                                   for key, value, interval in zip(keys, actual, ci, strict=True)},
            'weight_sensitivity_rho_without_fitting': sensitivity}


def evaluate():
    cohort = load_cohort()
    keys = set(cohort.nct_id)
    versions = defaultdict(list)
    docs = defaultdict(list)
    for version in archive_rows(ARCHIVE, 'core', (*BASELINE, *POSTING, 'org_study_id'), keys):
        if public_date(version) and not version['is_obsolete']:
            versions[version['nct_id']].append(version)
    for row in archive_rows(ARCHIVE, 'documents', ('has_protocol', 'filename', 'date', 'upload_date'), keys):
        if row['has_protocol'] and not row['is_obsolete']:
            docs[row['nct_id']].append(row)
    with (RESULTS / '3ctn-historical-records.jsonl').open('w', encoding='utf-8') as file:
        for row in chain.from_iterable(versions.values()):
            file.write(json.dumps(row, default=str, ensure_ascii=False) + '\n')
    dump(RESULTS / '3ctn-historical-protocol-inventory.json', {key: [
        {name: str(value) if isinstance(value, date) else value for name, value in document.items()}
        for document in documents] for key, documents in docs.items()})
    supplements = RAW / 'willigers/supplement.docx'
    if not supplements.exists():
        supplements = EVIDENCE / 'published-consensus-supplement.docx'
    scores = expert_scores(supplements)
    prior_audit = json.loads((WORKSPACE / 'Clinical_Research_Evidence/08_Extracted_Research_Data/expert-score-version-audit.json').read_text(encoding='utf-8'))
    pd.DataFrame([{'study': key, 'before_pct': pair[0], 'after_pct': pair[1], 'rated_protocol_version': None,
                   'alignment': 'unverified'} for key, pair in sorted(scores.items())]).to_csv(
                       RESULTS / 'willigers-public-consensus-local.csv', index=False)
    eligibility = cohort.rating.isin(ORDINAL) & ~cohort.repeated_rating_conflict & cohort.period_begin.ne('')
    # Do not use whole-study PCI as a substitute for a separately rated branch.
    eligibility &= cohort.substudy_marker.eq('') & ~cohort.sponsor_protocol_label.str.contains(r'\bsub[ -]?stud(?:y|ies)\b', case=False, regex=True)
    # Preserve ambiguities in the source inventory and exclude multi-label registry IDs from the scored analysis.
    eligibility &= ~cohort.nct_id.duplicated(keep=False)
    eligible = cohort[eligibility].to_dict('records')
    results = {'rated_rows_with_nct_and_distinct_label': len(cohort), 'eligible_for_trial_level_comparison': len(eligible),
               'public_archive_historical_versions': sum(map(len, versions.values())), 'trial_ids_with_archive_versions': len(versions),
               'cohort_ids_with_archived_public_protocol_metadata': len(docs),
               'exact_rated_version_matches': 0, 'scored_verified_cohort': 0, 'weights_fitted_to_3ctn': False,
               'willigers': {key: prior_audit[key] for key in ('expert_scored_studies', 'public_documents_downloaded',
                                                             'verified_exact_rated_versions')}, 'comparisons': {}}
    by_id = {row['nct_id']: row for row in eligible}
    combined = []
    for field in ('period_begin', 'period_end'):
        chosen = choose_versions(eligible, versions, field)
        rows = []
        for key, registry in archive_predictors(ARCHIVE, chosen, include_locations=False):
            row = by_id[key]
            version = chosen[key]
            rows.append({**row, 'registry_anchor': field, 'registry_version': version['nct_version'],
                         'registry_post_date': public_date(version).isoformat(),
                         'registry_sponsor_protocol_id': version['org_study_id'],
                         'alignment': 'study_level_unverified_rated_revision', **score(components(registry))})
        combined.extend(rows)
        frame = pd.DataFrame(rows)
        results['comparisons'][field] = {'historical_n': len(frame)}
        for mode in ('four', 'six'):
            complete = frame.dropna(subset=['fixed_' + mode])
            results['comparisons'][field][mode] = measure(complete, mode)
    frame = pd.DataFrame(combined)
    frame.to_csv(RESULTS / '3ctn-pci-unverified-version.csv', index=False)
    frame.iloc[:0].to_csv(RESULTS / '3ctn-pci-verified-version.csv', index=False)
    dump(RESULTS / '3ctn-pci-results.json', results)
    print(json.dumps(results, indent=2, ensure_ascii=False))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage', choices=('extract', 'retrieve', 'evaluate'))
    {'extract': extract, 'retrieve': current_registry, 'evaluate': evaluate}[parser.parse_args().stage]()
