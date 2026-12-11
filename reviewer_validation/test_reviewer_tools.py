from hashlib import sha256
import json
from pathlib import Path

import pandas as pd
import pytest

from PCI_Expert_Validation import intake, manifest_rows
from Risk_Capacity_Validation import capacity, ordering, summarize


RESULTS = Path(__file__).parent/'results'


def test_review_capacity_known_answer():
    assert capacity(10,90,25,5)['total_alerts_cap_per_100']==4
    assert capacity(0,90,25,5)['whole_reviews']==0
    with pytest.raises(ValueError):
        capacity(10,0,25)


def test_fractional_slots_and_stable_ties():
    frame=pd.DataFrame({'nct_id':[f'NCT{n:08}' for n in range(23)],'start_date':['2023-01-01']*23,
                        'actual':[0,1]*11+[0],'score':[.7]*23,'baseline_structured':[.5]*23})
    data,selected,count,scores=ordering(frame,10,.5,'score','top_k')
    assert count==1
    assert data.loc[selected,'nct_id'].tolist()==['NCT00000010']
    report=summarize(data,selected,count,scores)
    assert report['confirmed_false_alerts']==1
    assert report['missed_prolonged']==11


def test_redacted_assignments_and_empty_data_guard():
    manifest=RESULTS/'Protocol_Version_Manifest.csv'
    records=manifest_rows(manifest)
    packet=pd.read_csv(RESULTS/'Blinded_Protocol_Assignments.csv')
    assert len(records)==56
    assert records.analysis_partition.value_counts().to_dict()=={'independent':42,'development':14}
    assert set(packet)=={'assignment_id','document_sha256','registry_document_date','protocol_url','pdf_pages'}
    assert packet.document_sha256.tolist()==records.document_sha256.tolist()
    with pytest.raises(ValueError,match='Genuine blinded ratings'):
        intake(manifest,RESULTS/'Independent_Expert_Rating_Template.csv',RESULTS/'PCI_Protocol_Abstraction_Template.csv')


def test_public_protocol_and_locked_results_identity():
    manifest=manifest_rows(RESULTS/'Protocol_Version_Manifest.csv')
    if (RESULTS/'protocols').is_dir():
        for row in manifest.itertuples():
            assert sha256((RESULTS/row.local_pdf).read_bytes()).hexdigest()==row.document_sha256
    result=json.loads((RESULTS/'Risk_Capacity_Results.json').read_text())
    assert result['policy_sha256']==sha256((RESULTS/'Risk_Capacity_Lock.json').read_bytes()).hexdigest()
    assert len(result['results'])==18
    assert all(row['alerts']<=row['capacity_slots'] for row in result['results'])
    assert not any(row['meets_both_targets'] for row in result['results'])
