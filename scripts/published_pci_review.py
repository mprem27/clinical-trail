"""Compare CTI scores with independently published expert consensus assessments."""

import argparse
from collections import Counter
import json
from pathlib import Path
import re
import warnings
from xml.etree import ElementTree
from zipfile import ZipFile

import numpy as np
from scipy.stats import ConstantInputWarning, spearmanr

from archive_review import archive_predictors, archive_rows, BASELINE, POSTING, public_date
from reviewer_evidence import fingerprint
from validation_v531 import RELEASED_DURATION, write_new


DOI = '10.1186/s12874-025-02652-9'
SUPPLEMENT = 'https://doi.org/10.1186/s12874-025-02652-9'
WORD_NS = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
HEADER = re.compile(r'^\s*(?:[#*]+\s*)?(?:key\s+)?(inclusion|exclusion)\s+criteria\s*:?[\s*]*$', re.I)
ITEM = re.compile(r'^([ \t]*)(?:[-*+]|\(?\d+[.)])\s+\S')


def expert_scores(path):
    with ZipFile(path) as document:
        root = ElementTree.fromstring(document.read('word/document.xml'))
    for table in root.iter(WORD_NS + 'tbl'):
        rows = [
            [' '.join(text.text or '' for text in cell.iter(WORD_NS + 't')).strip()
             for cell in row.findall(WORD_NS + 'tc')]
            for row in table.findall(WORD_NS + 'tr')
        ]
        if rows and rows[0][:4] == ['Study', 'Domain', 'Pre-PCT', 'Post-PCT']:
            scores = {}
            label = ''
            for item in rows[1:]:
                if item[0]:
                    label = item[0]
                if item[1] == 'Total':
                    nct = re.search(r'\bNCT\d{8}\b', label)
                    key = nct.group(0) if nct else {'Nimbus': 'NCT01704495'}.get(label, label)
                    scores[key] = [float(item[2]), float(item[3])]
            if len(scores) != 16 or any(not 0 <= value <= 5 for pair in scores.values() for value in pair):
                raise ValueError('Published assessment table differs from the expected 16-study supplement.')
            return scores
    raise ValueError('The published consensus table is absent from the supplied supplement.')


def listed_criteria(text):
    """Count explicit top-level list entries only when both headings are available."""
    blocks = {}
    active = None
    for line in (text or '').splitlines():
        heading = HEADER.fullmatch(line)
        if heading:
            active = heading.group(1).lower()
            if active in blocks:
                return None
            blocks[active] = []
            continue
        match = ITEM.match(line)
        if active and match:
            blocks[active].append(len(match.group(1).expandtabs(4)))
    if set(blocks) != {'inclusion', 'exclusion'} or not all(blocks.values()):
        return None
    return sum(positions.count(min(positions)) for positions in blocks.values())


def normalized_comparison(rows, score_name, reference_index):
    observed = [(row[score_name], row['expert'][reference_index]) for row in rows if row.get(score_name) is not None]
    if len(observed) < 4:
        return {'n': len(observed), 'spearman_rho': None, 'bootstrap_95_ci': None}
    array = np.asarray(observed, dtype=float)
    with warnings.catch_warnings():
        warnings.simplefilter('ignore', ConstantInputWarning)
        result = spearmanr(array[:, 0], array[:, 1]).statistic
        rng = np.random.default_rng(42)
        draws = []
        for indexes in rng.integers(len(array), size=(1500, len(array))):
            draw = array[indexes]
            sample = spearmanr(draw[:, 0], draw[:, 1]).statistic
            if np.isfinite(sample):
                draws.append(sample)
    return {'n': len(observed), 'spearman_rho': float(result) if np.isfinite(result) else None,
            'bootstrap_95_ci': np.quantile(draws, [.025, .975]).tolist() if draws else None}


def compare(archive, supplement):
    import joblib
    import pandas as pd
    from backend.app.services.pci_service import PCI_SPEC, calculate_pci_details
    from src.clinical_trial_intelligence.nlp.text_features import text_complexity
    from src.clinical_trial_intelligence.research import _features, _pci_values

    reference = expert_scores(supplement)
    ids = {key for key in reference if re.fullmatch(r'NCT\d{8}', key)}
    earliest = {}
    for row in archive_rows(archive, 'core', (*POSTING, *BASELINE), ids):
        key, posted = row['nct_id'], public_date(row)
        if not posted or row['is_obsolete']:
            continue
        old = earliest.get(key)
        if old is None or (posted, row['nct_version']) < (public_date(old), old['nct_version']):
            earliest[key] = row
    predictors = dict(archive_predictors(archive, earliest, include_locations=False))
    inputs = [{**row, 'enrollment': row['planned_enrollment']} for row in predictors.values()]
    relative_model = joblib.load(RELEASED_DURATION / 'models.joblib')['pci']
    relative = _pci_values(_features(pd.DataFrame(inputs)), relative_model)
    components = PCI_SPEC['components']
    rows = []
    coverage = Counter()
    for (key, registry), index in zip(predictors.items(), relative, strict=True):
        registry = {**registry, 'enrollment': registry['planned_enrollment']}
        text = registry['eligibility_criteria'] or ''
        fixed = calculate_pci_details(registry)
        full_input = dict(registry, criteria_count=listed_criteria(text),
                          text_complexity=text_complexity(text)['avg_sentence_words'] if text else None)
        full = calculate_pci_details(full_input)
        coverage[str(fixed['max_attainable_points'])] += 1
        mean_structured = np.mean([fixed['components'][part['label']] / part['weight']
                                   for part in components if part['key'] not in {'criteria_count', 'text_complexity'}])
        mean_full = np.mean([full['components'][part['label']] / part['weight'] for part in components])
        rows.append({'expert': reference[key], 'fixed_structured': fixed['score'] if fixed['max_attainable_points'] == 65 else None,
                     'equal_structured': float(mean_structured) if fixed['max_attainable_points'] == 65 else None,
                     'training_relative': index['score'],
                     'fixed_six': full['score'] if full['max_attainable_points'] == 100 else None,
                     'equal_six': float(mean_full) if full['max_attainable_points'] == 100 else None})
    metrics = {stage: {name: normalized_comparison(rows, name, side)
                       for name in ('fixed_structured', 'equal_structured', 'training_relative', 'fixed_six', 'equal_six')}
               for side, stage in enumerate(('before_pct', 'after_pct'))}
    acquisition = json.loads((archive / 'acquisition.json').read_text(encoding='utf-8'))
    return {'kind': 'published_independent_expert_consensus_comparison', 'publication_doi': DOI,
            'publication_source': SUPPLEMENT,
            'supplement_sha256': fingerprint(supplement), 'archive_revision': acquisition['revision'],
            'expert_rated_protocols': len(reference), 'registry_id_linked': len(ids), 'archive_linked_n': len(rows),
            'structured_coverage_counts': dict(coverage), 'results': metrics,
            'reference': 'Published expert consensus on selected difficult protocols, before and after the protocol complexity tool.',
            'alignment': 'Matched by published registry ID. The comparison uses the first verified public registry version. Exact correspondence to each rated protocol revision is unconfirmed.',
            'full_score_sensitivity': 'Eligibility count is the number of explicit top-level list items under both headings; text complexity is mean words per sentence of archived eligibility text. Neither value is a source-supplied numeric field.',
            'interpretation': 'Trial-level convergent agreement and unweighted sensitivity comparison. The weights were never fitted to the published ratings.'}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', type=Path, required=True)
    parser.add_argument('--supplement', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    arguments = parser.parse_args()
    results = compare(arguments.archive, arguments.supplement)
    write_new(arguments.output, results)
    print(json.dumps(results, indent=2))
