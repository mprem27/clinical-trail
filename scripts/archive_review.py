"""Build and evaluate a locked reviewer cohort from certified registry versions."""

import argparse
import csv
from collections import Counter, defaultdict
from datetime import date
import json
from pathlib import Path
import re
from types import SimpleNamespace

import pyarrow.dataset as arrow

from reviewer_evidence import fingerprint, operating_point, read_csv, score_rows
from validation_v531 import (
    RELEASED_DURATION, RELEASED_PHASE, ROOT, cutoff_for, freeze_release, known_outcome, load_baseline,
    packaged_exposure, packaged_registry, reconstruct, write_new,
)


BOUNDARY = date(2022, 4, 11)
WORKLOAD = (2, 5, 10)
PUBLISHED_WORKFLOW = 'https://pmc.ncbi.nlm.nih.gov/articles/PMC10337011/'
DECISION_METHOD = 'https://doi.org/10.1177/0272989X06295361'
RATIONALE = (
    'A flag requests a secondary protocol feasibility review. A false alert consumes a '
    'review slot, while a missed prolonged trial loses an opportunity for early planning. '
    'Compare capacity scenarios of 2, 5 and 10 additional unnecessary reviews per 100 '
    'trial records, chosen before observing independent outcomes. These are explicit '
    'research assumptions informed by published feasibility workflows; actual staffing '
    'capacity and the effect of intervention must be assessed before operational use.'
)
IDENTITY = ('nct_id', 'nct_version', 'is_obsolete')
POSTING = ('last_update_post_date', 'last_update_post_date_type',
           'study_first_post_date', 'study_first_post_date_type')
START = ('start_date', 'start_date_type', 'start_date_precision')
BASELINE = ('brief_title', 'official_title', 'brief_summary', 'detailed_description',
            'eligibility_criteria', 'enrollment_count', 'enrollment_type', 'study_type',
            'allocation', 'masking', 'primary_purpose', 'lead_sponsor_class')
OUTCOME = ('overall_status', 'completion_date', 'completion_date_type',
           'completion_date_precision', 'status_verified_date')


def archive_rows(archive, table, columns, identifiers):
    paths = sorted((archive / table).glob('*.parquet'))
    if not paths:
        raise ValueError(f'Archive table {table} has no Parquet files.')
    dataset = arrow.dataset(paths, format='parquet')
    fields = list(dict.fromkeys((*IDENTITY, *columns)))
    restrict = arrow.field('nct_id').isin(sorted(identifiers))
    for batch in dataset.to_batches(columns=fields, filter=restrict, batch_size=16384):
        yield from batch.to_pylist()


def public_date(row):
    posted = row['last_update_post_date']
    if posted and row['last_update_post_date_type'] == 'ACTUAL':
        return posted
    if (posted and row['nct_version'] == 0 and row['study_first_post_date'] == posted
            and row['study_first_post_date_type'] == 'ACTUAL'):
        return posted
    return None


def freeze_policy(candidates, exposed, output):
    frozen = freeze_release(BOUNDARY, 5, RATIONALE)
    _, scores = score_rows(
        SimpleNamespace(input=RELEASED_DURATION / 'held_out_predictions.csv',
                        model=frozen['duration_branch']), 'validation')
    frozen.update({
        'candidate_sha256': fingerprint(candidates),
        'additional_exposure_sha256': fingerprint(exposed),
        'threshold_scenarios': [{
            'false_alert_budget_per_100': budget, 'development_point': cutoff_for(scores, budget)}
            for budget in WORKLOAD],
        'primary_workload_budget': 5,
        'supporting_sources': [PUBLISHED_WORKFLOW, DECISION_METHOD],
        'cohorts': ['2022', '2023'],
        'baseline_rule': 'Last verified public version strictly before exact actual start; no later predictor values.',
        'outcome_rule': 'Exact actual completed durations. Active or suspended trials enter as prolonged only with verified follow-up beyond the endpoint; unresolved and competing outcomes are reported separately.',
    })
    write_new(output, frozen)


def cohort_index(candidates, exposed, archive):
    checked = packaged_exposure()
    checked.update(row['nct_id'] for row in read_csv(exposed, {'nct_id'}))
    trials = json.loads(candidates.read_text(encoding='utf-8'))['candidates']
    anchors = {row['nct_id']: date.fromisoformat(row['reported_start']) for row in trials}
    blocked = set(anchors).intersection(checked)
    for row in archive_rows(archive, 'id_aliases', ('alias_nct_id',), anchors.keys() | checked):
        key, alias = row['nct_id'], row['alias_nct_id']
        if alias in checked:
            blocked.add(key)
        if key in checked and alias:
            blocked.add(alias)
    return {key: value for key, value in anchors.items() if key not in blocked}, len(blocked & anchors.keys())


def selected_versions(archive, anchors, confirm_start):
    latest, baseline = {}, {}
    for row in archive_rows(archive, 'core', (*POSTING, *START, *BASELINE), anchors):
        key = row['nct_id']
        if not row['last_update_post_date'] or row['is_obsolete']:
            continue
        if key not in latest or row['nct_version'] > latest[key]['nct_version']:
            latest[key] = row
        posted = public_date(row)
        if posted and posted < anchors[key]:
            old = baseline.get(key)
            if old is None or (posted, row['nct_version']) > (public_date(old), old['nct_version']):
                baseline[key] = row
    if confirm_start:
        baseline = {
            key: row for key, row in baseline.items()
            if latest[key]['start_date'] == anchors[key]
            and latest[key]['start_date_type'] == 'ACTUAL'
            and latest[key]['start_date_precision'] == 'day'
        }
    return baseline


def archive_predictors(archive, versions, *, include_locations=True):
    needed = {key: row['nct_version'] for key, row in versions.items()}
    parts = defaultdict(Counter)
    values = defaultdict(lambda: defaultdict(set))
    tables = (
        ('arm_groups', None), ('primary_outcomes', None), ('secondary_outcomes', None),
        ('interventions', 'intervention_type'), ('conditions', 'condition'),
        ('phases', 'phase'),
    )
    if include_locations:
        tables += (('locations', 'country'),)
    for table, column in tables:
        for row in archive_rows(archive, table, (column,) if column else (), needed):
            key = row['nct_id']
            if not row['is_obsolete'] and row['nct_version'] == needed[key]:
                parts[key][table] += 1
                if column and row[column]:
                    values[key][table].add(row[column])
    for key, row in sorted(versions.items()):
        counts, items = parts[key], values[key]
        text = row['eligibility_criteria'] or ''
        yield key, {
            'study_type': row['study_type'],
            'title': row['brief_title'] or row['official_title'],
            'brief_summary': row['brief_summary'], 'detailed_description': row['detailed_description'],
            'eligibility_criteria': text or None,
            'phase': '|'.join(sorted(items['phases'])) or None,
            'design_allocation': row['allocation'], 'design_masking': row['masking'],
            'primary_purpose': row['primary_purpose'], 'sponsor_class': row['lead_sponsor_class'],
            'planned_enrollment': row['enrollment_count'] if row['enrollment_type'] == 'ESTIMATED' else None,
            'number_of_arms': counts.get('arm_groups'), 'primary_outcomes': counts.get('primary_outcomes'),
            'secondary_outcomes': counts.get('secondary_outcomes'),
            'intervention_count': counts.get('interventions'),
            'intervention_types': '|'.join(sorted(items['interventions'])) or None,
            'condition_text': ' | '.join(sorted(items['conditions'])) or None,
            'eligibility_line_count': sum(bool(line.strip()) for line in text.splitlines()) if text.strip() else None,
            'eligibility_word_count': len(re.findall(r'\b\w+\b', text)) if text.strip() else None,
            'eligibility_char_count': len(text) if text.strip() else None,
            'reported_sites': counts.get('locations'),
            'reported_countries': len(items['locations']) or None,
        }


def build_baseline(archive, anchors, output, confirm_start):
    revision = json.loads((archive / 'acquisition.json').read_text(encoding='utf-8'))['revision']
    selected = selected_versions(archive, anchors, confirm_start)
    index_path = output / 'anchors.csv'
    archive_path = output / 'baseline-versions.jsonl'
    with index_path.open('x', newline='', encoding='utf-8') as file:
        writer = csv.writer(file)
        writer.writerow(['nct_id', 'prediction_date'])
        writer.writerows(sorted(anchors.items()))
    with archive_path.open('x', encoding='utf-8') as file:
        for key, predictors in archive_predictors(archive, selected):
            row = selected[key]
            item = {'nct_id': key, 'public_posted_date': str(public_date(row)),
                    'source_version': f"{revision}:{row['nct_version']}",
                    'source_url': f'https://clinicaltrials.gov/study/{key}?tab=history',
                    'predictors': predictors}
            file.write(json.dumps(item, ensure_ascii=False) + '\n')
    report = reconstruct(index_path, archive_path)
    write_new(output / 'baseline.json', report)
    return report


def observed_endpoints(archive, anchors, latest_date):
    by_id = defaultdict(list)
    for row in archive_rows(archive, 'core', (*POSTING, *OUTCOME), anchors):
        posted = public_date(row)
        if posted and posted <= latest_date and not row['is_obsolete']:
            by_id[row['nct_id']].append((posted, row))
    counts = Counter()
    observed = {}
    for key, start in anchors.items():
        history = sorted(by_id[key], key=lambda pair: (pair[0], pair[1]['nct_version']))
        if not history:
            counts['no_verified_outcome_history'] += 1
            continue
        posted, current = history[-1]
        status = current['overall_status']
        completion = current['completion_date']
        valid_completion = (status == 'COMPLETED' and completion and start < completion <= posted
                            and current['completion_date_type'] == 'ACTUAL'
                            and current['completion_date_precision'] == 'day')
        if valid_completion:
            available = min(day for day, row in history
                            if day >= completion and row['overall_status'] == 'COMPLETED'
                            and row['completion_date'] == completion and row['completion_date_type'] == 'ACTUAL'
                            and row['completion_date_precision'] == 'day')
            observed[key] = {'nct_id': key, 'last_observed_date': str(completion),
                             'outcome_available_date': str(available), 'event_observed': '1'}
            counts['exact_actual_completion'] += 1
        elif status in {'RECRUITING', 'ACTIVE_NOT_RECRUITING', 'ENROLLING_BY_INVITATION', 'SUSPENDED'}:
            verified = current['status_verified_date']
            if verified and start <= verified <= posted:
                observed[key] = {'nct_id': key, 'last_observed_date': str(verified),
                                 'outcome_available_date': str(posted), 'event_observed': '0'}
                counts['active_with_verification_date'] += 1
            else:
                counts['unverified_active_follow_up'] += 1
        else:
            counts['other_or_inexact_status'] += 1
    return observed, dict(counts)


def batch_predict(lock, trials):
    import joblib
    import numpy as np
    import pandas as pd
    from threadpoolctl import threadpool_limits
    from src.clinical_trial_intelligence import phase_model, research

    for name, expected in lock['artifact_sha256'].items():
        if fingerprint(ROOT / name) != expected:
            raise ValueError(f'Frozen artifact checksum mismatch for {name}.')
    duration_manifest = json.loads((RELEASED_DURATION / 'manifest.json').read_text(encoding='utf-8'))
    phase_manifest = json.loads((RELEASED_PHASE / 'phase_manifest.json').read_text(encoding='utf-8'))
    duration = joblib.load(RELEASED_DURATION / 'models.joblib')
    phase = joblib.load(RELEASED_PHASE / 'phase_models.joblib')
    for bundle, manifest in ((duration, duration_manifest), (phase, phase_manifest)):
        if bundle['run_id'] != manifest['run_id']:
            raise ValueError('A frozen benchmark bundle and manifest do not match.')
    data = pd.DataFrame([trial['predictors'] for trial in trials])
    data['enrollment'] = data.get('planned_enrollment')
    models = duration['models']
    selected = models[lock['duration_branch']]
    with threadpool_limits(limits=1):
        features = research._features(data, include_design=duration_manifest['config']['enable_design_models'])
        days = np.maximum(0, selected['regressor'].predict(features))
        median = np.maximum(0, models['median_baseline']['regressor'].predict(features))
        risk = research._positive_probability(selected['classifier'], features)
        features = phase_model._phase_features(
            data.drop(columns=['phase'], errors='ignore'),
            include_design=phase_manifest['config']['enable_design_models'],
        )
        predicted_phase = phase['models'][phase_manifest['recommended_model']].predict(features)
    if not np.isfinite(days).all() or not np.isfinite(risk).all() or not ((0 <= risk) & (risk <= 1)).all():
        raise ValueError('A frozen model produced an invalid prediction.')
    return zip(days.tolist(), median.tolist(), risk.tolist(), predicted_phase.tolist(), strict=True)


def cohort_metrics(records, scenarios):
    import numpy as np
    from sklearn.metrics import accuracy_score, average_precision_score, brier_score_loss, f1_score, roc_auc_score

    completed = [row for row in records if row['actual_days'] is not None]
    phases = [(row['actual_phase'], row['phase']) for row in records if row['actual_phase']]
    risks = [(row['actual_risk'], row['risk']) for row in records if row['actual_risk'] is not None]
    actual, risk = zip(*risks) if risks else ([], [])
    actual_phase, phase = zip(*phases) if phases else ([], [])
    errors = np.array([row['days'] - row['actual_days'] for row in completed])
    median_errors = np.array([row['median_days'] - row['actual_days'] for row in completed])
    operating = []
    for scenario in scenarios:
        budget = scenario['false_alert_budget_per_100']
        point = operating_point(risks, scenario['development_point']['cutoff']) if risks else None
        operating.append({'budget': budget, 'point': point, 'budget_met': (
            point['false_alerts_per_100'] <= budget if point else None)})
        if point and point['false_positive'] + point['true_negative']:
            point['false_positive_rate'] = point['false_positive'] / (point['false_positive'] + point['true_negative'])
    return {
        'verified_baselines': len(records), 'completed_duration_n': len(completed),
        'duration_mae_days': float(np.abs(errors).mean()) if completed else None,
        'duration_rmse_days': float(np.sqrt(np.square(errors).mean())) if completed else None,
        'median_baseline_mae_days': float(np.abs(median_errors).mean()) if completed else None,
        'median_baseline_rmse_days': float(np.sqrt(np.square(median_errors).mean())) if completed else None,
        'risk_n': len(risks), 'risk_positive_n': sum(actual), 'outcome_unresolved_n': len(records) - len(risks),
        'no_skill_average_precision': sum(actual) / len(actual) if actual else None,
        'risk_auroc': roc_auc_score(actual, risk) if len(set(actual)) == 2 else None,
        'risk_average_precision': average_precision_score(actual, risk) if len(set(actual)) == 2 else None,
        'risk_brier': brier_score_loss(actual, risk) if risks else None,
        'phase_n': len(phases),
        'phase_accuracy': accuracy_score(actual_phase, phase) if phases else None,
        'phase_macro_f1': f1_score(actual_phase, phase, average='macro', zero_division=0) if phases else None,
        'risk_operating_points': operating,
    }


def evaluate_archive(policy, lock_sha, candidates, exposed, archive, baseline, output):
    from src.clinical_trial_intelligence.phase_model import normalize_phase

    if fingerprint(policy) != lock_sha:
        raise ValueError('The evaluation policy differs from its pre-outcome lock.')
    lock = json.loads(policy.read_text(encoding='utf-8'))
    if lock['candidate_sha256'] != fingerprint(candidates) or lock['additional_exposure_sha256'] != fingerprint(exposed):
        raise ValueError('The candidate or exposure list differs from the preregistered list.')
    anchors, overlap = cohort_index(candidates, exposed, archive)
    rows = load_baseline(baseline)
    for key, row in rows.items():
        if key not in anchors or str(anchors[key]) != row['prediction_date']:
            raise ValueError('A baseline trial differs from the locked eligibility index.')
    source = json.loads((archive / 'acquisition.json').read_text(encoding='utf-8'))
    if any(row['source_version'].split(':')[0] != source['revision'] for row in rows.values()):
        raise ValueError('Historical predictors and outcomes must use the same pinned registry archive.')
    screen = json.loads(candidates.read_text(encoding='utf-8'))
    as_of = date.fromisoformat(screen['registry_version']['dataTimestamp'][:10])
    predictions = list(batch_predict(lock, list(rows.values())))
    verdicts, endpoint_counts = observed_endpoints(archive, {key: anchors[key] for key in rows}, as_of)
    groups = defaultdict(list)
    for key, (days, median, risk, phase) in zip(rows, predictions, strict=True):
        actual_days, actual_risk = None, None
        if key in verdicts:
            actual_days, actual_risk, _ = known_outcome(verdicts[key], anchors[key], lock['horizon_days'])
        group = str(anchors[key].year)
        groups[group].append({'days': days, 'median_days': median, 'risk': risk, 'phase': phase,
                              'actual_days': actual_days, 'actual_risk': actual_risk,
                              'actual_phase': normalize_phase(rows[key]['predictors']['phase'])})
    result = {
        'kind': 'independent_archived_trial_start_evaluation',
        'archive_revision': source['revision'], 'archive_source': source['source'],
        'outcome_cutoff': str(as_of), 'frozen_policy_sha256': lock_sha, 'baseline_sha256': fingerprint(baseline),
        'expected_cohorts': lock['cohorts'], 'horizon_days': lock['horizon_days'],
        'screened_by_year': dict(Counter(str(anchor.year) for anchor in anchors.values())),
        'excluded_overlap_or_alias': overlap, 'endpoint_counts': endpoint_counts,
        'cohorts': {group: cohort_metrics(records, lock['threshold_scenarios']) for group, records in groups.items()},
        'overall': cohort_metrics([row for records in groups.values() for row in records], lock['threshold_scenarios']),
    }
    write_new(output, result)
    print(json.dumps(result['overall'], indent=2))


def paired_reassessment(archive, policy, lock_sha, output):
    from sklearn.metrics import average_precision_score, brier_score_loss, mean_absolute_error, mean_squared_error, roc_auc_score

    if fingerprint(policy) != lock_sha:
        raise ValueError('The released artifact policy differs from the recorded lock.')
    lock = json.loads(policy.read_text(encoding='utf-8'))
    original, _ = score_rows(
        SimpleNamespace(input=RELEASED_DURATION / 'held_out_predictions.csv',
                        model=lock['duration_branch']), 'test')
    by_id = {row['nct_id']: row for row in original}
    anchors = {}
    for section in packaged_registry():
        key = section['identificationModule']['nctId']
        if key in by_id:
            start = section['statusModule']['startDateStruct']
            if start['type'] == 'ACTUAL' and len(start['date']) == 10:
                anchors[key] = date.fromisoformat(start['date'])
    output.mkdir(exist_ok=False, parents=True)
    report = build_baseline(archive, anchors, output, confirm_start=False)
    matched = report['records']
    actual_days = [float(by_id[row['nct_id']]['actual_duration_days']) for row in matched]
    actual_risk = [int(by_id[row['nct_id']]['actual_prolonged']) for row in matched]
    original_days = [float(by_id[row['nct_id']]['predicted_duration_days']) for row in matched]
    original_risk = [float(by_id[row['nct_id']]['prolonged_probability']) for row in matched]
    days, median, risk, _ = zip(*batch_predict(lock, matched), strict=True)

    def metrics(duration, scores):
        return {'mae_days': mean_absolute_error(actual_days, duration),
                'rmse_days': mean_squared_error(actual_days, duration) ** .5,
                'average_precision': average_precision_score(actual_risk, scores),
                'auroc': roc_auc_score(actual_risk, scores),
                'brier': brier_score_loss(actual_risk, scores)}

    result = {'kind': 'paired_trial_start_reassessment', 'original_test_count': len(by_id),
              'matched_count': len(matched), 'matched_positive_count': sum(actual_risk),
              'frozen_policy_sha256': lock_sha, 'archived_predictions': metrics(days, risk),
              'original_predictions': metrics(original_days, original_risk),
              'median_baseline_mae_days': mean_absolute_error(actual_days, median),
              'provenance': 'Both scores use the same released models, trial IDs and original outcomes. This previously inspected paired subset is separate from the independent validation.'}
    write_new(output / 'reassessment.json', result)
    print(json.dumps(result, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage', choices=['freeze', 'baseline', 'evaluate', 'reassess'])
    parser.add_argument('--candidates', type=Path)
    parser.add_argument('--exposed', type=Path)
    parser.add_argument('--archive', type=Path)
    parser.add_argument('--baseline', type=Path)
    parser.add_argument('--policy', type=Path)
    parser.add_argument('--lock-sha')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    stage_arguments = {
        'freeze': ('candidates', 'exposed'),
        'baseline': ('candidates', 'exposed', 'archive'),
        'evaluate': ('candidates', 'exposed', 'archive', 'baseline', 'policy', 'lock_sha'),
        'reassess': ('archive', 'policy', 'lock_sha'),
    }
    missing = ['--' + name.replace('_', '-') for name in stage_arguments[args.stage] if getattr(args, name) is None]
    if missing:
        parser.error(f"{args.stage} requires {' '.join(missing)}")
    if args.stage == 'freeze':
        freeze_policy(args.candidates, args.exposed, args.output)
        print('Frozen reviewer policy SHA-256', fingerprint(args.output))
        return
    if args.stage == 'evaluate':
        evaluate_archive(args.policy, args.lock_sha, args.candidates, args.exposed,
                         args.archive, args.baseline, args.output)
        return
    if args.stage == 'reassess':
        paired_reassessment(args.archive, args.policy, args.lock_sha, args.output)
        return
    args.output.mkdir(exist_ok=False, parents=True)
    anchors, overlap = cohort_index(args.candidates, args.exposed, args.archive)
    report = build_baseline(args.archive, anchors, args.output, confirm_start=True)
    print(json.dumps({'screened': report['indexed_trials'], 'excluded_overlap': overlap,
                      'verified_baselines': report['matched_trials']}))


if __name__ == '__main__':
    main()
