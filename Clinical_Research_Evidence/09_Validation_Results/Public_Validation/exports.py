"""Generate analysis tables and figures from executed reviewer experiments."""

from collections import Counter
from pathlib import Path
import json
import shutil

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.calibration import calibration_curve
from sklearn.metrics import average_precision_score, brier_score_loss, precision_recall_curve, roc_auc_score

from risk import BENCHMARK, BASELINE, EVIDENCE, OUT, PREPARED, PROJECT, fingerprint, load_baseline

ROOT = OUT.parent
TABLES = ROOT / 'deliverables'


def csv(name, data):
    pd.DataFrame(data).to_csv(TABLES / (name + '.csv'), index=False)


def read(name):
    return json.loads((OUT / name).read_text(encoding='utf-8'))


def duration():
    original = pd.read_csv(BENCHMARK, low_memory=False)
    original = original[original.split.eq('test') & original.model_name.eq('design_task_selected')].copy()
    assert len(original) == 8299 and not original.nct_id.duplicated().any()
    fields = ['nct_id', 'phase', 'study_type', 'condition_text', 'planned_enrollment']
    registry = pd.concat([pd.read_parquet(path, columns=fields)
                          for path in sorted((PREPARED / 'shards').glob('*.parquet'))], ignore_index=True)
    frame = original.merge(registry, on='nct_id', how='left', validate='one_to_one')
    frame['error_days'] = frame.predicted_duration_days - frame.actual_duration_days
    frame['absolute_error_days'] = frame.error_days.abs()
    frame['duration_band_days'] = pd.cut(frame.actual_duration_days, [0,180,365,730,1825,np.inf],
                                          labels=['1-180','181-365','366-730','731-1825','1826+'])
    frame['planned_enrollment_band'] = pd.cut(pd.to_numeric(frame.planned_enrollment, errors='coerce'),
        [-1,49,199,999,np.inf], labels=['0-49','50-199','200-999','1000+'])
    frame['retrospective_training_relative_pci_band'] = pd.cut(pd.to_numeric(frame.pci, errors='coerce'),
        [-1,40,70,100], labels=['<=40','>40 to 70','>70'])
    frame['first_reported_condition'] = frame.condition_text.fillna('Missing').str.split(r'\s*[|;]\s*', n=1).str[0]
    top = set(frame.first_reported_condition.value_counts().head(10).index)
    frame.loc[~frame.first_reported_condition.isin(top), 'first_reported_condition'] = 'Other reported conditions'
    csv('Duration_Prediction_Error_Analysis', frame)
    rng = np.random.default_rng(531)
    rows = []
    for variable in ('phase','study_type','duration_band_days','planned_enrollment_band',
                     'retrospective_training_relative_pci_band','first_reported_condition'):
        for label, sample in frame.groupby(frame[variable].astype('string').fillna('Missing'), sort=True):
            err = sample.error_days.to_numpy()
            y = sample.actual_duration_days.to_numpy()
            n = len(err)
            spread = np.sum((y-y.mean())**2)
            ci = None
            if n >= 10:
                draws = np.abs(err[rng.integers(n, size=(600,n))]).mean(axis=1)
                ci = np.quantile(draws,[.025,.975]).tolist()
            rows.append({'subgroup_variable':variable,'subgroup':label,'n':n,'mae_days':np.abs(err).mean(),
                         'rmse_days':np.sqrt(np.mean(err**2)), 'median_absolute_error_days':np.median(np.abs(err)),
                         'signed_bias_days':err.mean(), 'r_squared':1-np.sum(err**2)/spread if spread else None,
                         'underpredicted_n':np.sum(err<0),'overpredicted_n':np.sum(err>0),
                         'mae_ci95_lower':ci[0] if ci else None,'mae_ci95_upper':ci[1] if ci else None,
                         'small_subgroup':n<30})
    csv('Duration_Subgroup_Analysis', rows)
    fig, ax = plt.subplots(figsize=(7.5,4.5), layout='constrained')
    ax.hexbin(frame.actual_duration_days, frame.error_days, gridsize=48, bins='log', mincnt=1, cmap='Blues')
    ax.axhline(0,color='black',lw=.7)
    ax.set(xlabel='Observed duration (days)', ylabel='Prediction minus observed (days)',
           title='Retrospective held-out duration errors')
    fig.savefig(TABLES/'Duration_Error_Distribution.png', dpi=170)
    plt.close(fig)


def risk():
    points = read('risk-results.json')['points']
    lock = read('risk-study-lock.json')
    totals = []
    for point in points:
        tp, fp, fn, tn = (point[name] for name in ('tp','fp','fn','tn'))
        specificity = tn / (tn + fp)
        sensitivity = point['sensitivity']
        totals.append({**point, 'accuracy_resolved':(tp+tn)/(tp+fp+fn+tn),'specificity_resolved':specificity,
                       'balanced_accuracy_resolved':(specificity+sensitivity)/2,
                       'f1_resolved':2*tp/(2*tp+fp+fn),
                       'observed_panel_hours_per_100':1.5*point['total_alerts_per_100_screened'],
                       'observed_staff_hours_per_100':7.5*point['total_alerts_per_100_screened']})
    csv('Independent_Cohort_Results', totals)
    csv('False_Alert_Workload_Analysis', [row for row in totals if row['kind']=='development_locked'])
    costs = []
    for point in points:
        for ratio in (1,5,10,20):
            costs.append({k:point.get(k) for k in ('cohort','name','cutoff','screened_per_week','spare_full_reviews_per_week')}
                         | {'relative_cost_per_missed_prolonged_assumed':ratio,
                            'expected_error_cost_per_100':point['projected_false_alerts_per_100']+
                            ratio*point['projected_misses_per_100'],
                            'expected_no_alert_cost_per_100':100*ratio*(266/8299)})
    csv('Decision_Cost_Analysis', costs)
    csv('Threshold_Analysis', [{'model':name,'cutoff':cutoff,**row,'partition':'development'}
                               for name, model in lock['development_metrics'].items()
                               for cutoff,row in model['thresholds'].items()])
    cohorts = pd.read_csv(OUT/'risk-cohort-scores.csv', dtype={'cohort':str})
    dev = pd.read_csv(OUT/'risk-development-scores.csv')
    comp = []
    for key, values in [('development',dev), *cohorts.groupby('cohort')]:
        resolved = values.dropna(subset=['actual'])
        for model in resolved.columns.difference(['nct_id','cohort','actual']):
            label, score = resolved.actual, resolved[model]
            if score.notna().all():
                comp.append({'partition':key,'model':model,'known_outcomes_n':len(label),'prolonged_n':int(label.sum()),
                             'auroc':roc_auc_score(label,score),'average_precision':average_precision_score(label,score),
                             'brier_raw_score':brier_score_loss(label,score)})
    csv('Risk_Model_Comparison',comp)
    candidates = ['released_design_task_selected','plain_structured_boosting','balanced_structured_boosting']
    fig, axs = plt.subplots(ncols=2, figsize=(9,4.2), layout='constrained')
    for model in candidates:
        ppv, recall, _ = precision_recall_curve(dev.actual,dev[model])
        label = model.replace('_',' ')
        axs[0].plot(recall,ppv,label=label)
        actual, scores = calibration_curve(dev.actual,dev[model],n_bins=8,strategy='quantile')
        axs[1].plot(scores,actual,marker='o',label=label)
    axs[0].axhline(dev.actual.mean(),color='grey',lw=.7,linestyle='--')
    axs[0].set(xlabel='Recall',ylabel='Precision',title='Development precision-recall')
    axs[0].legend(fontsize=7)
    axs[1].plot([0,1],[0,1],color='grey',lw=.7,linestyle='--')
    axs[1].set(xlabel='Mean raw score',ylabel='Observed event fraction',title='Development reliability')
    fig.savefig(TABLES/'Risk_Development_Curves.png',dpi=170)
    plt.close(fig)
    csv('Baseline_Only_Trial_Dataset', [
        {**{key:value for key,value in row.items() if key!='predictors'},**row['predictors']}
        for row in load_baseline(BASELINE).values()])
    csv('Independent_Temporal_Cohort', cohorts)
    orig = json.loads((EVIDENCE/'independent-results.json').read_text(encoding='utf-8'))
    csv('Cohort_Comparison',[{'cohort':name,**{key:value for key,value in row.items()
        if isinstance(value,(int,float,str))}} for name,row in orig['cohorts'].items()])


def pci():
    mapping = {'3ctn-ratings-cohort.csv':'3CTN_Complexity_Dataset.csv',
               'willigers-public-consensus-local.csv':'Willigers_Expert_Scores.csv',
               '3ctn-pci-verified-version.csv':'Verified_Protocol_Version_Matches.csv',
               '3ctn-pci-unverified-version.csv':'Unverified_Protocol_Version_Matches.csv'}
    for source, dest in mapping.items():
        shutil.copyfile(OUT/source,TABLES/dest)
    raw = pd.read_csv(OUT/'3ctn-pci-unverified-version.csv')
    fields = ['criteria_count','primary_outcomes','secondary_outcomes','number_of_arms','enrollment','text_complexity']
    csv('PCI_Component_Validation', [dict(anchor=anchor,component=field,n=len(frame),
        present=int(frame[field].notna().sum()),missing=int(frame[field].isna().sum()),
        available_points_mean=frame.available_points.mean(),mean_normalized_contribution=frame.loc[
            frame[field].notna(),'normalized_'+field].mean())
        for anchor,frame in raw.groupby('registry_anchor') for field in fields])
    results = read('3ctn-pci-results.json')
    rows = []
    for anchor, data in results['comparisons'].items():
        for mode in ('four','six'):
            stat = data[mode]
            for key,value in stat['ordinal_statistics'].items():
                rows.append({'anchor':anchor,'inputs':mode,'n':stat['n'],'metric':key,
                    'estimate':value['estimate'],'lower':value['bootstrap_95_ci'][0],'upper':value['bootstrap_95_ci'][1]})
            for key,value in stat['weight_sensitivity_rho_without_fitting'].items():
                rows.append({'anchor':anchor,'inputs':mode,'n':stat['n'],'metric':key,
                             'estimate':value,'lower':None,'upper':None})
    csv('PCI_Weight_Validation_Results',rows)


def main():
    TABLES.mkdir(exist_ok=True)
    duration()
    risk()
    pci()
    combined = []
    manifests = ('source-manifest.json','registry-protocol-source-manifest.json','supplied-evidence-manifest.json')
    if (ROOT/'aact-source-manifest.json').exists():
        manifests += ('aact-source-manifest.json',)
    for name in manifests:
        entries = json.loads((ROOT/name).read_text(encoding='utf-8'))
        for row in ([entries] if isinstance(entries, dict) else entries):
            combined.append({'manifest':name,**row})
            if row.get('file_path') and fingerprint(ROOT/row['file_path'])!=row['sha256']:
                raise ValueError(f'Download checksum mismatch in {row["file_path"]}')
    csv('Research_Source_Manifest',combined)
    validation = read('3ctn-pci-results.json')
    outcomes = read('risk-results.json')
    count = sum(point.get('meets_observed_capacity_and_research_sensitivity_target', False)
                for point in outcomes['points'])
    summary = {
        'matched_rating_records': validation['rated_rows_with_nct_and_distinct_label'],
        'exact_rated_revision_matches': validation['exact_rated_version_matches'],
        'cohort_scenario_passes': count,
        'cohort_scenario_evaluations': sum(point['kind']=='development_locked' for point in outcomes['points']),
        'indexes': [{ 'inputs': label, 'n': row['n'], **row['ordinal_statistics']['spearman_rho']}
                    for label, row in validation['comparisons']['period_begin'].items() if label in ('four', 'six')],
        'risk_cohorts': [
            {'year': point['cohort'], 'all_alerts_per_100': point['total_alerts_per_100_screened'],
             'known_misses': point['fn'], 'unresolved_outcomes': point['unresolved_outcomes']}
            for point in outcomes['points'] if point['kind']=='existing' and point['cutoff']==.47],
    }
    (PROJECT/'examples/v531/public-validation-summary.json').write_text(
        json.dumps(summary, indent=2, allow_nan=False)+'\n', encoding='utf-8')
    print(f'Wrote {len(list(TABLES.glob("*.csv")))} CSV files and verified source checksums.')


if __name__ == '__main__':
    main()
