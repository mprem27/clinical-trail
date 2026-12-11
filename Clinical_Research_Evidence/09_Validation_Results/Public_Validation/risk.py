"""Lock workload scenarios on development data and audit them on the two historical cohorts."""

import argparse
from datetime import date
import json
from pathlib import Path
import sys

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import average_precision_score, brier_score_loss
from sklearn.pipeline import make_pipeline
from sklearn.utils.class_weight import compute_sample_weight
from threadpoolctl import threadpool_limits

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parents[2]
PROJECT = WORKSPACE if (WORKSPACE / 'configs/formulas.json').exists() else WORKSPACE / 'Clinical-5.3.1'
EVIDENCE = WORKSPACE / 'V5.3.1_Review_Evidence'
OUT = HERE / 'results'
sys.path[:0] = [str(PROJECT / 'scripts'), str(PROJECT)]

from archive_review import batch_predict, observed_endpoints
from compare_development_v53 import CATEGORICAL, NUMERIC, PREPARED, preprocessor, trial_split
from reviewer_evidence import fingerprint
from review_workload import rate_interval
from validation_v531 import RELEASED_DURATION, known_outcome, load_baseline

HORIZON = 1105
PANEL_HOURS = 1.5
ATTENDEES_ASSUMED = 5
ORIGINAL = EVIDENCE / 'frozen-review-policy.json'
BENCHMARK = RELEASED_DURATION / 'held_out_predictions.csv'
BASELINE = EVIDENCE / 'verified-independent/baseline.json'
SELECTION = OUT / 'risk-study-lock.json'
CATS = ['phase', *CATEGORICAL]
FEATURES = CATS + NUMERIC
SCENARIOS = [{'screened_per_week': screened, 'spare_full_reviews_per_week': spare,
              'alert_cap_per_100': 100 * spare / screened}
             for screened in (10, 25, 50) for spare in (0.5, 1, 2)]


def features(frame):
    frame = frame.reindex(columns=FEATURES).copy()
    for col in CATS:
        frame[col] = frame[col].fillna('Unknown').astype(str)
    for col in NUMERIC:
        frame[col] = pd.to_numeric(frame[col], errors='coerce')
    return frame


def metrics(labels, scores, cutoff, screened=None):
    known = ~np.isnan(labels)
    call = scores >= cutoff
    n = len(labels)
    positive, negative = labels == 1, labels == 0
    tp, fp, fn, tn = (int(mask.sum()) for mask in (call & positive, call & negative, ~call & positive, ~call & negative))
    unknown = int((~known & call).sum())
    screened = n if screened is None else screened
    alert = int(call.sum())
    low = rate_interval(fp, screened)
    high = rate_interval(fp + unknown, screened)
    alert_ci = rate_interval(alert, screened)
    return {
        'tp': tp, 'fp': fp, 'fn': fn, 'tn': tn, 'unknown_alerts': unknown, 'screened': screened,
        'resolved': int(known.sum()), 'sensitivity': tp / (tp + fn) if tp + fn else None,
        'sensitivity_ci95': rate_interval(tp, tp + fn),
        'resolved_precision': tp / (tp + fp) if tp + fp else None,
        'resolved_precision_ci95': rate_interval(tp, tp + fp),
        'observed_missed_prolonged_per_100_screened': 100 * fn / screened,
        'observed_missed_prolonged_ci95_per_100': [100 * value for value in rate_interval(fn, screened)],
        'false_alerts_per_100_screened_bounds': [100 * fp / screened, 100 * (fp + unknown) / screened],
        'false_alert_bounds_wilson_envelope_per_100': [100 * low[0], 100 * high[1]],
        'false_alerts_per_100_resolved': 100 * fp / (tp + fp + tn + fn) if known.any() else None,
        'total_alerts': alert, 'total_alerts_per_100_screened': 100 * alert / screened,
        'total_alerts_ci95_per_100': [100 * value for value in alert_ci],
        'panel_hours_all_alerts': PANEL_HOURS * alert,
        'person_hours_all_alerts': PANEL_HOURS * ATTENDEES_ASSUMED * alert,
        'person_hours_ci95_per_100': [100 * PANEL_HOURS * ATTENDEES_ASSUMED * value for value in alert_ci],
        'unresolved_outcomes': int((~known).sum()),
    }


def development():
    frame = pd.concat([pd.read_parquet(path, columns=['nct_id', 'start_date', 'completion_date', *FEATURES])
                       for path in sorted((PREPARED / 'shards').glob('*.parquet'))], ignore_index=True)
    train, validation = trial_split(frame, 'duration')
    durations = (pd.to_datetime(train.completion_date) - pd.to_datetime(train.start_date)).dt.days
    binary = durations.gt(HORIZON)
    candidates = {
        'plain_structured_boosting': False,
        'balanced_structured_boosting': True,
    }
    saved = pd.read_csv(BENCHMARK, low_memory=False)
    saved = saved[saved.split.eq('validation')]
    released = saved[saved.model_name.eq('design_task_selected')].set_index('nct_id')
    labels = released.loc[validation.nct_id, 'actual_prolonged'].to_numpy(float)
    actual = (pd.to_datetime(validation.completion_date) - pd.to_datetime(validation.start_date)).dt.days.gt(HORIZON)
    if not np.array_equal(labels, actual.to_numpy()):
        raise ValueError('Development labels differ from released risk endpoint.')
    scores = {'released_design_task_selected': released.loc[validation.nct_id, 'prolonged_probability'].to_numpy(float)}
    models = {}
    with threadpool_limits(limits=4):
        for name, balanced in candidates.items():
            model = make_pipeline(preprocessor(CATS), HistGradientBoostingClassifier(max_iter=160, l2_regularization=5, random_state=42))
            weight = compute_sample_weight('balanced', binary) if balanced else None
            model.fit(features(train), binary, histgradientboostingclassifier__sample_weight=weight)
            scores[name] = model.predict_proba(features(validation))[:, 1]
            models[name] = model
    return labels, scores, models, validation.nct_id.to_list(), train.nct_id.to_list(), saved


def lock():
    OUT.mkdir(exist_ok=True)
    labels, scores, models, validation_ids, training_ids, saved = development()
    # Evaluate released alternate branches for which development scores already exist.
    for name, group in saved.groupby('model_name'):
        if name == 'design_task_selected':
            continue
        criterion = group.set_index('nct_id')
        if not criterion.index.has_duplicates and set(criterion.index) == set(validation_ids):
            scores[f'archive_{name}'] = criterion.loc[validation_ids, 'prolonged_probability'].to_numpy(float)
    existing = {0.10, 0.20, 0.30, 0.34, 0.47, 0.50, 0.65}
    development_stats = {}
    selected = []
    for name, probabilities in scores.items():
        if not np.isfinite(probabilities).all():
            continue
        grid = [(threshold, metrics(labels, probabilities, threshold)) for threshold in (np.arange(101) / 100)]
        development_stats[name] = {
            'average_precision': average_precision_score(labels, probabilities),
            'brier_raw_scores': brier_score_loss(labels, probabilities),
            'thresholds': {str(float(threshold)): item for threshold, item in grid},
        }
        if name.startswith('archive_'):
            continue
        for scenario in SCENARIOS:
            valid = [(threshold, item) for threshold, item in grid if item['tp'] > 0 and
                     item['total_alerts_per_100_screened'] <= scenario['alert_cap_per_100']]
            best = max(valid, key=lambda pair: (pair[1]['tp'], -pair[1]['total_alerts'], pair[0]), default=None)
            selected.append({'name': name, **scenario, 'cutoff': float(best[0]) if best else None})
    model_path = OUT / 'risk-alternatives.joblib'
    joblib.dump(models, model_path)
    pd.DataFrame({'nct_id': validation_ids, 'actual': labels, **scores}).to_csv(OUT / 'risk-development-scores.csv', index=False)
    policy = {
        'planning_sensitivity_target_assumption': 0.5, 'minutes_per_panel': 90,
        'illustrative_attendees': ATTENDEES_ASSUMED, 'training_n': len(training_ids), 'development_n': len(validation_ids),
        'development_events': int(labels.sum()), 'horizon_days': HORIZON,
        'development_prevalence': float(labels.mean()), 'source_policy_sha256': fingerprint(ORIGINAL),
        'benchmark_sha256': fingerprint(BENCHMARK), 'alternative_model_sha256': fingerprint(model_path),
        'development_scores_sha256': fingerprint(OUT / 'risk-development-scores.csv'),
        'existing_released_cutoffs': sorted(existing), 'selected': selected,
        'selection': 'Maximize development detections within the all-alert capacity; favor fewer alerts and then higher scores on ties.',
        'development_metrics': development_stats,
    }
    SELECTION.write_text(json.dumps(policy, indent=2, allow_nan=False), encoding='utf-8')
    print(f'Locked {len(selected)} workload/model pairs, SHA-256 {fingerprint(SELECTION)}')


def standardized(point, prevalence):
    negatives = point['fp'] + point['tn']
    if not negatives or point['sensitivity'] is None:
        return {}
    expected_fp = (1 - prevalence) * point['fp'] / negatives
    expected_tp = prevalence * point['sensitivity']
    fp_ci = rate_interval(point['fp'], negatives)
    sensitivity_ci = point['sensitivity_ci95']
    return {
        'projected_false_alerts_per_100': 100 * expected_fp,
        'projected_false_alerts_ci95_per_100': [100 * (1 - prevalence) * val for val in fp_ci],
        'projected_true_alerts_per_100': 100 * expected_tp,
        'projected_total_alerts_per_100': 100 * (expected_fp + expected_tp),
        'projected_total_panel_hours_per_100': 100 * PANEL_HOURS * (expected_fp + expected_tp),
        'projected_total_person_hours_per_100': 100 * PANEL_HOURS * ATTENDEES_ASSUMED * (expected_fp + expected_tp),
        'projected_misses_per_100': 100 * prevalence * (1 - point['sensitivity']),
        'projected_missed_ci95_per_100': [100 * prevalence * (1 - val) for val in reversed(sensitivity_ci)],
        'break_even_benefit_to_false_alert_cost': expected_fp / expected_tp if expected_tp else None,
    }


def evaluate(expected_sha):
    if fingerprint(SELECTION) != expected_sha:
        raise ValueError('Operating-point lock differs from the recorded checksum.')
    lock = json.loads(SELECTION.read_text(encoding='utf-8'))
    original = json.loads(ORIGINAL.read_text(encoding='utf-8'))
    model_path = OUT / 'risk-alternatives.joblib'
    if (fingerprint(model_path) != lock['alternative_model_sha256'] or fingerprint(ORIGINAL) != lock['source_policy_sha256']
            or fingerprint(BENCHMARK) != lock['benchmark_sha256']):
        raise ValueError('A locked model or input changed.')
    previous = json.loads((EVIDENCE / 'independent-results.json').read_text(encoding='utf-8'))
    if previous['baseline_sha256'] != fingerprint(BASELINE):
        raise ValueError('Independent baseline file differs from the original release evaluation.')
    baselines = list(load_baseline(BASELINE).values())
    anchors = {row['nct_id']: date.fromisoformat(row['prediction_date']) for row in baselines}
    verdicts, counts = observed_endpoints(EVIDENCE / 'archive', anchors, date.fromisoformat(previous['outcome_cutoff']))
    records = [{'nct_id': key, 'cohort': str(start.year),
                'actual': known_outcome(verdicts[key], start, HORIZON)[1] if key in verdicts else None}
               for key, start in anchors.items()]
    frame = pd.DataFrame(records)
    old = list(batch_predict(original, baselines))
    frame['released_design_task_selected'] = [row[2] for row in old]
    with threadpool_limits(limits=4):
        matrix = features(pd.DataFrame([row['predictors'] for row in baselines]))
        for name, model in joblib.load(model_path).items():
            frame[name] = model.predict_proba(matrix)[:, 1]
    frame.to_csv(OUT / 'risk-cohort-scores.csv', index=False)
    output = []
    for cohort, group in frame.groupby('cohort'):
        actual = group.actual.to_numpy(float)
        original_cohort = previous['cohorts'][cohort]
        if int(np.isfinite(actual).sum()) != original_cohort['risk_n'] or int((actual == 1).sum()) != original_cohort['risk_positive_n']:
            raise ValueError(f'Original cohort outcome totals did not reproduce for {cohort}.')
        benchmark = 'released_design_task_selected'
        for cutoff in lock['existing_released_cutoffs']:
            point = metrics(actual, group[benchmark].to_numpy(), cutoff)
            old_point = next((item['point'] for item in original_cohort['risk_operating_points']
                              if item['point']['cutoff'] == cutoff), None)
            if old_point and (point['tp'], point['fp'], point['fn'], point['tn']) != tuple(
                    old_point[key] for key in ('true_positive', 'false_positive', 'false_negative', 'true_negative')):
                raise ValueError(f'Original operating point {cutoff} did not reproduce for {cohort}.')
            output.append({'cohort': cohort, 'name': benchmark, 'cutoff': cutoff, 'kind': 'existing',
                           **point, **standardized(point, 266 / 8299)})
        for scenario in lock['selected']:
            name, cutoff = scenario['name'], scenario['cutoff']
            if cutoff is None:
                continue
            point = metrics(actual, group[name].to_numpy(), cutoff)
            n_week = scenario['screened_per_week']
            projected = standardized(point, 266 / 8299)
            alerts_week = point['total_alerts_per_100_screened'] * n_week / 100
            meets = alerts_week <= scenario['spare_full_reviews_per_week'] and (point['sensitivity'] or 0) >= 0.5
            output.append({'cohort': cohort, 'kind': 'development_locked', **scenario, **point, **projected,
                           'alerts_per_week': alerts_week, 'panel_hours_per_week': alerts_week * PANEL_HOURS,
                           'staff_hours_per_week': alerts_week * PANEL_HOURS * ATTENDEES_ASSUMED,
                           'meets_observed_capacity_and_research_sensitivity_target': meets})
    results = {'selection_sha256': expected_sha, 'baseline_sha256': fingerprint(BASELINE),
               'cohort_outcomes_as_of': previous['outcome_cutoff'], 'outcome_audit_counts': counts,
               'reference_prevalence_for_transport_sensitivity': 266 / 8299, 'points': output}
    (OUT / 'risk-results.json').write_text(json.dumps(results, indent=2, allow_nan=False), encoding='utf-8')
    pd.DataFrame(output).to_csv(OUT / 'risk-operating-points.csv', index=False)
    print(f'Scored {len(frame)} trials and checked {len(output)} operating points.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage', choices=('lock', 'evaluate'))
    parser.add_argument('--lock-sha256')
    args = parser.parse_args()
    if args.stage == 'lock':
        lock()
    else:
        evaluate(args.lock_sha256)
