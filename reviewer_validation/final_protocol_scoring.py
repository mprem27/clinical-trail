"""Score page-checked protocol abstractions and keep exploratory comparisons version-aware."""

import argparse
import csv
from collections import Counter
from pathlib import Path
import json
import re
import sys

import joblib
import numpy as np
import pandas as pd
import pymupdf
from scipy.stats import rankdata

from final_protocol_audit import ROOT, PROJECT, checksum, primary_text, ITEM, text_complexity, write_csv

sys.path.insert(0, str(PROJECT / 'scripts'))
from backend.app.services.pci_service import PCI_SPEC, calculate_pci_details
from src.clinical_trial_intelligence import research
from validation_v531 import RELEASED_DURATION

LOCK = ROOT / 'outputs/cti-public-evidence/pci/pci-public-weight-lock.json'
PRIOR_PCI = ROOT / 'outputs/cti-public-evidence/pci'
PARTS = {field['key']: field for field in PCI_SPEC['components']}

# Source pages are PDF page numbers (one-based). Counts are for the main
# trial. A composite measure counts once, and repeated time points or analysis
# populations do not add a separate family. Exploratory outcomes are separate.
# The reference counts below were checked against each dated source.
REFERENCES = {
    'NCT03619213': (31, 33, 6, 21, 1, 4, 2, 6100, '16, 18, 24–25',
                    'Single primary composite. Four explicitly marked secondary endpoints.'),
    'NCT05573464': (31, 35, 13, 28, 5, 0, 2, 542, '12–14, 26–27',
                    'Five primary safety outcome families. The full table jumps from Primary to Exploratory.'),
    'NCT05692180': (52, 57, 14, 26, 1, 10, 2, 200, '43–45',
                    'Distinct secondary measures counted once. FEV1 pre/post variants grouped. Enrollment is a stated minimum.'),
    'NCT05624450': (40, 42, 6, 22, 1, 21, 2, 2870, '20, 33–35',
                    'Regional version. Three key and eighteen other secondary endpoint entries. HRU and safety categories excluded.'),
}
ELIGIBILITY = [('inclusion', '5.1'), ('exclusion', '5.2')]


def visible_text(page):
    """Decode a shifted subset-font mapping only when a known header verifies it."""
    raw = page.get_text()
    if '&OLQLFDO' in raw and '6WXG' in raw:
        decoded = ''.join(chr(ord(c) + 29) if 0 <= ord(c) < 127 and c not in '\n\r' else c for c in raw)
        if 'Clinical Study Protocol' not in decoded:
            raise ValueError('The shifted PDF glyph mapping did not verify.')
        return decoded
    return raw


def criteria_text(document, first, last, expected_inc, expected_exc):
    clean = []
    for i in range(first-1, last):
        page = document[i]
        source = visible_text(page)
        # The abstraction is tied to specific PDF pages. Only numbered content
        # inside the reviewer-verified eligibility sections is considered.
        clean.append(primary_text(page) if source == page.get_text() else source)
    text = '\n'.join(clean)
    boundary = re.compile(r'(?im)^[ \t]*5\.(1|2)\.?[ \t]*(?:\n[ \t]*)?(?:Inclusion|Exclusion)\s+Criteria[ \t]*$')
    headings = list(boundary.finditer(text))
    if [h.group(1) for h in headings][:2] != ['1', '2']:
        raise ValueError('Manual eligibility page references did not yield both section headings.')
    sections = [text[headings[0].end():headings[1].start()], text[headings[1].end():]]
    cleaned = []
    for (which, label), segment, expected in zip(ELIGIBILITY, sections, (expected_inc, expected_exc), strict=True):
        segment = re.split(r'(?im)^[ \t]*5\.[3-9](?:\.\d+)?[ \t]*(?:\n[ \t]*)?[A-Z]', segment, maxsplit=1)[0]
        punctuation = re.compile(r'(?m)^[ \t]*(\d{1,2})[ \t]*[.)]\s*(?=[^\d\s])')
        tokens = [int(m.group(1)) for m in punctuation.finditer(segment)]
        # In the TILIA PDF some top-level labels share a line without a dot.
        bare = re.compile(r'(?m)^[ \t]*(\d{1,2})[ \t]+(?=[A-Z])')
        markers = sorted([(m.start(), int(m.group(2))) for m in ITEM.finditer(segment)]
                         + [(m.start(), int(m.group(1))) for m in punctuation.finditer(segment)]
                         + [(m.start(), int(m.group(1))) for m in bare.finditer(segment)])
        expected_sequence = list(range(1, expected + 1))
        if tokens != expected_sequence:
            found = []
            for pos, number in markers:
                if number == len(found) + 1:
                    found.append(number)
                if found == expected_sequence:
                    break
            if found != expected_sequence:
                raise ValueError(f'Eligibility labels do not support the reference count for {which} section {label}.')
        cleaned.append(' '.join(bare.sub('', ITEM.sub('', punctuation.sub('', segment))).split()))
    return text_complexity(' '.join(cleaned))['avg_sentence_words']


def association(x, y, draws=3000):
    def rho(a, b):
        a, b = rankdata(a), rankdata(b)
        a -= a.mean()
        b -= b.mean()
        length = np.linalg.norm(a)*np.linalg.norm(b)
        return float(np.clip(a @ b / length, -1, 1)) if length > 0 else None

    n = len(x)
    if n < 4:
        return n, None, []
    rng = np.random.default_rng(198)
    samples = [value for i in rng.integers(n, size=(draws, n)) if (value := rho(x[i], y[i])) is not None]
    estimate = rho(x, y)
    return n, estimate, np.quantile(samples, [.025, .975]).tolist() if samples else []


def run(out):
    locked = json.loads(LOCK.read_text(encoding='utf-8'))
    chosen = locked['chosen']
    weights = locked['weights'][chosen]
    with (out / 'Protocol_Document_Manifest.csv').open(encoding='utf-8', newline='') as f:
        manifest = [row for row in csv.DictReader(f) if not row['duplicate_of']]
    with (out / 'Independent_Expert_Ratings.csv').open(encoding='utf-8', newline='') as f:
        ratings = [row for row in csv.DictReader(f) if row['domain'] == 'total']
    references = {r['nct_id']: r for r in ratings if r['nct_id']}
    profile, observations = [], []
    complete = []
    for item in manifest:
        key = item['nct_id']
        inputs = dict.fromkeys(PARTS)
        pdf = out / 'private_inputs' / item['filename']
        if checksum(pdf) != item['sha256']:
            raise ValueError('The staged protocol checksum changed.')
        pages, note = '', 'No complete page-checked extraction approved for this revision.'
        if key in REFERENCES:
            first, last, n_inc, n_exc, pri, sec, arms, n, pages, note = REFERENCES[key]
            with pymupdf.open(pdf) as document:
                readability = criteria_text(document, first, last, n_inc, n_exc)
            inputs.update(criteria_count=n_inc+n_exc, primary_outcomes=pri, secondary_outcomes=sec,
                          number_of_arms=arms, enrollment=n, text_complexity=readability)
            for field, value in inputs.items():
                observations.append({'nct_id': key, 'sha256': item['sha256'], 'input_name': field,
                                     'value': value, 'pdf_pages': f'{first}–{last}' if field in (
                                         'criteria_count', 'text_complexity') else pages,
                                     'inclusion_count': n_inc if field == 'criteria_count' else '',
                                     'exclusion_count': n_exc if field == 'criteria_count' else '',
                                     'scope': note})
        fixed = calculate_pci_details(inputs)
        missing = fixed['missing_fields']
        good = not missing
        normalized = {k: fixed['components'][p['label']] / p['weight'] for k, p in PARTS.items()}
        partial = calculate_pci_details({**inputs, 'criteria_count': None, 'text_complexity': None})
        row = {'nct_id': key, 'study': item['study'].split(' D')[0], 'protocol_version': item['protocol_version'],
               'protocol_version_scope': item['version_scope'], 'protocol_date': item['protocol_date'],
               'protocol_version_match_status': 'study_level_only',
               'protocol_sha256': item['sha256'], 'candidate_source_url': item['candidate_source_url'],
               **inputs, 'fixed_reference_pci': fixed['score'] if good else None,
               'training_relative_pci': None, 'observed_fixed_points': fixed['score'] if any(v is not None for v in inputs.values()) else None,
               'available_points': fixed['max_attainable_points'],
               'pci_component_coverage': f'{len(PARTS) - len(missing)}/{len(PARTS)}',
               'category': fixed['category'] if good else 'Incomplete',
               'missing_components': '|'.join(missing), 'equal_weight_pci': 100 * np.mean(list(normalized.values())) if good else None,
               'development_selected_pci': sum(normalized[k]*weights[k] for k in PARTS) if good else None,
               'four_input_points': partial['score'] if good else None, 'scope': note}
        profile.append(row)
        if good:
            complete.append(row)
    # Reuse the archived training-relative formula and its training-fitted scaler.
    if complete:
        relative = joblib.load(RELEASED_DURATION / 'models.joblib')['pci']
        features = research._features(pd.DataFrame(complete))
        for item, score in zip(complete, research._pci_values(features, relative), strict=True):
            item['training_relative_pci'] = score['score']
    write_csv(out / 'Protocol_PCI_Profiles.csv', profile)
    write_csv(out / 'Protocol_Abstraction_Observations.csv', observations)

    results = []
    mapped = [r for r in complete if r['nct_id'] in references]
    for stage in ('pre_pct', 'post_pct'):
        y = np.array([float(references[row['nct_id']][stage]) for row in mapped])
        for field in ('fixed_reference_pci', 'equal_weight_pci', 'development_selected_pci',
                      'four_input_points', 'training_relative_pci'):
            x = np.array([r[field] for r in mapped], dtype=float)
            n, rho, ci = association(x, y)
            results.append({'cohort': 'Willigers uploaded dated candidate PDFs', 'assessment': stage, 'weight_scheme': field,
                            'n': n, 'spearman': rho, 'ci95_lower': ci[0] if ci else None,
                            'ci95_upper': ci[1] if ci else None, 'version_alignment': 'study_level_only'})
        results.append({'cohort': 'Willigers exact rated protocol PDFs', 'assessment': stage, 'weight_scheme': 'fixed_reference_pci',
                        'n': 0, 'spearman': None, 'ci95_lower': None, 'ci95_upper': None, 'version_alignment': 'no verified matches'})
    prior = json.loads((PRIOR_PCI / 'pci-public-results.json').read_text(encoding='utf-8'))
    for row in prior['comparisons']:
        if row['comparison'] != '3ctn' or row['partition'] != 'heldout' or row['anchor'] != 'report_start':
            continue
        for name, stat in row['comparisons'].items():
            results.append({'cohort': '3CTN later report-start heldout records', 'assessment': row['label'],
                            'weight_scheme': name, 'n': row['n_complete_six'], 'spearman': stat['spearman'],
                            'ci95_lower': stat['spearman_ci95'][0], 'ci95_upper': stat['spearman_ci95'][1],
                            'version_alignment': 'study_level_only'})
    write_csv(out / 'PCI_Weight_Validation_Results.csv', results)
    info = {'profiles': len(profile), 'complete_same_pdf_profiles': len(complete),
            'verified_exact_version_correlations': 0, 'weights_selected_only_on_prior_3ctn_development': chosen,
            'locked_weights_sha256': checksum(LOCK), 'incomplete_data_policy': 'no display category for incomplete profiles',
            'criteria_reference_check': 'explicit sequential labels checked within the PDF page ranges',
            'completeness': dict(Counter(r['pci_component_coverage'] for r in profile)), 'assessment_results': results}
    (out / 'protocol-scoring.json').write_text(json.dumps(info, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    ui_fields = ('nct_id', 'study', 'protocol_version', 'protocol_version_scope', 'protocol_date',
                 'protocol_version_match_status', 'protocol_sha256', 'candidate_source_url',
                 'fixed_reference_pci', 'training_relative_pci', 'pci_component_coverage', 'missing_components')
    audit = json.loads((out / 'protocol-audit.json').read_text(encoding='utf-8'))
    evidence = {
        'sourceDocuments': audit['protocol_pdfs'], 'uniqueProtocols': audit['unique_protocols'],
        'ratedStudies': audit['scored_studies'], 'completeInputs': len(complete),
        'verifiedExactMatches': audit['verified_rated_revision_matches'],
        'protocols': [{k: r[k] for k in ui_fields} for r in profile],
    }
    (out / 'Protocol_Workbench_Evidence.json').write_text(json.dumps(evidence, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    print(info)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    run(parser.parse_args().output)
