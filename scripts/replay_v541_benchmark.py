"""Recompute the archived duration and risk benchmark without fitting or selecting a model."""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import binomtest
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score

ROOT = Path(__file__).resolve().parents[1]
BUNDLE = ROOT / 'examples' / 'registry-duration-v5205'
BRANCH = 'design_task_selected'
HORIZON_DAYS = 1105
THRESHOLDS = (0.50, 0.30, 0.20, 0.10)
REVIEW_BUDGETS = (5, 10, 20)


def sha256(path: Path) -> str:
    with path.open('rb') as handle:
        return hashlib.file_digest(handle, 'sha256').hexdigest()


def read_cohort(path: Path, manifest_path: Path) -> pd.DataFrame:
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    predictions = pd.read_csv(path)
    held_out = predictions.loc[predictions['split'].eq('test') & predictions['model_name'].eq(BRANCH)].copy()
    membership = manifest['splits']['test']['nct_ids']
    if len(held_out) != len(membership) or held_out['nct_id'].duplicated().any() or set(held_out['nct_id']) != set(membership):
        raise ValueError('The saved predictions do not match the frozen holdout membership.')
    if not held_out['prolonged_threshold_days'].eq(HORIZON_DAYS).all():
        raise ValueError('The saved predictions use a different duration cutoff.')
    if not held_out['actual_prolonged'].isin([0, 1]).all():
        raise ValueError('Every retained outcome needs an observed binary label.')
    values = held_out[['actual_duration_days', 'predicted_duration_days', 'prolonged_probability']]
    if not np.isfinite(values.to_numpy()).all() or (values < 0).any().any() or not values['prolonged_probability'].le(1).all():
        raise ValueError('Nonfinite or out-of-range benchmark values.')
    if not held_out['actual_prolonged'].eq(held_out['actual_duration_days'].gt(HORIZON_DAYS)).all():
        raise ValueError('Archived labels differ from the documented outcome definition.')
    return held_out


def ratio(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def interval(numerator: int, denominator: int) -> list[float] | None:
    if not denominator:
        return None
    result = binomtest(numerator, denominator).proportion_ci(method='wilson')
    return [result.low, result.high]


def operating_point(truth: pd.Series, selected: pd.Series) -> dict:
    tp = int((truth & selected).sum())
    fp = int((~truth & selected).sum())
    fn = int((truth & ~selected).sum())
    tn = int((~truth & ~selected).sum())
    return {
        'screened': len(truth), 'reviewed': tp + fp, 'tp': tp, 'fp': fp, 'fn': fn, 'tn': tn,
        'sensitivity': ratio(tp, tp + fn), 'sensitivity_ci95': interval(tp, tp + fn),
        'precision': ratio(tp, tp + fp), 'precision_ci95': interval(tp, tp + fp),
        'specificity': ratio(tn, tn + fp), 'f1': ratio(2 * tp, 2 * tp + fp + fn),
        'accuracy': ratio(tp + tn, len(truth)),
        'false_alerts_per_100': 100 * fp / len(truth), 'false_alert_fraction_ci95': interval(fp, len(truth)),
    }


def replay(path: Path, manifest_path: Path) -> dict:
    cohort = read_cohort(path, manifest_path)
    truth = cohort['actual_prolonged'].eq(1)
    scores = cohort['prolonged_probability']
    thresholds = [
        {'cutoff': cutoff, **operating_point(truth, scores.ge(cutoff))}
        for cutoff in THRESHOLDS
    ]
    ranked_ids = cohort.sort_values(['prolonged_probability', 'nct_id'], ascending=[False, True])['nct_id']
    budgets = []
    for budget in REVIEW_BUDGETS:
        slots = len(cohort) * budget // 100
        selected = cohort['nct_id'].isin(ranked_ids.iloc[:slots])
        budgets.append({
            'budget_per_100_screened': budget, 'review_slots': slots, 'random_expected_true_positives': slots * float(truth.mean()),
            'maximum_possible_sensitivity': ratio(min(slots, int(truth.sum())), int(truth.sum())),
            **operating_point(truth, selected),
        })
    errors = cohort['predicted_duration_days'] - cohort['actual_duration_days']
    bands = pd.cut(cohort['actual_duration_days'], [0, 180, 365, 730, np.inf], include_lowest=True)
    duration_groups = []
    for band, signed in errors.groupby(bands, observed=True):
        duration_groups.append({
            'observed_days': [max(0, float(band.left)), float(band.right) if np.isfinite(band.right) else None],
            'n': len(signed), 'mae_days': float(signed.abs().mean()),
            'rmse_days': float(np.sqrt(signed.pow(2).mean())), 'bias_days': float(signed.mean()),
        })
    return {
        'created_at_utc': datetime.now(timezone.utc).isoformat(),
        'evidence_scope': 'Retrospective frozen test with observed outcomes. All-trial ranking is an offline research scenario. Row-level Wilson intervals describe observed proportions and do not measure workflow benefit.',
        'selection_rule': 'Rank all retained scores in descending order, break ties by NCT ID, and use floor(n × budget / 100) review slots.',
        'prediction_sha256': sha256(path), 'manifest_sha256': sha256(manifest_path),
        'branch': BRANCH, 'outcome': f'Observed duration greater than {HORIZON_DAYS} days',
        'n': len(cohort), 'events': int(truth.sum()),
        'duration': {
            'mae_days': float(errors.abs().mean()), 'rmse_days': float(np.sqrt(errors.pow(2).mean())),
            'median_absolute_error_days': float(errors.abs().median()), 'ranges': duration_groups,
        },
        'risk': {
            'roc_auc': float(roc_auc_score(truth, scores)), 'average_precision': float(average_precision_score(truth, scores)),
            'brier': float(brier_score_loss(truth, scores)), 'thresholds': thresholds, 'budgets': budgets,
        },
    }


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--predictions', type=Path, default=BUNDLE / 'held_out_predictions.csv')
    parser.add_argument('--manifest', type=Path, default=BUNDLE / 'manifest.json')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    result = replay(args.predictions, args.manifest)
    with args.output.open('x', encoding='utf-8') as handle:
        json.dump(result, handle, indent=2, allow_nan=False)
        handle.write('\n')
