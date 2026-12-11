"""Test PCI weights across public registry versions with independent published comparison labels."""

import argparse
from collections import defaultdict, Counter
from datetime import date, timedelta
from pathlib import Path
import json
import re
import sys

import numpy as np
import pandas as pd
from scipy.stats import kendalltau, rankdata
from sklearn.metrics import cohen_kappa_score

from public_evidence_risk import ROOT, PROJECT, PRIOR, fingerprint

sys.path.insert(0, str(PROJECT / 'scripts'))
sys.path.insert(0, str(PROJECT))
from archive_review import archive_rows, POSTING, public_date
from backend.app.services.pci_service import PCI_SPEC, calculate_pci_details
from published_pci_review import listed_criteria
from src.clinical_trial_intelligence.nlp.text_features import text_complexity


ARCHIVE = ROOT / 'V5.3.1_Review_Evidence/archive'
RATINGS = PRIOR / '3ctn-ratings-cohort.csv'
WILLIGERS = PRIOR / 'willigers-public-consensus-local.csv'
AUDIT = PRIOR / 'protocol-revision-audit.csv'
DATE_SPLIT = date(2024, 1, 1)
PARTS = {part['key']: part for part in PCI_SPEC['components']}
KEYS = list(PARTS)
FIXED = np.array([part['weight'] for part in PARTS.values()], dtype=float)
ORDINAL = {'Low': 0, 'Standard': 1, 'High': 2}
TABLES = {'number_of_arms': 'arm_groups', 'primary_outcomes': 'primary_outcomes',
          'secondary_outcomes': 'secondary_outcomes'}
WEIGHTS = {
    'fixed': FIXED,
    'equal': np.repeat(100/6, 6),
    # Give eligibility, outcome burden, arms and enrollment the same total weight.
    'equal_design_domains': np.array([
        25 if key in ('number_of_arms', 'enrollment') else 12.5 for key in KEYS
    ]),
}
for component in KEYS:
    for factor in (.75, 1.25):
        candidate = FIXED.copy()
        candidate[KEYS.index(component)] *= factor
        WEIGHTS[f'{component}_x{factor}'] = 100 * candidate / candidate.sum()


def rated_cohorts():
    cohort = pd.read_csv(RATINGS, keep_default_na=False)
    usable = cohort.rating.isin(ORDINAL) & ~cohort.repeated_rating_conflict
    usable &= cohort.period_begin.ne('') & cohort.period_end.ne('') & cohort.substudy_marker.eq('')
    usable &= ~cohort.sponsor_protocol_label.str.contains(r'\bsub[ -]?stud(?:y|ies)\b', case=False, regex=True)
    usable &= ~cohort.nct_id.duplicated(keep=False)
    ctn = cohort[usable].copy()
    ctn['period_begin'] = ctn.period_begin.map(date.fromisoformat)
    ctn['period_end'] = ctn.period_end.map(date.fromisoformat)
    ctn['partition'] = np.select([ctn.period_end.lt(DATE_SPLIT), ctn.period_begin.ge(DATE_SPLIT)],
                                 ['development', 'heldout'], default='crosses_split')
    ctn['ordinal'] = ctn.rating.map(ORDINAL)
    willigers = pd.read_csv(WILLIGERS)
    linked = willigers[willigers.study.str.fullmatch(r'NCT\d{8}')].rename(columns={'study': 'nct_id'})
    return cohort, ctn, willigers, linked


def anchors(ctn, willigers):
    ids = set(ctn.nct_id) | set(willigers.nct_id)
    versions = defaultdict(list)
    for row in archive_rows(ARCHIVE, 'core', (*POSTING, 'org_study_id', 'eligibility_criteria',
                                              'enrollment_count', 'enrollment_type'), ids):
        posted = public_date(row)
        if posted and not row['is_obsolete']:
            versions[row['nct_id']].append({**row, 'post_date': posted})
    included, anchor_rows = {}, []
    for row in ctn.to_dict('records'):
        key, start, end = row['nct_id'], row['period_begin'], row['period_end']
        records = sorted(versions[key], key=lambda r: (r['post_date'], r['nct_version']))
        for name, boundary in [('prior_year', start - timedelta(days=365)), ('report_start', start), ('report_end', end)]:
            options = [r for r in records if r['post_date'] <= boundary]
            if options:
                chosen = options[-1]
                anchor_rows.append({**row, 'comparison': '3ctn', 'anchor': name,
                                    'nct_version': chosen['nct_version']})
                included[key, chosen['nct_version']] = chosen
        for candidate in records:
            if start - timedelta(days=365) <= candidate['post_date'] <= end:
                included[key, candidate['nct_version']] = candidate

    for row in willigers.to_dict('records'):
        key = row['nct_id']
        # The last archived publication-era snapshot is a sensitivity anchor. It
        # does not imply that the panel rated that document.
        records = sorted((r for r in versions[key] if r['post_date'] < date(2025, 8, 29)),
                         key=lambda r: (r['post_date'], r['nct_version']))
        if not records:
            continue
        for name, chosen in [('first_public', records[0]), ('last_before_publication', records[-1])]:
            anchor_rows.append({**row, 'comparison': 'willigers', 'anchor': name,
                                'nct_version': chosen['nct_version'], 'partition': 'external'})
        for candidate in records:
            included[key, candidate['nct_version']] = candidate
    return included, pd.DataFrame(anchor_rows)


def version_components(included):
    ids = {key for key, _ in included}
    counters = {}
    for feature, table in TABLES.items():
        counters[feature] = Counter(
            token for row in archive_rows(ARCHIVE, table, (), ids)
            if not row['is_obsolete'] and (token := (row['nct_id'], row['nct_version'])) in included)
    output = []
    for (key, number), row in sorted(included.items()):
        text = row['eligibility_criteria'] or ''
        values = {feature: counter.get((key, number)) for feature, counter in counters.items()}
        values.update(enrollment=row['enrollment_count'] if row['enrollment_type'] == 'ESTIMATED' else None,
                      criteria_count=listed_criteria(text),
                      text_complexity=text_complexity(text)['avg_sentence_words'] if text else None)
        report = calculate_pci_details(values)
        normalized = {f'normalized_{name}': report['components'][p['label']] / p['weight']
                      for name, p in PARTS.items()}
        output.append({'nct_id': key, 'nct_version': number, 'post_date': row['post_date'].isoformat(),
                       'sponsor_protocol_id': row['org_study_id'],
                       'source_url': f'https://clinicaltrials.gov/study/{key}?tab=history',
                       **values, **normalized, 'available_points': report['max_attainable_points'],
                       'fixed': report['score'] if report['max_attainable_points'] == 100 else None})
    return pd.DataFrame(output)


def spearman(x, y):
    rx, ry = rankdata(x), rankdata(y)
    rx -= rx.mean()
    ry -= ry.mean()
    denominator = np.linalg.norm(rx) * np.linalg.norm(ry)
    return float(rx @ ry / denominator) if denominator else np.nan


def safe(value):
    return float(value) if np.isfinite(value) else None


def category(x):
    rounded = np.floor(x * 100 + .5000000001) / 100
    return np.where(rounded < 40, 0, np.where(rounded <= 70, 1, 2))


def metrics(x, y, baseline, ordinal, draws):
    def ranked(samples):
        ranks = rankdata(samples, axis=1)
        return ranks - ranks.mean(axis=1, keepdims=True)

    ry = ranked(y[draws])
    def bootstrap_spearman(values):
        rx = ranked(values[draws])
        scale = np.linalg.norm(rx, axis=1) * np.linalg.norm(ry, axis=1)
        return np.divide((rx * ry).sum(axis=1), scale, out=np.full(len(draws), np.nan), where=scale > 0)

    r = bootstrap_spearman(x)
    pair = np.column_stack([r, r - bootstrap_spearman(baseline)])
    intervals = []
    for column in pair.T:
        finite = column[np.isfinite(column)]
        intervals.append(np.quantile(finite, [.025, .975]).tolist() if len(finite) else [None, None])
    result = {'spearman': safe(spearman(x, y)), 'spearman_ci95': intervals[0],
              'delta_spearman_vs_fixed': safe(spearman(x, y) - spearman(baseline, y)),
              'delta_spearman_vs_fixed_ci95': intervals[1],
              'kendall_tau_b': safe(kendalltau(x, y).statistic)}
    if ordinal:
        predicted = category(x)
        kappa = cohen_kappa_score(y, predicted, labels=[0, 1, 2], weights='quadratic')
        target, result_class = y[draws], predicted[draws]
        observed = np.mean((target - result_class) ** 2, axis=1)
        expected = (np.mean(target**2, axis=1) + np.mean(result_class**2, axis=1)
                    - 2 * np.mean(target, axis=1) * np.mean(result_class, axis=1))
        valid = expected > 0
        boot = 1 - observed[valid] / expected[valid]
        result.update(weighted_kappa=safe(kappa),
                      weighted_kappa_ci95=np.quantile(boot, [.025, .975]).tolist() if len(boot) else [None, None],
                      class_agreement=float(np.mean(predicted == y)))
    return result


def compare(group, label, choice, ordinal):
    frame = group.dropna(subset=['fixed']).copy()
    if frame.nct_id.duplicated().any():
        raise ValueError('One record per trial is required for each anchor comparison.')
    matrices = frame[['normalized_' + key for key in KEYS]].to_numpy(float)
    y = frame[label].to_numpy(float)
    if len(frame) < 4 or len(set(y)) < 2:
        return {'n_complete_six': len(frame), 'comparisons': {}}
    fixed = frame.fixed.to_numpy(float)
    draws = np.random.default_rng(198).integers(len(frame), size=(1200, len(frame)))
    variants = {name: matrices @ weight for name, weight in WEIGHTS.items()}
    variants['fixed'] = fixed
    return {'n_available': len(group), 'n_complete_six': len(frame),
            'comparisons': {name: metrics(variants[name], y, fixed, ordinal, draws)
                            for name in dict.fromkeys(['fixed', 'equal', 'equal_design_domains', choice])},
            'weight_sensitivity_point_estimates': {name: safe(spearman(v, y)) for name, v in variants.items()}}


def evaluate(out):
    out.mkdir(parents=True, exist_ok=True)
    cohort, ctn, all_willigers, willigers = rated_cohorts()
    included, anchor_index = anchors(ctn, willigers)
    vectors = version_components(included)
    rows = anchor_index.merge(vectors, on=['nct_id', 'nct_version'], validate='many_to_one')
    complete = rows[rows.comparison.eq('3ctn') & rows.anchor.eq('report_start')
                    & rows.partition.eq('development') & rows.fixed.notna()]
    if complete.empty:
        raise ValueError('No complete development cases.')
    dev_x = complete[['normalized_' + key for key in KEYS]].to_numpy(float)
    dev_y = complete.ordinal.to_numpy(float)
    development_scores = {name: safe(spearman(complete.fixed if name == 'fixed' else dev_x @ w, dev_y))
                          for name, w in WEIGHTS.items()}
    selected = max((key for key in development_scores if development_scores[key] is not None),
                   key=development_scores.get)
    plan = {'method': 'Choose one specified weight vector using only pre-2024 3CTN reports at the period start.',
            'complete_development_n': len(complete), 'holdout_start': DATE_SPLIT.isoformat(),
            'weights': {name: dict(zip(KEYS, vector.tolist(), strict=True)) for name, vector in WEIGHTS.items()},
            'chosen': selected, 'development_rho': development_scores,
            'archive_revision': json.loads((ARCHIVE / 'acquisition.json').read_text())['revision'],
            'use_of_labels': '3CTN rows were available to earlier study-level analyses. The date holdout was held back for this weight choice only. Willigers is separate and exploratory.'}
    plan_path = out / 'pci-public-weight-lock.json'
    plan_path.write_text(json.dumps(plan, indent=2, allow_nan=False), encoding='utf-8')
    results = []
    for (comparison, anchor, partition), group in rows.groupby(['comparison', 'anchor', 'partition']):
        ordinal = comparison == '3ctn'
        labels = ['ordinal'] if ordinal else ['before_pct', 'after_pct']
        for label in labels:
            results.append({'comparison': comparison, 'anchor': anchor, 'partition': partition, 'label': label,
                            **compare(group, label, selected, ordinal)})

    paired_rows = []
    for (comparison, first, last) in [('3ctn', 'report_start', 'report_end'),
                                      ('willigers', 'first_public', 'last_before_publication')]:
        subset = rows[rows.comparison.eq(comparison)].dropna(subset=['fixed'])
        left = subset[subset.anchor.eq(first)].set_index('nct_id')
        right = subset[subset.anchor.eq(last)].set_index('nct_id').reindex(left.index).dropna(subset=['fixed'])
        left = left.loc[right.index]
        for key in right.index:
            paired_rows.append({'comparison': comparison, 'nct_id': key, 'from_anchor': first, 'to_anchor': last,
                                'partition': left.at[key, 'partition'], 'from_version': int(left.at[key, 'nct_version']),
                                'to_version': int(right.at[key, 'nct_version']), 'from_pci': left.at[key, 'fixed'],
                                'to_pci': right.at[key, 'fixed'], 'exact_rated_version': False})
    pairs = pd.DataFrame(paired_rows)
    pairs['absolute_change'] = (pairs.to_pci - pairs.from_pci).abs()
    pairs['category_change'] = category(pairs.from_pci.to_numpy()) != category(pairs.to_pci.to_numpy())
    robustness = {}
    for source, group in pairs.groupby('comparison'):
        different = group.from_version.ne(group.to_version)
        changed = group[different]
        robustness[source] = {'paired_complete_n': len(group), 'changed_version_n': int(different.sum()),
                              'category_changes': int(group.category_change.sum()),
                              'median_abs_points_changed_version': safe(changed.absolute_change.median()),
                              'max_abs_points': float(group.absolute_change.max()),
                              'rank_stability_same_trial': safe(spearman(group.from_pci, group.to_pci))}
    ranges = []
    by_trial = {key: group.dropna(subset=['fixed']) for key, group in vectors.groupby('nct_id')}
    for row in ctn.to_dict('records'):
        key = row['nct_id']
        if key not in by_trial:
            continue
        start = (row['period_begin'] - timedelta(days=365)).isoformat()
        end = row['period_end'].isoformat()
        frame = by_trial[key]
        values = frame.loc[frame.post_date.between(start, end), 'fixed'].to_numpy()
        if len(values) >= 2:
            ranges.append({'nct_id': key, 'first_possible_date': start, 'last_possible_date': end,
                           'complete_versions': len(values), 'minimum_pci': min(values), 'maximum_pci': max(values),
                           'crossed_pci_category': len(set(category(values))) > 1})
    range_frame = pd.DataFrame(ranges)
    robustness['3ctn_candidate_window'] = {'n': len(range_frame),
                                          'category_changes': int(range_frame.crossed_pci_category.sum())}
    audit = pd.read_csv(AUDIT, keep_default_na=False)
    exact = audit.exact_rated_revision_verified.astype(str).str.lower().eq('true')
    report = {'independent_label_records': {'3ctn': len(cohort), '3ctn_trial_level_eligible': len(ctn),
                                           'willigers': len(all_willigers), 'willigers_nct_linked': len(willigers)},
              'source_hashes': {path.name: fingerprint(path) for path in (RATINGS, WILLIGERS, AUDIT)},
              'version_components_n': len(vectors), 'audited_protocol_pdfs': len(audit),
              'verified_exact_rated_revisions': int(exact.sum()), 'selected_weights_digest': fingerprint(plan_path),
              'robustness': robustness, 'comparisons': results}
    vectors['alignment'] = 'registry_history_candidate_unverified_rated_revision'
    rows['alignment'] = 'registry_history_candidate_unverified_rated_revision'
    vectors.to_csv(out / 'pci-registry-version-components.csv', index=False)
    rows.to_csv(out / 'pci-study-level-anchors.csv', index=False)
    rows.iloc[:0].to_csv(out / 'pci-verified-rated-version-matches.csv', index=False)
    pairs.to_csv(out / 'pci-paired-version-robustness.csv', index=False)
    range_frame.to_csv(out / 'pci-3ctn-version-ranges.csv', index=False)
    (out / 'pci-public-results.json').write_text(json.dumps(report, indent=2, allow_nan=False), encoding='utf-8')
    pd.json_normalize(results, sep='_').to_csv(out / 'pci-public-comparisons.csv', index=False)
    print(f'Compared {len(vectors)} public versions and {len(audit)} protocol PDF linkage rows.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    evaluate(parser.parse_args().output)
