"""Translate frozen risk operating points into research review workload."""

import argparse
import json
from math import sqrt
from pathlib import Path
from types import SimpleNamespace

from reviewer_evidence import fingerprint, score_rows
from validation_v531 import RELEASED_DURATION, write_new


PANEL_MINUTES = 90
TIMING_DOI = '10.1017/cts.2026.10606'


def rate_interval(events, count):
    """Wilson 95% interval for an observed event rate."""
    if not count:
        return None
    rate, z = events / count, 1.959963984540054
    denominator = 1 + z * z / count
    center = (rate + z * z / (2 * count)) / denominator
    half = z * sqrt((rate * (1 - rate) + z * z / (4 * count)) / count) / denominator
    return [max(0, center - half), min(1, center + half)]


def summarize_point(point, budget, reference_prevalence):
    tp, fp = point['true_positive'], point['false_positive']
    positives, negatives = tp + point['false_negative'], fp + point['true_negative']
    count = positives + negatives
    if not positives or not negatives:
        raise ValueError('Observed positive and negative outcomes are required for case-mix standardization.')
    sensitivity, false_positive_rate = tp / positives, fp / negatives
    expected_tp = 100 * reference_prevalence * sensitivity
    expected_fp = 100 * (1 - reference_prevalence) * false_positive_rate
    hours = PANEL_MINUTES / 60
    return {
        'cutoff': point['cutoff'], 'research_false_alert_cap_per_100': budget,
        'scenario_false_alert_panel_hour_cap_per_100': hours * budget,
        'observed_risk_outcomes': count, 'observed_negatives': negatives,
        'observed_false_alerts': fp,
        'observed_total_alerts': tp + fp,
        'observed_false_alert_panel_hours_per_100': 100 * hours * fp / count,
        'observed_total_alert_panel_hours_per_100': 100 * hours * (tp + fp) / count,
        'observed_false_positive_rate': false_positive_rate,
        'false_positive_rate_ci95': rate_interval(fp, negatives),
        'standardized_false_alerts_per_100': expected_fp,
        'standardized_total_alerts_per_100': expected_tp + expected_fp,
        'standardized_false_alert_panel_hours_per_100': expected_fp * hours,
        'standardized_total_alert_panel_hours_per_100': (expected_tp + expected_fp) * hours,
        'standardized_research_cap_met': expected_fp <= budget,
        'standardized_break_even_benefit_to_false_alert_cost': expected_fp / expected_tp if expected_tp else None,
    }


def report(evaluation, policy):
    locked = json.loads(policy.read_text(encoding='utf-8'))
    result = json.loads(evaluation.read_text(encoding='utf-8'))
    if fingerprint(policy) != result['frozen_policy_sha256']:
        raise ValueError('The independent results and the original frozen cutoff policy do not match.')
    _, reference = score_rows(SimpleNamespace(input=RELEASED_DURATION/'held_out_predictions.csv',
                                             model=locked['duration_branch']), 'test')
    historical_prevalence = sum(label for label, _ in reference) / len(reference)
    cutoffs = {item['false_alert_budget_per_100']: item['development_point']['cutoff']
               for item in locked['threshold_scenarios']}
    cohorts = {}
    for year, group in result['cohorts'].items():
        points = []
        for item in group['risk_operating_points']:
            point, budget = item['point'], item['budget']
            if not point or point['cutoff'] != cutoffs[budget]:
                raise ValueError(f'The {year} results do not use the frozen cutoff for budget {budget}.')
            points.append(summarize_point(point, budget, historical_prevalence))
        if {item['research_false_alert_cap_per_100'] for item in points} != cutoffs.keys():
            raise ValueError(f'The {year} report is missing one or more locked operating points.')
        cohorts[year] = points
    return {
        'kind': 'frozen_cutoff_review_workload_sensitivity',
        'timing_source_doi': TIMING_DOI, 'panel_minutes_per_full_feasibility_discussion': PANEL_MINUTES,
        'policy_sha256': fingerprint(policy), 'evaluation_sha256': fingerprint(evaluation),
        'historical_reference_prevalence': historical_prevalence,
        'historical_reference_count': len(reference),
        'interpretation': [
            'Tosun et al. reported a 90-minute multidisciplinary discussion per protocol in a published feasibility workflow.',
            'Panel meeting hours count elapsed discussion time. Preparation, follow-up and the number of attendees are outside this estimate.',
            'The workload scenarios translate prespecified research capacities. The study supplies a duration per review, with staffing capacity and the cost of missed prolongation still unknown for the intended use.',
            'Case-mix standardization is a descriptive sensitivity calculation using observed cohort rates and prevalence from the older 8,299-trial test. The cutoffs were held fixed.',
            'The break-even ratio compares expected captured prolonged cases and false alerts under a two-cost model. It is not an estimate of the true clinical benefit of review.',
        ],
        'cohorts': cohorts,
    }


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--evaluation', type=Path, required=True)
    parser.add_argument('--policy', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    result = report(args.evaluation, args.policy)
    write_new(args.output, result)
    print(f'Checked {sum(map(len, result["cohorts"].values()))} locked cohort operating points.')
