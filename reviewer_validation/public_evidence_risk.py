"""Replay published-capacity scenarios with development-locked policies and explicit outcome bounds."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parents[2]
PROJECT = ROOT / 'Clinical-5.3.1'
PRIOR = ROOT / 'Clinical_Research_Evidence/09_Validation_Results/Public_Validation/results'
DEV = PRIOR / 'risk-development-scores.csv'
PARTITIONS = PROJECT / 'data/registry-v5205-training/duration_partitions.csv'
SCORES = PRIOR / 'risk-cohort-scores.csv'
DATES = ROOT / 'V5.3.1_Review_Evidence/verified-independent/anchors.csv'
MODELS = ['released_design_task_selected', 'plain_structured_boosting', 'balanced_structured_boosting']
FIRST_STAGE = MODELS[1]
LEGACY_THRESHOLDS = [0.10, 0.20, 0.30, 0.34, 0.47, 0.50, 0.65]
THRESHOLDS = [i / 100 for i in range(1, 100)]
TARGET = .50
SCENARIOS = {
    'full_feasibility': {'weekly_slots': 2, 'minutes': 90, 'unit': 'panel minutes',
                         'source': 'https://pmc.ncbi.nlm.nih.gov/articles/PMC10337011/'},
    'short_assessment_3h': {'weekly_slots': 2, 'minutes': 72, 'unit': 'person-minutes',
                            'assumed_weekly_person_minutes': 180,
                            'source': 'https://doi.org/10.1186/s12913-015-0721-7'},
    'short_assessment_6h': {'weekly_slots': 5, 'minutes': 72, 'unit': 'person-minutes',
                            'assumed_weekly_person_minutes': 360,
                            'source': 'https://doi.org/10.1186/s12913-015-0721-7'},
}


def fingerprint(path):
    return sha256(path.read_bytes()).hexdigest()


def load_frame(scores, dates, date_field):
    frame = pd.read_csv(scores, usecols=lambda c: c in ['nct_id', 'cohort', 'actual', *MODELS])
    dated = frame.merge(dates[['nct_id', date_field]], on='nct_id', validate='one_to_one')
    if len(dated) != len(frame) or not dated[MODELS].apply(lambda c: c.between(0, 1)).all().all():
        raise ValueError('Scores must be complete, bounded and matched to dates.')
    dated['date'] = pd.to_datetime(dated[date_field], errors='raise')
    dated['week'] = dated.date.dt.to_period('W-SUN').dt.start_time
    return dated.sort_values(['date', 'nct_id']).reset_index(drop=True)


def choose(frame, slots, policy):
    order = np.arange(len(frame))
    groups = tuple(frame.groupby('week', sort=True).indices.values())
    k = np.minimum([len(g) for g in groups], slots)
    mask = np.zeros(len(frame), dtype=float)
    method = policy['method']
    if method == 'random_expected':
        for group, cap in zip(groups, k, strict=True):
            mask[group] = cap / len(group)
        return mask
    values = frame[policy['model']].to_numpy() if 'model' in policy else order
    stage_one = frame[FIRST_STAGE].to_numpy()
    for group, cap in zip(groups, k, strict=True):
        if method == 'fifo_proxy':
            selected = group[:cap]
        else:
            candidates = group
            if method == 'two_stage':
                candidates = group[np.argsort(-stage_one[group], kind='stable')[:policy['multiple'] * cap]]
            if method in ('probability_threshold', 'threshold_with_fifo_fill'):
                candidates = group[values[group] >= policy['cutoff']]
            selected = candidates[np.argsort(-values[candidates], kind='stable')[:cap]]
            if method == 'threshold_with_fifo_fill':
                selected = np.r_[selected, group[~np.isin(group, selected)][:cap-len(selected)]]
        mask[selected] = 1
    return mask


def lock(out):
    dates = pd.read_csv(PARTITIONS, usecols=['nct_id', 'split', 'start_date'])
    frame = load_frame(DEV, dates[dates.split.eq('validation')], 'start_date')
    if not frame.actual.isin([0, 1]).all() or frame.actual.nunique() != 2:
        raise ValueError('Development needs both resolved classes.')
    settings = {}
    for slots in sorted({row['weekly_slots'] for row in SCENARIOS.values()}):
        candidates = {
            'rank': [{'method': 'rank', 'model': model} for model in MODELS],
            'probability_threshold': [{'method': 'probability_threshold', 'model': model, 'cutoff': limit}
                                      for model in MODELS for limit in THRESHOLDS],
            'two_stage': [{'method': 'two_stage', 'model': model, 'multiple': m}
                          for model in MODELS if model != FIRST_STAGE for m in (2, 3, 4)],
        }
        chosen = []
        for options in candidates.values():
            def performance(option):
                mask = choose(frame, slots, option)
                return int(mask @ frame.actual.to_numpy()), -int(mask.sum())

            best = max(options, key=performance)
            detections, negative_alerts = performance(best)
            chosen.append({**best, 'dev_detections': detections, 'dev_reviews': -negative_alerts})
        settings[str(slots)] = chosen
    spec = {'development_sha256': fingerprint(DEV), 'dates_sha256': fingerprint(PARTITIONS),
            'selection': 'Maximize development detections within each policy family and weekly ceiling. Break ties by fewer reviews, then listed order.',
            'development_n': len(frame), 'development_positives': int(frame.actual.sum()),
            'scenarios': SCENARIOS, 'target_research_sensitivity': TARGET, 'settings': settings,
            'legacy_thresholds': LEGACY_THRESHOLDS, 'first_stage': FIRST_STAGE, 'seed': 531,
            'design': 'Retrospective weekly batch replay. Both temporal cohorts have been inspected before.'}
    out.mkdir(parents=True, exist_ok=True)
    path = out / 'risk-public-lock.json'
    with path.open('x', encoding='utf-8') as stream:
        json.dump(spec, stream, indent=2)
    print(f'Risk policy SHA-256 {fingerprint(path)}')


def ratio(top, bottom):
    return top / bottom if bottom > 0 else None


def bootstrap_ratio(samples, numerator, denominator, scale=1):
    valid = samples[:, denominator] > 0
    if not valid.any():
        return [None, None]
    return (scale * np.quantile(samples[valid, numerator] / samples[valid, denominator], [.025, .975])).tolist()


def metric_rows(frame, selected, random_expected, slots, draws):
    labels = frame.actual.to_numpy()
    positive, negative, unknown = labels == 1, labels == 0, ~np.isfinite(labels)
    groups = tuple(frame.groupby('week', sort=True).indices.values())
    statistics = []
    random_delta = selected - random_expected
    utility = {}
    for cost in (.25, 1., 4.):
        known_credit = random_delta * (positive - cost * negative)
        low = known_credit + unknown * np.minimum(random_delta, -cost * random_delta)
        high = known_credit + unknown * np.maximum(random_delta, -cost * random_delta)
        utility[str(cost)] = (low, high)
    for group in groups:
        pos = positive[group]
        a = selected[group]
        k = min(slots, len(group))
        statistics.append([len(group), pos.sum(), negative[group].sum(), unknown[group].sum(),
                           a.sum(), a @ pos, a @ negative[group], a @ unknown[group], k, min(k, pos.sum()),
                           *[values[group].sum() for pair in utility.values() for values in pair]])
    per_week = np.asarray(statistics)
    samples = per_week[draws].sum(axis=1)
    n, p, neg, u, a, tp, fp, up, budget, oracle, *benefit = per_week.sum(axis=0).tolist()
    fn = p - tp
    unselected_unknown = u - up
    if a > budget + 1e-9 or tp > oracle + 1e-9:
        raise ValueError('Selection exceeds the weekly slot or oracle limit.')
    return {
        'n': int(n), 'weeks': len(groups), 'known_prolonged': int(p), 'known_not_prolonged': int(neg),
        'unresolved': int(u), 'budget_slots': int(budget), 'oracle_known_captures': int(oracle),
        'oracle_sensitivity_known': ratio(oracle, p), 'reviews': a, 'true_alerts_known': tp,
        'false_alerts_known': fp, 'missed_prolonged_known': fn, 'unresolved_alerts': up,
        'sensitivity_known': ratio(tp, p), 'sensitivity_known_ci95': bootstrap_ratio(samples, 5, 1),
        'sensitivity_bounds': [ratio(tp, p + unselected_unknown), ratio(tp + up, p + up)],
        'precision_resolved': ratio(tp, tp + fp),
        'precision_resolved_ci95': bootstrap_ratio(
            np.column_stack([samples[:, 5], samples[:, 5] + samples[:, 6]]), 0, 1),
        'precision_bounds': [ratio(tp, a), ratio(tp + up, a)],
        'false_alerts_per_100_bounds': [100 * fp / n, 100 * (fp + up) / n],
        'false_alerts_per_100_bound_sampling_envelope': [
            bootstrap_ratio(samples, 6, 0, 100)[0],
            bootstrap_ratio(np.column_stack([samples[:, 6] + samples[:, 7], samples[:, 0]]), 0, 1, 100)[1]],
        'missed_prolonged_bounds': [fn, fn + unselected_unknown],
        'missed_prolonged_per_100_known_ci95': bootstrap_ratio(
            np.column_stack([samples[:, 1] - samples[:, 5], samples[:, 0]]), 0, 1, 100),
        'reviews_per_100_ci95': bootstrap_ratio(samples, 4, 0, 100),
        'delta_vs_random_benefit_bounds_per_100': {
            cost: [100 * value / n for value in benefit[i:i+2]]
            for i, cost in zip(range(0, len(benefit), 2), utility, strict=True)},
        'reaches_research_target_known': bool(p and tp/p >= TARGET),
    }


def evaluate(out, checksum, score_path=SCORES):
    lock_path = out / 'risk-public-lock.json'
    if fingerprint(lock_path) != checksum:
        raise ValueError('Risk policy digest differs.')
    spec = json.loads(lock_path.read_text(encoding='utf-8'))
    frame = load_frame(score_path, pd.read_csv(DATES), 'prediction_date')
    if set(frame.cohort) != {2022, 2023} or not frame.date.dt.year.eq(frame.cohort).all():
        raise ValueError('Unexpected evaluation cohort date.')
    if fingerprint(DEV) != spec['development_sha256']:
        raise ValueError('Development scores changed after locking policies.')
    development_ids = set(pd.read_csv(DEV, usecols=['nct_id']).nct_id)
    if development_ids.intersection(frame.nct_id):
        raise ValueError('A replay trial was used to select the policy.')
    points = []
    for cohort, group in frame.groupby('cohort'):
        group = group.reset_index(drop=True)
        weeks = group.week.nunique()
        draws = np.random.default_rng(spec['seed']).integers(weeks, size=(3000, weeks))
        for scenario, settings in spec['scenarios'].items():
            slots = settings['weekly_slots']
            policies = spec['settings'][str(slots)]
            threshold = next(p for p in policies if p['method'] == 'probability_threshold')
            random = choose(group, slots, {'method': 'random_expected'})
            comparisons = [{'method': 'fifo_proxy'}, {'method': 'random_expected'}, *policies,
                           {**threshold, 'method': 'threshold_with_fifo_fill'},
                           *[{'method': 'probability_threshold', 'model': MODELS[0],
                              'cutoff': t, 'legacy_fixed': True} for t in spec['legacy_thresholds']]]
            for policy in comparisons:
                selected = choose(group, slots, policy)
                metrics = metric_rows(group, selected, random, slots, draws)
                if 'cutoff' in policy:
                    uncapped = group[policy['model']].ge(policy['cutoff']).groupby(group.week).sum()
                    metrics['uncapped_threshold_alerts'] = int(uncapped.sum())
                    metrics['uncapped_weeks_over_limit'] = int(uncapped.gt(slots).sum())
                points.append({'cohort': int(cohort), 'scenario': scenario, 'policy': policy,
                               **metrics, 'workload_hours': metrics['reviews'] * settings['minutes'] / 60,
                               'workload_unit': settings['unit'].replace('minutes', 'hours')})
    data = {'risk_lock_sha256': checksum, 'scores_sha256': fingerprint(score_path), 'dates_sha256': fingerprint(DATES),
            'development_ids_disjoint': True,
            'uncertainty': '3,000 calendar-week bootstrap replicates for sampling. Outcome bounds allow either state for each unresolved record.',
            'relative_benefit': 'True prolonged flags credited one unit. False alerts charged 0.25, 1 or 4 units. Difference from same-budget expected random selection; unresolved outcomes varied jointly, once per trial. No outcome improvement or monetary value assumed.',
            'results': points}
    (out / 'risk-public-results.json').write_text(json.dumps(data, indent=2, allow_nan=False), encoding='utf-8')
    pd.json_normalize(points, sep='_').to_csv(out / 'risk-public-results.csv', index=False)
    print(f'Risk operating policy comparisons: {len(points)}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage', choices=['lock', 'evaluate'])
    parser.add_argument('output', type=Path)
    parser.add_argument('--sha256')
    args = parser.parse_args()
    if args.stage == 'lock':
        lock(args.output)
    else:
        evaluate(args.output, args.sha256)
