from pathlib import Path
from zipfile import ZipInfo

import numpy as np
import pandas as pd
import pytest

from import_r1_evidence import safe_member
from r1_pci import WEIGHTS, classify, formulations
from r1_workload import bounds, summarize


def test_assignment_bounds_and_zero_denominators():
    result = bounds(2,1,3,4,5,6)
    assert result['precision_low'] == 2/8
    assert result['precision_high'] == 7/8
    assert result['sensitivity_low'] == 2/11
    assert result['sensitivity_high'] == 7/10
    assert result['false_alerts_high_per_100'] == 100*6/21
    assert bounds(0,0,0,0,0,0)['known_sensitivity'] is None
    assert bounds(0,0,1,1,0,1)['precision_high'] is None


def test_replay_counts_and_competing_outcomes():
    frame = pd.DataFrame({'nct_id':[f'NCT{n:08d}' for n in range(105)],
                          'start_date':pd.date_range('2021-01-01',periods=105),
                          'score':np.arange(105)/104, 'label':[0.,1.,np.nan]*35,
                          'competing':[False,False,True]*35})
    rows = summarize(frame,10)
    assert {row['reviewed'] for row in rows} == {10}
    ranking = next(row for row in rows if row['policy']=='frozen_top_k')
    assert ranking['tp']==3 and ranking['fp']==4 and ranking['unresolved_selected']==3
    assert ranking['unresolved_competing_total']==35
    assert ranking['noncompeting_precision_low']==3/7


def test_pci_uses_existing_categories_and_explicit_ablation_mass():
    assert classify(np.array([39.99,40,70,70.01])).tolist() == [0,1,1,2]
    variants = {name:value for name,value,_ in formulations(WEIGHTS)}
    assert len(variants)==39
    assert variants['criteria_count_removed'].sum()==75
    assert variants['criteria_count_removed_renormalized'].sum()==pytest.approx(100)
    assert variants['criteria_count_relative_+10%'][0] > WEIGHTS[0]


@pytest.mark.parametrize('name', ['../bad.csv','nested/../../bad.csv','C:/bad.csv','folder/file.csv:alternate','folder/CON.txt'])
def test_reject_unsafe_zip_paths(name):
    with pytest.raises(ValueError,match='Unsafe ZIP member'):
        safe_member(ZipInfo(name))


def test_normal_archive_paths():
    assert safe_member(ZipInfo('risk/model_ready_prestart.parquet')) == 'risk/model_ready_prestart.parquet'
