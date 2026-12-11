import json
from pathlib import Path
import sys

import pytest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from review_workload import report, summarize_point


def test_workload_distinguishes_false_reviews_from_all_reviews():
    point = {'cutoff': .47, 'true_positive': 20, 'false_negative': 20,
             'false_positive': 10, 'true_negative': 50}
    result = summarize_point(point, 5, .10)
    assert result['observed_false_alert_panel_hours_per_100'] == 15
    assert result['observed_total_alert_panel_hours_per_100'] == 45
    assert result['standardized_false_alerts_per_100'] == 15
    assert result['standardized_total_alert_panel_hours_per_100'] == 30
    assert result['standardized_break_even_benefit_to_false_alert_cost'] == 3
    assert result['standardized_research_cap_met'] is False


def test_bundled_workload_uses_original_frozen_cutoffs(tmp_path):
    evidence = ROOT / 'examples/v531'
    result = report(evidence/'independent-results.json', evidence/'frozen-review-policy.json')
    assert result['historical_reference_count'] == 8299
    assert set(result['cohorts']) == {'2022', '2023'}
    for cohort in result['cohorts'].values():
        assert [point['cutoff'] for point in cohort] == [.65, .47, .34]
        assert all(not point['standardized_research_cap_met'] for point in cohort)
    changed = tmp_path / 'changed.json'
    wrong = json.loads((evidence/'independent-results.json').read_text(encoding='utf-8'))
    wrong['cohorts']['2022']['risk_operating_points'][0]['point']['cutoff'] = .49
    changed.write_text(json.dumps(wrong), encoding='utf-8')
    with pytest.raises(ValueError, match='frozen cutoff'):
        report(changed, evidence/'frozen-review-policy.json')
