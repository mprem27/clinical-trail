"""Refresh outcomes against frozen historical inputs and report unresolved-label bounds."""

import argparse
from collections import Counter
from datetime import date
import json
from pathlib import Path
import shutil
import sys

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score

from public_evidence_risk import ROOT, PROJECT, SCORES, fingerprint, evaluate

sys.path.insert(0, str(PROJECT / 'scripts'))
sys.path.insert(0, str(PROJECT))
from archive_review import batch_predict, load_baseline
from review_workload import rate_interval
from validation_v531 import RELEASED_DURATION

EVIDENCE = ROOT / 'V5.3.1_Review_Evidence'
BASELINE = EVIDENCE / 'verified-independent/baseline.json'
PREVIOUS = EVIDENCE / 'independent-results.json'
LOCKED = EVIDENCE / 'frozen-review-policy.json'
REPLAY = ROOT / 'outputs/cti-public-evidence/risk-public-lock.json'
ACTIVE = {'RECRUITING', 'ACTIVE_NOT_RECRUITING', 'ENROLLING_BY_INVITATION', 'SUSPENDED'}
COMPETING = {'TERMINATED', 'WITHDRAWN'}
HORIZON = 1105


def strict_date(value):
    if not value or len(value) != 10:
        return None
    return date.fromisoformat(value)


def outcome(status, start, asof):
    latest_start = status.get('startDateStruct', {})
    if latest_start.get('type') == 'ACTUAL' and strict_date(latest_start.get('date')) not in (None, start):
        return None, None, 'mismatched_actual_start'
    posted = strict_date(status.get('lastUpdatePostDateStruct', {}).get('date'))
    if posted is None or posted > asof:
        return None, None, 'invalid_as_of_post_date'
    overall = status.get('overallStatus')
    completed = status.get('completionDateStruct', {})
    end = strict_date(completed.get('date'))
    if overall == 'COMPLETED' and completed.get('type') == 'ACTUAL' and end and start < end <= posted:
        elapsed = (end - start).days
        return int(elapsed > HORIZON), elapsed, 'exact_actual_completion'
    if overall in COMPETING:
        return None, None, 'competing_end_state'
    if overall in ACTIVE:
        verification = status.get('statusVerifiedDate', '')
        if len(verification) == 7:
            verification += '-01'
        verified = strict_date(verification)
        if verified and start <= verified <= posted and (verified - start).days > HORIZON:
            return 1, None, 'verified_active_beyond_horizon'
        return None, None, 'active_with_insufficient_verified_follow_up'
    return None, None, 'inexact_or_unresolved_status'


def metrics(actual, scores):
    known = np.isfinite(actual)
    y, p = actual[known], scores[known]
    positive, negative = int((y == 1).sum()), int((y == 0).sum())
    losses = (p-y)**2
    possible = scores[~known]
    bounds = [(float(losses.sum()) + np.minimum(possible**2, (1-possible)**2).sum()) / len(scores),
              (float(losses.sum()) + np.maximum(possible**2, (1-possible)**2).sum()) / len(scores)]
    return {'screened': len(scores), 'resolved_risk': len(y), 'unresolved': int((~known).sum()),
            'known_prolonged': positive, 'known_negative': negative,
            'resolved_auroc': float(roc_auc_score(y, p)) if positive and negative else None,
            'resolved_average_precision': float(average_precision_score(y, p)) if positive and negative else None,
            'resolved_brier': float(losses.mean()) if len(y) else None,
            'brier_all_trial_label_bounds': list(map(float, bounds))}


def ratio(top, bottom):
    return float(top / bottom) if bottom else None


def threshold(actual, scores, cut):
    pred = scores >= cut
    positive, negative, missing = actual == 1, actual == 0, ~np.isfinite(actual)
    tp, fp, fn, tn = (int(m.sum()) for m in [pred & positive, pred & negative, ~pred & positive, ~pred & negative])
    unknown_alerts = int((pred & missing).sum())
    n, reviews = len(actual), int(pred.sum())
    missed_unknown = int((missing & ~pred).sum())
    return {'cutoff': cut, 'n': n, 'reviews': reviews, 'tp': tp, 'fp': fp, 'fn': fn, 'tn': tn,
            'unresolved_alerts': unknown_alerts, 'resolved_sensitivity': ratio(tp, tp+fn),
            'resolved_sensitivity_ci95': rate_interval(tp, tp+fn),
            'resolved_precision': ratio(tp, tp+fp), 'resolved_precision_ci95': rate_interval(tp, tp+fp),
            'resolved_specificity': ratio(tn, tn+fp), 'resolved_npv': ratio(tn, tn+fn),
            'resolved_accuracy': ratio(tp+tn, tp+tn+fp+fn),
            'sensitivity_all_bounds': [ratio(tp, tp+fn+missed_unknown), ratio(tp+unknown_alerts, tp+fn+unknown_alerts)],
            'precision_all_bounds': [ratio(tp, reviews), ratio(tp+unknown_alerts, reviews)],
            'fa_per_100_bounds': [100*fp/n, 100*(fp+unknown_alerts)/n],
            'panel_hours_at_90m_per_review': 1.5*reviews,
            'reviews_per_known_positive_detected': ratio(reviews, tp)}


def duration_metrics(group):
    complete = group.dropna(subset=['actual_days'])
    if complete.empty:
        return {'exact_completions': 0}
    errors = (complete.predicted_days - complete.actual_days).to_numpy()
    comparator = (complete.median_days - complete.actual_days).to_numpy()
    n = len(errors)
    draw = np.random.default_rng(531).integers(n, size=(2000, n))
    difference = np.abs(errors) - np.abs(comparator)
    return {'exact_completions': n, 'mae_days': float(np.abs(errors).mean()),
            'rmse_days': float(np.sqrt(np.mean(errors**2))),
            'median_baseline_mae_days': float(np.abs(comparator).mean()), 'mean_signed_error_days': float(errors.mean()),
            'paired_mae_difference_ci95': np.quantile(difference[draw].mean(axis=1), [.025, .975]).tolist()}


def evaluate_refresh(out, asof):
    previous = json.loads(PREVIOUS.read_text(encoding='utf-8'))
    lock = json.loads(LOCKED.read_text(encoding='utf-8'))
    baseline = load_baseline(BASELINE)
    if previous['baseline_sha256'] != fingerprint(BASELINE) or previous['frozen_policy_sha256'] != fingerprint(LOCKED):
        raise ValueError('The old evaluation and frozen artifacts do not match.')
    scores = pd.read_csv(SCORES).set_index('nct_id', verify_integrity=True)
    old = previous['overall']
    stable = (len(scores), int(scores.actual.notna().sum()), int(scores.actual.eq(1).sum()))
    if stable != (old['verified_baselines'], old['risk_n'], old['risk_positive_n']) or set(scores.index) != set(baseline):
        raise ValueError('Original clinical outcome counts or trial IDs changed.')

    newest = {}
    for path in sorted((out / 'source_data/verified_registry_outcomes').glob('[0-9][0-9][0-9].json')):
        meta = json.loads(path.with_suffix('.json.meta.json').read_text(encoding='utf-8'))
        if meta['sha256'] != fingerprint(path):
            raise ValueError(f'Raw outcome batch checksum mismatch for {path.name}.')
        for item in json.loads(path.read_text(encoding='utf-8'))['studies']:
            section = item['protocolSection']
            key = section['identificationModule']['nctId']
            if key in newest or key not in baseline:
                raise ValueError('Duplicate or out-of-cohort IDs in refreshed endpoints.')
            newest[key] = section['statusModule']

    rows = []
    for key, historic in baseline.items():
        start = date.fromisoformat(historic['prediction_date'])
        metadata = newest.get(key)
        prior = scores.at[key, 'actual']
        prior = int(prior) if pd.notna(prior) else None
        new, days, reason = outcome(metadata, start, asof) if metadata else (None, None, 'record_not_returned')
        contradictory = new is not None and prior is not None and new != prior
        actual = None if contradictory else new if new is not None else prior
        rows.append({'nct_id': key, 'cohort': start.year, 'start_date': start.isoformat(),
                     'old_risk_label': prior, 'current_release_risk_label': new, 'actual': actual,
                     'actual_days': None if contradictory else days, 'record_returned': metadata is not None,
                     'status': metadata.get('overallStatus', '') if metadata else '',
                     'outcome_rule': 'contradictory_refresh' if contradictory else reason,
                     'last_registry_posted': metadata.get('lastUpdatePostDateStruct', {}).get('date', '') if metadata else '',
                     'preserved_archival_label': bool(prior is not None and new is None)})
    outcomes = pd.DataFrame(rows).set_index('nct_id', verify_integrity=True)
    model_output = list(batch_predict(lock, list(baseline.values())))
    outcomes['predicted_days'] = [row[0] for row in model_output]
    outcomes['median_days'] = [row[1] for row in model_output]
    risk = np.array([row[2] for row in model_output])
    if not np.allclose(risk, scores.loc[outcomes.index, 'released_design_task_selected'], atol=1e-9):
        raise ValueError('Frozen risk scores did not reproduce on pre-start predictors.')
    outcomes['prolonged_probability'] = risk
    outcomes.reset_index().to_csv(out / 'Temporal_Outcome_Audit.csv', index=False)
    results, threshold_rows = [], []
    cutoffs = [.10, .20, .30, .34, .47, .50, .65, 1.01]
    for label, group in [('all', outcomes), *outcomes.groupby('cohort')]:
        actual = group.actual.to_numpy(float)
        probability = group.prolonged_probability.to_numpy()
        report = {'cohort': str(label), 'outcomes_as_of': asof.isoformat(),
                  'fetched': int(group.record_returned.sum()), 'prior_resolved_risk': int(group.old_risk_label.notna().sum()),
                  'newly_resolved_risk': int((group.actual.notna() & group.old_risk_label.isna()).sum()),
                  'conflicts': int(group.outcome_rule.eq('contradictory_refresh').sum()),
                  'competing_statuses': int(group.outcome_rule.eq('competing_end_state').sum()),
                  **metrics(actual, probability), **duration_metrics(group)}
        results.append(report)
        threshold_rows.extend({'cohort': str(label), 'evaluation': 'updated_temporal_replay', **threshold(actual, probability, cut)}
                              for cut in cutoffs)

    legacy = pd.read_csv(RELEASED_DURATION / 'held_out_predictions.csv', low_memory=False)
    legacy = legacy[legacy.split.eq('test') & legacy.model_name.eq(lock['duration_branch'])]
    if len(legacy) != 8299 or int(legacy.actual_prolonged.sum()) != 266:
        raise ValueError('Unexpected original benchmark size or events.')
    for cut in cutoffs:
        threshold_rows.append({'cohort': 'original_test', 'evaluation': 'published_benchmark',
                               **threshold(legacy.actual_prolonged.to_numpy(), legacy.prolonged_probability.to_numpy(), cut)})

    for name, data in [('Temporal_Validation_Results', results), ('Risk_Threshold_Results', threshold_rows)]:
        pd.DataFrame(data).to_csv(out / f'{name}.csv', index=False)
    note = {'results': results, 'source_baseline_sha256': fingerprint(BASELINE),
            'frozen_policy_sha256': fingerprint(LOCKED),
            'outcome_rules': dict(Counter(outcomes.outcome_rule)), 'original_risk_counts': list(stable),
            'survival_metric_scope': 'Frozen model produces one binary horizon score. Integrated Brier requires a survival curve. '
            'Competing statuses and unknown outcome verification are not known independent censoring; IPCW and time-dependent '
            'AUC were not used as headline estimates. Complete-label metrics and unrestricted label bounds are reported.'}
    (out / 'temporal-refresh.json').write_text(json.dumps(note, indent=2, allow_nan=False) + '\n', encoding='utf-8')

    refreshed_scores = scores.copy()
    refreshed_scores['actual'] = outcomes.actual
    score_path = out / 'Refreshed_Cohort_Scores.csv'
    refreshed_scores.reset_index().to_csv(score_path, index=False)
    shutil.copy2(REPLAY, out / REPLAY.name)
    evaluate(out, fingerprint(REPLAY), score_path)
    shutil.copy2(out / 'risk-public-results.csv', out / 'Capacity_Constrained_Ranking_Results.csv')
    print(results)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('--as-of', type=date.fromisoformat, required=True)
    args = parser.parse_args()
    evaluate_refresh(args.output, args.as_of)
