"""Freeze capacity policies on development data, replay them, or import measured workflow data."""

import argparse
from fractions import Fraction
from datetime import date
import json
import math
from pathlib import Path
import sys

import joblib
import numpy as np
import pandas as pd
import pyarrow
from sklearn.compose import ColumnTransformer
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from threadpoolctl import threadpool_limits

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
sys.path[:0] = [str(PROJECT / 'scripts'), str(PROJECT)]
from archive_review import archive_predictors, public_date, selected_versions
from review_workload import rate_interval
from reviewer_evidence import fingerprint
from validation_v531 import load_baseline

SCENARIOS = [(volume, slots) for volume in (10, 25, 50) for slots in (0.5, 1, 2)]
TARGET = 0.50
HORIZON = 1105
TEXT = ('title', 'brief_summary', 'eligibility_criteria')
NUM = ('planned_enrollment','number_of_arms','primary_outcomes','secondary_outcomes','intervention_count',
       'eligibility_line_count','eligibility_word_count')
CAT = ('phase','study_type','design_allocation','design_masking','primary_purpose','sponsor_class')
OLD = ('released_design_task_selected', 'plain_structured_boosting', 'balanced_structured_boosting')


def frame_features(records):
    frame = pd.DataFrame(list(records))
    result = frame.reindex(columns=NUM+CAT).copy()
    for key in CAT:
        result[key] = result[key].fillna('Unknown')
    result['text'] = frame.reindex(columns=TEXT).fillna('').agg(' '.join, axis=1)
    return result


def prepare_inputs(archive, output):
    """Use only the study's original eligible training and development IDs."""
    pyarrow.set_cpu_count(2)
    pyarrow.set_io_thread_count(2)
    root = PROJECT / 'data/registry-v5205-training'
    split = pd.read_csv(root/'duration_partitions.csv', parse_dates=['start_date'])
    split = split[split.split.isin(['train','validation'])].set_index('nct_id')
    anchors = {key: value.date() for key, value in split.start_date.items()}
    versions = selected_versions(archive, anchors, confirm_start=True)
    columns = ['nct_id','completion_date']
    durations = pd.concat([pd.read_parquet(part, columns=columns)
                           for part in sorted((root/'shards').glob('*.parquet'))]).set_index('nct_id')
    if not durations.index.is_unique or not split.index.is_unique:
        raise ValueError('Duplicate development NCT IDs.')
    with output.open('w', encoding='utf-8') as file:
        for key, features in archive_predictors(archive, versions, include_locations=False):
            begin = anchors[key]
            complete = pd.Timestamp(durations.at[key, 'completion_date']).date()
            assert public_date(versions[key]) < begin
            record = {'nct_id': key, 'split': split.at[key,'split'], 'start_date': str(begin),
                      'baseline_posting_date': str(public_date(versions[key])),
                      'archive_nct_version': versions[key]['nct_version'],
                      'actual': int((complete-begin).days>HORIZON), 'features': features}
            file.write(json.dumps(record, allow_nan=False) + '\n')


def fit_model(training, actual, text=True, weight=None, sample_weight=None):
    parts = [
        ('numbers',make_pipeline(SimpleImputer(strategy='median',add_indicator=True),StandardScaler()),list(NUM)),
        ('categories',OneHotEncoder(handle_unknown='ignore',min_frequency=4),list(CAT)),
    ]
    if text:
        parts.append(('text',TfidfVectorizer(ngram_range=(1,2),min_df=3,max_features=14000,
                                          strip_accents='unicode',sublinear_tf=True),'text'))
    model = make_pipeline(ColumnTransformer(parts),
                          LogisticRegression(C=0.6,class_weight=weight,solver='liblinear',max_iter=500,random_state=531))
    kwargs = {'logisticregression__sample_weight':sample_weight} if sample_weight is not None else {}
    return model.fit(training, actual, **kwargs)


def capacity(staff_hours, staff_minutes_per_case, screens, participants=1):
    values = (staff_hours, staff_minutes_per_case, screens, participants)
    if not all(math.isfinite(float(value)) for value in values):
        raise ValueError('Capacity inputs must be finite.')
    if (staff_hours < 0 or staff_minutes_per_case <= 0 or screens <= 0 or participants < 1
            or not float(screens).is_integer() or not float(participants).is_integer()):
        raise ValueError('Provide nonnegative staff hours and positive review time, screen volume, and staff count.')
    person_minutes = staff_minutes_per_case * participants
    cases = min(screens, math.floor(60 * staff_hours / person_minutes))
    return {'available_staff_hours':staff_hours,'person_minutes_per_review':person_minutes,
            'screens':screens,'whole_reviews':cases,'total_alerts_cap_per_100':100*cases/screens}


def score_models(frame, models):
    predictors = frame_features(frame.features)
    for name, model in models.items():
        frame[name] = model.predict_proba(predictors)[:,1]
    frame['ensemble'] = (frame['released_design_task_selected'] + frame['baseline_multimodal_balanced'])/2
    return frame


def ordering(frame, volume, slots, name, mode, calibrator=None, cost=None):
    """Replay arrival-ordered batches with predetermined review slots and stable ranking ties."""
    frame = frame.sort_values(['start_date','nct_id'],kind='stable').reset_index(drop=True)
    selected = np.zeros(len(frame),dtype=bool)
    capacity_total = 0
    probability_scores = frame[name].to_numpy()
    if calibrator:
        slope, intercept = calibrator
        logits = np.log(np.clip(probability_scores, 1e-8,1-1e-8)/(1-np.clip(probability_scores,1e-8,1-1e-8)))
        probability_scores = 1/(1+np.exp(-np.clip(slope*logits+intercept,-60,60)))
    carried = Fraction(0)
    for begin in range(0,len(frame),volume):
        size = min(len(frame)-begin,volume)
        carried += Fraction(str(slots))*size/volume
        allowed = int(carried)
        carried -= allowed
        capacity_total += allowed
        if not allowed:
            continue
        indices = np.arange(begin,begin+size)
        if mode == 'two_stage':
            screen = frame['baseline_structured'].to_numpy()[indices]
            indices = indices[np.argsort(-screen,kind='stable')[:min(size,3*allowed)]]
        if mode == 'cost':
            indices = indices[probability_scores[indices] >= 1/(1+cost)]
        indices = indices[np.argsort(-probability_scores[indices],kind='stable')[:allowed]]
        selected[indices] = True
    return frame, selected, capacity_total, probability_scores


def interval(events, n, scale=1):
    bounds=rate_interval(events,n)
    return [scale*x for x in bounds] if bounds else [None,None]


def summarize(frame, chosen, capacity_total, probabilities):
    actual = frame.actual.to_numpy(float)
    n, positives, known = len(frame), int(np.sum(actual==1)), np.isfinite(actual)
    tp,fp,fn,uncertain = (int(mask.sum()) for mask in (chosen&(actual==1),chosen&(actual==0),
                                      ~chosen&(actual==1),chosen&~known))
    alerts = int(chosen.sum())
    sensitivity = tp/positives if positives else None
    precision = tp/(tp+fp) if tp+fp else None
    labels = np.unique(actual[known])
    return {'screened':n,'resolved':int(known.sum()),'positive_outcomes':positives,'confirmed_negatives':int((actual==0).sum()),
            'true_positive':tp,'confirmed_false_alerts':fp,'missed_prolonged':fn,'unresolved_alerts':uncertain,
            'alerts':alerts,'capacity_slots':capacity_total,'sensitivity':sensitivity,
            'sensitivity_ci95':interval(tp,positives),'precision_resolved':precision,
            'precision_resolved_ci95':interval(tp,tp+fp),
            'precision_all_alerts_bounds':[tp/alerts,(tp+uncertain)/alerts] if alerts else [None,None],
            'false_alerts_per_100_bounds':[100*fp/n,100*(fp+uncertain)/n],
            'false_alerts_per_100_wilson_envelope':[interval(fp,n,100)[0],interval(fp+uncertain,n,100)[1]],
            'missed_prolonged_per_100_ci95':interval(fn,n,100),'all_alerts_per_100':100*alerts/n,
            'all_alerts_per_100_ci95':interval(alerts,n,100),'panel_hours':1.5*alerts,
            'staff_hours_assuming_five_attendees':7.5*alerts,
            'average_precision_resolved':float(average_precision_score(actual[known],probabilities[known])) if len(labels)==2 else None,
            'brier_resolved':float(brier_score_loss(actual[known],probabilities[known])) if len(labels)==2 else None,
            'oracle_max_sensitivity':min(1,capacity_total/positives) if positives and capacity_total is not None else None,
            'meets_both_targets': bool(capacity_total is not None and alerts<=capacity_total and sensitivity is not None and sensitivity>=TARGET)}


def calibrate(values, actual):
    values=np.clip(values,1e-8,1-1e-8)
    fit=LogisticRegression(C=1,solver='lbfgs').fit(np.log(values/(1-values)).reshape(-1,1),actual)
    return [float(fit.coef_[0,0]),float(fit.intercept_[0])]


def lock(workspace, output):
    dev_file = workspace/'risk-development-scores.csv'
    original = pd.read_csv(dev_file)[['nct_id','actual',*OLD]]
    archive_input = output/'Historical_Training_Development.jsonl'
    source = pd.read_json(archive_input,lines=True,dtype={'nct_id':str},convert_dates=False)
    if (output/'Risk_Capacity_Lock.json').exists():
        raise FileExistsError('Use a new analysis directory for a new policy.')
    training = source[source.split.eq('train')]
    validation = source[source.split.eq('validation')].merge(original,on='nct_id',suffixes=('_archive',''),validate='one_to_one')
    if not validation.actual.eq(validation.actual_archive).all():
        raise ValueError('Archived and original development labels differ.')
    validation.sort_values(['start_date','nct_id'],inplace=True)
    # The outcome-availability screen removed all prolonged outcomes from
    # April 2019 onward. Split at earlier calendar-quarter boundaries so
    # every development stage contains both outcomes.
    training_end = '2018-10-01'
    boundary = '2019-01-01'
    legacy_training_n, legacy_training_events = len(training),int(training.actual.sum())
    # The older archive-reconstructed training subset has no positives. Use the
    # earliest development segment for fitting and hold back two later segments.
    training = pd.concat([training,validation[validation.start_date.lt(training_end)][training.columns]])
    validation = validation[validation.start_date.ge(training_end)].copy()
    matrix, labels = frame_features(training.features), training.actual.to_numpy()
    with threadpool_limits(limits=2):
        models = {'baseline_structured':fit_model(matrix,labels,text=False,weight='balanced'),
                  'baseline_multimodal':fit_model(matrix,labels),
                  'baseline_multimodal_balanced':fit_model(matrix,labels,weight='balanced')}
        probabilities = models['baseline_multimodal'].predict_proba(matrix)[:,1]
        hard = (labels==0)&(probabilities>=np.quantile(probabilities[labels==0],.90))
        weights = np.where(labels==1,8.0,np.where(hard,2.0,1.0))
        models['baseline_multimodal_cost_sensitive'] = fit_model(matrix,labels,sample_weight=weights)
        validation=score_models(validation,models)
    names = [*OLD,*models,'ensemble']
    earlier,later = validation[validation.start_date.lt(boundary)],validation[validation.start_date.ge(boundary)]
    if earlier.actual.nunique()!=2 or later.actual.nunique()!=2:
        raise ValueError('Separate calibration and development selection require both outcomes.')
    calibrated = {name:calibrate(earlier[name].to_numpy(),earlier.actual.to_numpy()) for name in names}
    rows,chosen = [],[]
    model_rows=[]
    for name in names:
        raw=later[name].to_numpy()
        slope,intercept=calibrated[name]
        adj=1/(1+np.exp(-np.clip(slope*np.log(np.clip(raw,1e-8,1-1e-8)/(1-np.clip(raw,1e-8,1-1e-8)))+intercept,-60,60)))
        model_rows.append({'model':name,'n':len(later),'average_precision_raw':average_precision_score(later.actual,raw),
                           'brier_raw':brier_score_loss(later.actual,raw),'brier_platt':brier_score_loss(later.actual,adj)})
    for volume, slots in SCENARIOS:
        options=[]
        for name in names:
            methods=[('top_k',None),('two_stage',None)]+[('cost',k) for k in (1,5,10,20)]
            for mode,cost in methods:
                cal=calibrated[name] if cost is not None else None
                ranked, mask, maximum, scores=ordering(later,volume,slots,name,mode,cal,cost)
                config={'volume':volume,'slots':slots,'model':name,'mode':mode,'cost':cost,'calibrator':cal}
                item={**config,**summarize(ranked,mask,maximum,scores)}
                rows.append(item)
                options.append((item,config))
        best=max(options,key=lambda row:(row[0]['true_positive'],-row[0]['alerts'],row[0]['average_precision_resolved']))
        chosen.append(best[1])
    artifact=output/'Baseline_Ranking_Models.joblib'
    joblib.dump(models,artifact)
    pd.DataFrame(rows).to_csv(output/'Risk_Operating_Point_Comparison.csv',index=False)
    pd.DataFrame(model_rows).to_csv(output/'Risk_Development_Calibration.csv',index=False)
    negatives=training.loc[hard,['nct_id','start_date']].copy()
    negatives['in_sample_score']=probabilities[hard]
    negatives.to_csv(output/'Development_Hard_Negatives.csv',index=False)
    info={'development_source_sha256':fingerprint(dev_file),'baseline_training_source_sha256':fingerprint(archive_input),
          'model_sha256':fingerprint(artifact),'chronological_calibration_end_exclusive':str(boundary),
          'chronological_training_end_exclusive':str(training_end),
          'archived_original_training_n':legacy_training_n,'archived_original_training_positives':legacy_training_events,
          'training_n':len(training),'training_positives':int(training.actual.sum()),'calibration_n':len(earlier),
          'calibration_positives':int(earlier.actual.sum()),'development_selection_n':len(later),
          'development_selection_positives':int(later.actual.sum()),'minimum_sensitivity':TARGET,'policies':chosen}
    policy=output/'Risk_Capacity_Lock.json'
    if policy.exists():
        raise FileExistsError('Use a new analysis directory for a new policy.')
    policy.write_text(json.dumps(info,indent=2,allow_nan=False)+'\n',encoding='utf-8')
    print(f'Locked {len(chosen)} policies. SHA-256 {fingerprint(policy)}')


def evaluate(workspace, baseline, output, expected):
    policy=output/'Risk_Capacity_Lock.json'
    if fingerprint(policy)!=expected:
        raise ValueError('The recorded policy checksum differs.')
    lock_data=json.loads(policy.read_text(encoding='utf-8'))
    path=output/'Baseline_Ranking_Models.joblib'
    if fingerprint(path)!=lock_data['model_sha256']:
        raise ValueError('The frozen model file differs.')
    scores=pd.read_csv(workspace/'risk-cohort-scores.csv',dtype={'cohort':str})
    records=pd.DataFrame([{'nct_id':r['nct_id'],'start_date':r['prediction_date'],'features':r['predictors']}
                          for r in load_baseline(baseline).values()])
    frame=scores.merge(records,on='nct_id',validate='one_to_one')
    if len(frame)!=len(scores) or set(frame.cohort)!={'2022','2023'}:
        raise ValueError('Unexpected archived replay cohorts.')
    frame=score_models(frame,joblib.load(path))
    rows=[]
    for year,subset in frame.groupby('cohort'):
        for setting in lock_data['policies']:
            ranked,chosen,cap,probabilities=ordering(subset,setting['volume'],setting['slots'],setting['model'],
                                                     setting['mode'],setting['calibrator'],setting['cost'])
            rows.append({'cohort':year,**setting,**summarize(ranked,chosen,cap,probabilities)})
    pd.DataFrame(rows).to_csv(output/'Capacity_Constrained_Ranking_Results.csv',index=False)
    (output/'Risk_Capacity_Results.json').write_text(json.dumps({'policy_sha256':expected,
        'baseline_sha256':fingerprint(baseline),'cohort_scores_sha256':fingerprint(workspace/'risk-cohort-scores.csv'),
        'design':'locked retrospective replay on previously evaluated calendar cohorts','results':rows},
        indent=2,allow_nan=False)+'\n',encoding='utf-8')
    print(f'Evaluated {len(rows)} cohort/scenario pairs. {sum(row["meets_both_targets"] for row in rows)} passed both targets.')


def import_measurements(capacity_file, actions_file, output):
    staff=pd.read_csv(capacity_file)
    actions=pd.read_csv(actions_file)
    if staff.empty or actions.empty:
        raise ValueError('Measured capacity and actionability rows are required.')
    for frame,fields in ((staff,('site_id','week_of','measurement_method')),
                         (actions,('site_id','assignment_id','reviewer_id','reviewed_on','review_mode'))):
        if any(frame[column].isna().any() or frame[column].astype(str).str.strip().eq('').any() for column in fields):
            raise ValueError('Each observation must have its site, identifier, date and measurement source or reviewer.')
    for value in [*staff.week_of,*actions.reviewed_on]:
        date.fromisoformat(str(value))
    if staff.duplicated(['site_id','week_of']).any():
        raise ValueError('Use one capacity row per site and week.')
    if actions.duplicated(['site_id','assignment_id','review_mode']).any() or not set(actions.review_mode)<={'standard','ai_assisted'}:
        raise ValueError('Use one valid mode per site/assignment.')
    if (not actions.actionable.isin([0,1]).all() or not actions.unnecessary_alert.isin([0,1]).all()
            or not np.isfinite(actions.total_person_minutes).all() or (actions.total_person_minutes<=0).any()):
        raise ValueError('Record actual review minutes and binary adjudicated actionability outcomes.')
    observed=[]
    for row in staff.itertuples(index=False):
        metrics=capacity(row.available_staff_hours,row.minutes_per_review,row.incoming_trials,row.attendees)
        observed.append({'site_id':row.site_id,'week_of':row.week_of,**metrics})
    summary=actions.groupby('review_mode').agg(n=('assignment_id','size'),median_minutes=('total_person_minutes','median'),
                          actionable=('actionable','sum'),unnecessary_alerts=('unnecessary_alert','sum')).reset_index()
    paired=actions.pivot(index=['site_id','assignment_id'],columns='review_mode',values='total_person_minutes').dropna()
    if {'standard','ai_assisted'}<=set(paired.columns):
        deltas=paired.ai_assisted-paired.standard
        paired_data={'pairs':len(deltas),'median_minutes_difference':float(deltas.median()) if len(deltas) else None}
        difference=actions.pivot(index=['site_id','assignment_id'],columns='review_mode',values='actionable').dropna()
        paired_data['actionability_difference_ai_minus_standard']=float((difference.ai_assisted-difference.standard).mean()) if len(difference) else None
    else:
        paired_data={'pairs':0,'median_minutes_difference':None}
    out={'capacity':observed,'review_modes':summary.to_dict('records'),'paired':paired_data,
         'capacity_sha256':fingerprint(capacity_file),'actionability_sha256':fingerprint(actions_file),
         'interpretation':'Descriptive time and actionability comparisons. Assignment method and reviewer effects remain essential for causal interpretation.'}
    output.write_text(json.dumps(out,indent=2,allow_nan=False)+'\n',encoding='utf-8')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    commands=parser.add_subparsers(dest='command',required=True)
    a=commands.add_parser('prepare'); a.add_argument('archive',type=Path); a.add_argument('output',type=Path)
    a=commands.add_parser('lock'); a.add_argument('previous_results',type=Path); a.add_argument('output',type=Path)
    a=commands.add_parser('evaluate'); a.add_argument('previous_results',type=Path); a.add_argument('baseline',type=Path)
    a.add_argument('output',type=Path); a.add_argument('--lock-sha256',required=True)
    a=commands.add_parser('import-measured'); a.add_argument('capacity',type=Path)
    a.add_argument('actionability',type=Path); a.add_argument('output',type=Path)
    args=parser.parse_args()
    if args.command=='prepare': prepare_inputs(args.archive,args.output)
    elif args.command=='lock': lock(args.previous_results,args.output)
    elif args.command=='evaluate': evaluate(args.previous_results,args.baseline,args.output,args.lock_sha256)
    else: import_measurements(args.capacity,args.actionability,args.output)


if __name__=='__main__':
    main()
