"""Reconstruct trial-start inputs, freeze models and evaluate independent cohorts."""

import argparse
import hashlib
import json
import math
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean, median

from reviewer_evidence import day, fingerprint, operating_point, read_csv, score_rows


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0,str(ROOT))
NUMERIC = ('planned_enrollment', 'number_of_arms', 'primary_outcomes', 'secondary_outcomes', 'intervention_count')
CATEGORICAL = ('phase', 'design_allocation', 'design_masking', 'primary_purpose')
ARCHIVED_TEXT = ('title', 'brief_summary', 'detailed_description', 'eligibility_criteria',
                 'condition_text', 'intervention_types', 'sponsor_class')
ARCHIVED_NUMERIC = ('eligibility_line_count', 'eligibility_word_count', 'eligibility_char_count',
                    'reported_sites', 'reported_countries')
PREDICTORS = set(NUMERIC + ARCHIVED_NUMERIC + CATEGORICAL + ARCHIVED_TEXT + ('study_type',))
BASE_FIELDS = {'nct_id', 'prediction_date', 'source_version', 'public_posted_date', 'source_url', 'predictors'}
OUTCOME_FIELDS = {'nct_id', 'last_observed_date', 'outcome_available_date', 'event_observed'}


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')).hexdigest()


def trial_id(value):
    result = str(value).strip().upper()
    if not re.fullmatch(r'NCT\d{8}', result):
        raise ValueError('Use an NCT identifier with exactly eight digits.')
    return result


def unique_rows(rows):
    indexed = {}
    for row in rows:
        key = trial_id(row['nct_id'])
        if key in indexed:
            raise ValueError(f'Duplicate trial identifier: {key}.')
        indexed[key] = row
    return indexed


def feature_map(predictors):
    if not isinstance(predictors, dict) or not predictors.keys() <= PREDICTORS:
        raise ValueError('Only the documented baseline predictors are allowed.')
    for key in ARCHIVED_TEXT + ('study_type',):
        raw=predictors.get(key)
        if raw is not None and (not isinstance(raw,str) or len(raw)>100_000):
            raise ValueError(f'{key} must be text or null.')
    for key in ARCHIVED_NUMERIC:
        raw = predictors.get(key)
        if raw is not None and (type(raw) is not int or raw < 0):
            raise ValueError(f'{key} must be a nonnegative count or null.')
    values = {}
    for key in NUMERIC:
        raw = predictors.get(key)
        if raw is None:
            values[f'{key}_missing'] = 1.0
        elif type(raw) in (int, float) and math.isfinite(raw) and raw >= 0:
            values[key] = math.log1p(raw)
        else:
            raise ValueError(f'{key} must be a finite nonnegative number or null.')
    for key in CATEGORICAL:
        raw = predictors.get(key)
        if raw is None:
            values[key] = '__missing__'
        elif isinstance(raw, str) and raw.strip() and len(raw) <= 80:
            values[key] = raw.strip().upper()
        else:
            raise ValueError(f'{key} must be a short categorical value or null.')
    return values


def write_new(path, output):
    data = json.dumps(output, indent=2, allow_nan=False) + '\n'
    with path.open('x', encoding='utf-8') as file:
        file.write(data)


def reconstruct(index_path, archive_path):
    anchors = unique_rows(read_csv(index_path, {'nct_id', 'prediction_date'}))
    dates = {key:day(row['prediction_date']) for key,row in anchors.items()}
    selected = {}
    reasons = Counter()
    with archive_path.open(encoding='utf-8-sig') as file:
        for position, line in enumerate(file, 1):
            if not line.strip():
                continue
            snapshot = json.loads(line)
            fields = BASE_FIELDS - {'prediction_date'}
            if not isinstance(snapshot, dict) or set(snapshot)!=fields:
                raise ValueError(f'Archive line {position} does not match the snapshot schema.')
            key = trial_id(snapshot['nct_id'])
            if key not in dates:
                reasons['outside_index'] += 1
                continue
            posted = day(snapshot['public_posted_date'])
            if posted >= dates[key]:
                reasons['same_or_later_public_posting'] += 1
                continue
            if not isinstance(snapshot['source_version'],str) or not snapshot['source_version'].strip():
                raise ValueError(f'Missing source version for {key}.')
            if not re.fullmatch(rf'https://clinicaltrials\.gov/study/{key}(?:\?[^\s#]+)?',snapshot['source_url']):
                raise ValueError(f'Expected the official study URL for {key}.')
            feature_map(snapshot['predictors'])
            if not any(value is not None for value in snapshot['predictors'].values()):
                reasons['empty_versions'] += 1
            canonical={**snapshot,'nct_id':key}
            result = {**canonical,'prediction_date':str(dates[key]),'snapshot_sha256':digest(canonical)}
            old=selected.get(key)
            if old and old['public_posted_date']==result['public_posted_date'] and old!=result:
                raise ValueError(f'Ambiguous public posting date for {key}.')
            if not old or posted>day(old['public_posted_date']):
                selected[key]=result
    selected={key:row for key,row in selected.items() if any(value is not None for value in row['predictors'].values())}
    return {'kind':'trial_start_reconstruction','index_sha256':fingerprint(index_path),'archive_sha256':fingerprint(archive_path),
            'indexed_trials':len(anchors),'matched_trials':len(selected),'without_usable_snapshot':len(anchors)-len(selected),
            'excluded_versions':dict(reasons),'records':list(selected.values()),
            'source_requirement':'An independently verified public posting date is required. A submission date cannot establish availability.'}


def load_baseline(path):
    data=json.loads(path.read_text(encoding='utf-8'))
    if data.get('kind')!='trial_start_reconstruction':
        raise ValueError('Use the reconstruction output.')
    rows=unique_rows(data['records'])
    for key,row in rows.items():
        source={k:row[k] for k in BASE_FIELDS-{'prediction_date'}}
        if day(row['public_posted_date'])>=day(row['prediction_date']) or digest(source)!=row['snapshot_sha256']:
            raise ValueError(f'Broken baseline provenance for {key}.')
    return rows


def known_outcome(row, start, horizon):
    last=day(row['last_observed_date'])
    available=day(row['outcome_available_date'])
    if last<start or available<last or row['event_observed'] not in {'0','1'}:
        raise ValueError(f'Inconsistent outcome chronology for {row["nct_id"]}.')
    elapsed=(last-start).days
    if row['event_observed']=='1':
        if elapsed==0:
            raise ValueError('The completion-duration endpoint needs a positive duration.')
        return elapsed,int(elapsed>horizon),available
    return None,(1 if elapsed>horizon else None),available


def coefficients(model):
    return {'weights':model.coef_.ravel().tolist(),'intercept':float(model.intercept_.ravel()[0])}


def linear(model, row):
    return model['intercept']+sum(weight*value for weight,value in zip(model['weights'],row,strict=True))


def probability(logit):
    return 1/(1+math.exp(-max(-700,min(700,logit))))


def vector(names, predictors):
    values=feature_map(predictors)
    mapped={f'{key}={value}':1.0 for key,value in values.items() if isinstance(value,str)}
    mapped.update({key:value for key,value in values.items() if not isinstance(value,str)})
    return [mapped.get(name,0) for name in names]


def cutoff_for(scores,budget):
    if {label for label,_ in scores}!={0,1}:
        raise ValueError('The cutoff-selection cohort needs both risk classes.')
    candidates=[operating_point(scores,i/100) for i in range(101)]
    allowed=[row for row in candidates if row['false_alerts_per_100']<=budget and row['true_positive']>0]
    if not allowed:
        raise ValueError('No evaluated cutoff meets the documented budget with positive sensitivity.')
    return max(allowed,key=lambda row:(row['sensitivity'],row['precision'],-row['alerts_per_100'],row['cutoff']))


def fit(baseline_path, outcomes_path, calibration_from, selection_from, frozen_on, budget, rationale, horizon=1105):
    from sklearn.feature_extraction import DictVectorizer
    from sklearn.linear_model import LogisticRegression, Ridge

    if not calibration_from<selection_from<frozen_on or not 0<=budget<=100 or not rationale.strip() or horizon<1:
        raise ValueError('Supply ordered cutoffs, a false-alert budget, and its operational rationale.')
    records=load_baseline(baseline_path)
    outcomes=unique_rows(read_csv(outcomes_path,OUTCOME_FIELDS))
    train,calibration,selection=[],[],[]
    for key in sorted(records.keys() & outcomes.keys()):
        row=records[key]
        start=day(row['prediction_date'])
        days,label,available=known_outcome(outcomes[key],start,horizon)
        if start<calibration_from and available<calibration_from:
            train.append((row,days,label))
        elif calibration_from<=start<selection_from and available<selection_from:
            calibration.append((row,days,label))
        elif selection_from<=start<frozen_on and available<frozen_on:
            selection.append((row,days,label))
    duration=[(row,days) for row,days,_ in train if days is not None]
    risk=[(row,label) for row,_,label in train if label is not None]
    calib=[(row,label) for row,_,label in calibration if label is not None]
    select=[(row,label) for row,_,label in selection if label is not None]
    if len(duration)<2 or {label for _,label in risk}!={0,1} or {label for _,label in calib}!={0,1}:
        raise ValueError('Training and calibration need usable historical outcomes, including both risk classes.')
    encoder=DictVectorizer(sparse=False).fit([feature_map(row['predictors']) for row,_,_ in train])
    names=encoder.get_feature_names_out().tolist()
    def encoded(pairs):
        return [vector(names,row['predictors']) for row,_ in pairs]
    duration_model=Ridge(alpha=10).fit(encoded(duration),[days for _,days in duration])
    risk_model=LogisticRegression(max_iter=1000).fit(encoded(risk),[label for _,label in risk])
    logits=[[float(value)] for value in risk_model.decision_function(encoded(calib))]
    labels=[label for _,label in calib]
    calibration_model=LogisticRegression(max_iter=1000).fit(logits,labels)
    selection_logits=[[float(value)] for value in risk_model.decision_function(encoded(select))] if select else []
    scores=list(zip([label for _,label in select],calibration_model.predict_proba(selection_logits)[:,1].tolist(),strict=True)) if select else []
    cutoff=cutoff_for(scores,budget)
    return {'kind':'frozen_baseline_models','created_at':datetime.now(timezone.utc).isoformat(),
            'start_after':str(frozen_on),'calibration_from':str(calibration_from),
            'selection_from':str(selection_from),'horizon_days':horizon,
            'feature_names':names,'duration_model':coefficients(duration_model),'risk_model':coefficients(risk_model),
            'calibrator':coefficients(calibration_model),'training_median_days':float(median(days for _,days in duration)),
            'selected_operating_point':cutoff,'false_alert_budget_per_100':budget,'budget_rationale':rationale,
            'train_trials':len(train),'calibration_trials':len(calib),'cutoff_selection_trials':len(select),
            'development_ids':sorted(records.keys()),
            'baseline_sha256':fingerprint(baseline_path),'outcomes_sha256':fingerprint(outcomes_path),
            'selection_partition':'separate chronological development cohort','prediction_scope':'Trial-start structured research model candidates'}


RELEASED_DURATION=ROOT/'examples/registry-v5205/duration'
RELEASED_PHASE=ROOT/'examples/registry-v5205/phase'


def freeze_artifact_paths():
    return [(directory/name).relative_to(ROOT).as_posix()
            for directory, names in ((RELEASED_DURATION,('models.joblib','manifest.json')),
                                     (RELEASED_PHASE,('phase_models.joblib','phase_manifest.json')))
            for name in names]


def freeze_release(later_than,budget,rationale):
    if not 0<=budget<=100 or not rationale.strip():
        raise ValueError('Supply a false-alert budget and a documented operational rationale.')
    from types import SimpleNamespace

    saved=RELEASED_DURATION/'held_out_predictions.csv'
    model='design_task_selected'
    validation,scores=score_rows(SimpleNamespace(input=saved,model=model),'validation')
    endpoints={int(float(row['prolonged_threshold_days'])) for row in validation}
    if len(endpoints)!=1:
        raise ValueError('The released prolonged-duration endpoint is inconsistent.')
    duration_manifest=json.loads((RELEASED_DURATION/'manifest.json').read_text(encoding='utf-8'))
    phase_manifest=json.loads((RELEASED_PHASE/'phase_manifest.json').read_text(encoding='utf-8'))
    starts=[day(value[:10]) for manifest in (duration_manifest,phase_manifest)
            for role,split in manifest.get('splits',{}).items() if role!='test'
            for value in [split.get('start_date_max')] if isinstance(value,str)]
    if starts and later_than<max(starts):
        raise ValueError('The independent start boundary cannot precede the last development start.')
    return {'kind':'frozen_released_models','created_at':datetime.now(timezone.utc).isoformat(),
            'start_after':str(later_than),'horizon_days':next(iter(endpoints)),
            'duration_branch':model,'training_median_days':float(duration_manifest['duration_baseline_median_days'])
                if 'duration_baseline_median_days' in duration_manifest else None,
            'development_ids':[row['nct_id'] for row in validation],
            'artifact_sha256':{path:fingerprint(ROOT/path) for path in freeze_artifact_paths()},
            'selected_operating_point':cutoff_for(scores,budget),'false_alert_budget_per_100':budget,
            'budget_rationale':rationale,'selection_partition':'published development predictions',
            'risk_score_type':'raw uncalibrated','selection_source_sha256':fingerprint(saved)}


def released_predictions(lock,row):
    from src.clinical_trial_intelligence.research import predict_trial
    from src.clinical_trial_intelligence.phase_model import predict_phase

    features={**row['predictors'],'nct_id':row['nct_id']}
    result=predict_trial(features,RELEASED_DURATION,lock['duration_branch'])
    phase=predict_phase({**features,'phase':None},RELEASED_PHASE)
    if result['status']!='available' or phase['status']!='available':
        raise ValueError(f'The released artifacts could not score {row["nct_id"]}.')
    return float(result['duration_days']),float(result['raw_probability']),phase['predicted_phase']


def packaged_registry():
    from gzip import open as gzip_open

    registry=ROOT/'data/registry-v5205'
    metadata=json.loads((registry/'metadata.json').read_text(encoding='utf-8'))
    pages=metadata['pages']
    if len(pages)!=102:
        raise ValueError('The full frozen source exposure inventory is required.')
    for entry in pages:
        if not re.fullmatch(r'raw/page-\d{6}\.json\.gz',entry['file']):
            raise ValueError('Unexpected file in the frozen registry inventory.')
        path=registry/entry['file']
        if fingerprint(path)!=entry['gzip_sha256']:
            raise ValueError(f'Frozen source checksum mismatch for {path.name}.')
        with gzip_open(path,'rt',encoding='utf-8') as file:
            for study in json.load(file)['studies']:
                yield study['protocolSection']


def packaged_exposure():
    """Exclude the entire public acquisition, plus older inspected IDs."""
    prior=ROOT/'data/registry-v5205-training/historical_exposed_ids.csv'
    exposed={trial_id(row['nct_id']) for row in read_csv(prior, {'nct_id'})}
    return exposed|{trial_id(section['identificationModule']['nctId']) for section in packaged_registry()}


def posting_screen():
    """Describe a necessary availability condition on the released registry."""
    rows={}
    for section in packaged_registry():
        key=trial_id(section['identificationModule']['nctId'])
        status=section.get('statusModule',{})
        start=status.get('startDateStruct',{}).get('date')
        posted=status.get('studyFirstPostDateStruct',{}).get('date')
        try:
            start,posted=day(start),day(posted)
            label='prior_public_posting' if posted<start else 'same_day' if posted==start else 'posted_after_start'
        except ValueError:
            label='day_precision_unavailable'
        if key in rows and rows[key]!=label:
            raise ValueError(f'Conflicting posting chronology for {key}.')
        rows[key]=label
    return {'kind':'posting_date_screen','source_records':len(rows),'counts':dict(Counter(rows.values())),
            'metadata_sha256':fingerprint(ROOT/'data/registry-v5205/metadata.json'),
            'interpretation':'First public posting is a record-level date. Prior posting does not recover the contents of any historical registry version.'}


def evaluate(lock_path, lock_sha256, baseline_path, outcomes_path, exposure_path):
    from sklearn.metrics import accuracy_score, average_precision_score, brier_score_loss, f1_score, roc_auc_score

    if fingerprint(lock_path)!=lock_sha256.lower():
        raise ValueError('The frozen model file does not match the recorded checksum.')
    lock=json.loads(lock_path.read_text(encoding='utf-8'))
    released=lock.get('kind')=='frozen_released_models'
    if not released and lock.get('kind')!='frozen_baseline_models':
        raise ValueError('Provide a frozen model file.')
    if released:
        expected=freeze_artifact_paths()
        if lock['artifact_sha256']!={path:fingerprint(ROOT/path) for path in expected}:
            raise ValueError('Released artifacts differ from the frozen checksums.')
    rows=load_baseline(baseline_path)
    outcomes=unique_rows(read_csv(outcomes_path,OUTCOME_FIELDS|{'cohort'}))
    exposure=packaged_exposure()|set(lock['development_ids'])
    exposure.update(trial_id(row['nct_id']) for row in read_csv(exposure_path,{'nct_id'},allow_empty=True))
    boundary=day(lock['start_after'])
    groups=defaultdict(lambda: {'risk':[],'phase':[],'errors':[],'baseline_errors':[],'trials':0,'insufficient_follow_up':0})
    excluded=Counter()
    for key,row in outcomes.items():
        if key in exposure:
            excluded['previously_exposed']+=1
        elif key not in rows:
            excluded['no_verified_baseline']+=1
        elif day(rows[key]['prediction_date'])<=boundary:
            excluded['start_outside_declared_window']+=1
        else:
            baseline=rows[key]
            cohort=row['cohort'].strip()
            if not cohort:
                raise ValueError('Each independent trial needs a cohort label.')
            days,label,_=known_outcome(row,day(baseline['prediction_date']),lock['horizon_days'])
            if released:
                estimate,score,phase=released_predictions(lock,baseline)
            else:
                values=vector(lock['feature_names'],baseline['predictors'])
                estimate=max(0,linear(lock['duration_model'],values))
                score=probability(linear(lock['calibrator'],[linear(lock['risk_model'],values)]))
                phase=None
            group=groups[cohort]
            group['trials']+=1
            if days is not None:
                group['errors'].append(estimate-days)
                if lock['training_median_days'] is not None:
                    group['baseline_errors'].append(lock['training_median_days']-days)
            if label is None:
                group['insufficient_follow_up']+=1
            else:
                group['risk'].append((label,score))
            if phase and row.get('recorded_phase'):
                from src.clinical_trial_intelligence.phase_model import normalize_phase
                truth=normalize_phase(row['recorded_phase'])
                if truth:
                    group['phase'].append((truth,phase))
    reports={}
    for label,group in groups.items():
        risks=group.pop('risk')
        phases=group.pop('phase')
        errors=group.pop('errors')
        baseline_errors=group.pop('baseline_errors')
        actual,scores=map(list,zip(*risks)) if risks else ([],[])
        operating=operating_point(risks,lock['selected_operating_point']['cutoff']) if risks else None
        group.update({'duration_n':len(errors),'mae_days':mean(map(abs,errors)) if errors else None,
                      'median_baseline_mae_days':mean(map(abs,baseline_errors)) if baseline_errors else None,
                      'rmse_days':math.sqrt(mean(e*e for e in errors)) if errors else None,'risk_n':len(risks),
                      'risk_auroc':roc_auc_score(actual,scores) if len(set(actual))==2 else None,
                      'risk_average_precision':average_precision_score(actual,scores) if len(set(actual))==2 else None,
                      'risk_brier':brier_score_loss(actual,scores,pos_label=1) if risks else None,
                      'risk_operating_point':operating,
                      'risk_false_alert_budget_met':operating['false_alerts_per_100']<=lock['false_alert_budget_per_100'] if operating else None})
        if phases:
            truth,predicted=zip(*phases,strict=True)
            group['phase']={'n':len(phases),'accuracy':accuracy_score(truth,predicted),
                            'macro_f1':f1_score(truth,predicted,average='macro',zero_division=0)}
        reports[label]=group
    return {'kind':'independent_evaluation','status':'results_available' if any(r['duration_n'] or r['risk_n'] or r.get('phase') for r in reports.values()) else 'insufficient_eligible_outcomes',
            'roles':'No fitting, calibration or cutoff changes during evaluation. Confirm the data collection and freeze externally.',
            'lock_sha256':lock_sha256.lower(),'baseline_sha256':fingerprint(baseline_path),'outcomes_sha256':fingerprint(outcomes_path),
            'additional_exposure_sha256':fingerprint(exposure_path),'excluded_trials':dict(excluded),'cohorts':reports}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    commands=parser.add_subparsers(dest='command',required=True)
    build=commands.add_parser('reconstruct')
    freeze=commands.add_parser('fit')
    audit=commands.add_parser('evaluate')
    release=commands.add_parser('freeze-release')
    screen=commands.add_parser('posting-screen')
    screen.add_argument('--output',type=Path,required=True)
    for sub,fields in [(build,('index','snapshots')), (freeze,('baseline','outcomes')), (audit,('lock','baseline','outcomes','exposed'))]:
        for field in fields:
            sub.add_argument('--'+field,type=Path,required=True)
        sub.add_argument('--output',type=Path,required=True)
    freeze.add_argument('--calibration-from',type=day,required=True)
    freeze.add_argument('--selection-from',type=day,required=True)
    freeze.add_argument('--frozen-on',type=day,required=True)
    freeze.add_argument('--budget',type=float,required=True)
    freeze.add_argument('--rationale',required=True)
    release.add_argument('--later-than',type=day,required=True)
    release.add_argument('--budget',type=float,required=True)
    release.add_argument('--rationale',required=True)
    release.add_argument('--output',type=Path,required=True)
    audit.add_argument('--lock-sha256',required=True)
    args=parser.parse_args()
    try:
        if args.command=='reconstruct':
            result=reconstruct(args.index,args.snapshots)
        elif args.command=='fit':
            result=fit(args.baseline,args.outcomes,args.calibration_from,args.selection_from,args.frozen_on,args.budget,args.rationale)
        elif args.command=='freeze-release':
            result=freeze_release(args.later_than,args.budget,args.rationale)
        elif args.command=='posting-screen':
            result=posting_screen()
        else:
            result=evaluate(args.lock,args.lock_sha256,args.baseline,args.outcomes,args.exposed)
        write_new(args.output,result)
        print(f'{args.output.name} SHA-256 {fingerprint(args.output)}')
    except (OSError,ValueError,KeyError,TypeError) as error:
        parser.error(str(error))


if __name__=='__main__':
    main()
