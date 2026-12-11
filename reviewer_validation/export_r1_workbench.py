"""Export aggregate-only R1 tables for the workbench's offline view."""

import argparse
import csv
import json
from pathlib import Path


def read_rows(path):
    with path.open(encoding='utf-8-sig', newline='') as stream:
        return list(csv.DictReader(stream))


def export(source, destination, supplement=None, pilot=None):
    rows = read_rows(source/'R1_Review_Budgets.csv')
    summary = json.loads((source/'R1_Analysis_Summary.json').read_text(encoding='utf-8'))
    risk = summary['risk']
    cohorts, output = {}, []
    for row in rows:
        cohorts[row['cohort']] = {'screened':int(row['screened']),
                                 'unresolved':int(row['unresolved_selected'])+int(row['unresolved_not_selected'])}
        numbers = ('known_sensitivity','precision_low','precision_high',
                   'false_alerts_low_per_100','false_alerts_high_per_100')
        output.append({'cohort':row['cohort'],'policy':row['policy'],
                       'budget_per_100':int(row['budget_per_100']),'reviewed':int(row['reviewed']),
                       **{key:float(row[key]) if row[key] else None for key in numbers}})
    data = {'modelReady':risk['model_ready'],'unresolved':risk['outcomes']['unresolved'],
            'cohorts':cohorts,'freshMetrics':{},'aactPilot':None,'replays':output,
            'pci':summary['pci'],'regulatory':summary['regulatory']}
    if supplement:
        fresh = supplement/'01_R1_1_Independent_Validation/Fresh_Cohort'
        capacity = supplement/'02_R1_2_Review_Capacity'
        release = json.loads((fresh/'Acquisition_and_Overlap_Audit.json').read_bytes())['source']['version']['dataTimestamp']
        selected = {'all_interventional', 'registered_phase_I_IV_drug'}
        for row in read_rows(fresh/'Fresh_Metrics_With_Uncertainty.csv'):
            if row['scope'] in selected:
                scope = row['scope']
                cohorts[scope] = {'screened':int(row['n']), 'unresolved':int(row['unresolved'])}
                data['freshMetrics'][scope] = {
                    'positive':int(row['positive']), 'negative':int(row['negative']), 'release':release,
                    **{field:float(row[field]) for field in ('auroc','auroc_ci95_low','auroc_ci95_high')},
                }
        for file in ('Fresh_Cohort_Review_Budget_Results.csv','Fresh_Two_Stage_Review_Results.csv'):
            for row in read_rows(capacity/file):
                if row['scope'] in selected and row['budget_per_100']:
                    output.append({'cohort':row['scope'], 'policy':row['policy'],
                                   'budget_per_100':int(row['budget_per_100']), 'reviewed':int(row['reviewed']),
                                   **{key:float(row[key]) if row[key] else None for key in numbers}})
    if pilot:
        audit = json.loads(pilot.read_bytes())
        data['aactPilot'] = {key:audit[key] for key in ('pilot_n','negative','unresolved','fresh_prescored_id_overlap','snapshot')}
    destination.write_text(json.dumps(data,indent=2,allow_nan=False)+'\n',encoding='utf-8')


if __name__ == '__main__':
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument('results',type=Path)
    args.add_argument('destination',type=Path)
    args.add_argument('--supplement',type=Path)
    args.add_argument('--pilot',type=Path)
    options = args.parse_args()
    export(options.results,options.destination,options.supplement,options.pilot)
