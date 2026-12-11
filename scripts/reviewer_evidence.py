"""Reproduce released results and check prerequisites for ICAAIC-198 experiments."""
import argparse
import csv
import hashlib
import json
import math
import re
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from statistics import mean


def read_csv(path, required, *, allow_empty=False):
    with path.open(encoding='utf-8-sig', newline='') as file:
        reader = csv.DictReader(file)
        if not required.issubset(reader.fieldnames or []):
            raise ValueError(f'{path.name} requires columns: {", ".join(sorted(required))}')
        rows = list(reader)
    if not rows and not allow_empty:
        raise ValueError(f'{path.name} is empty.')
    return rows


def fingerprint(path):
    with path.open('rb') as file:
        return hashlib.file_digest(file, 'sha256').hexdigest()


def day(value):
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value or ''):
        raise ValueError('Expected an exact ISO date.')
    return date.fromisoformat(value)


def historical(args):
    fields = set(args.field)
    rows = read_csv(args.input, {'nct_id', 'prediction_date', 'field', 'posted_date', 'snapshot_id', 'snapshot_sha256', 'value'})
    results = Counter()
    candidates = defaultdict(dict)
    boundaries = {}
    trials = set()
    for row in rows:
        identifier = row['nct_id'].strip().upper()
        if not re.fullmatch(r'NCT\d{8}', identifier):
            raise ValueError('Historical data requires a registry NCT identifier.')
        field = row['field']
        if field not in fields:
            continue
        trials.add(identifier)
        try:
            prediction_date, posted = day(row['prediction_date']), day(row['posted_date'])
        except ValueError:
            results['missing_or_invalid_dates'] += 1
            continue
        if identifier in boundaries and boundaries[identifier] != prediction_date:
            raise ValueError(f'Conflicting prediction dates for {identifier}.')
        boundaries[identifier] = prediction_date
        if not re.fullmatch(r'[0-9a-fA-F]{64}', row['snapshot_sha256']) or not row['snapshot_id'].strip():
            results['missing_source_version'] += 1
            continue
        if posted == prediction_date:
            results['same_day_order_unverified'] += 1
            continue
        if posted > prediction_date:
            results['posted_after_prediction'] += 1
            continue
        version = (posted, row['snapshot_id'], row['snapshot_sha256'])
        previous = candidates[identifier].get(field)
        if previous and previous[0][0] == posted and previous != (version,row['value']):
            raise ValueError(f'Ambiguous posting date for {identifier} and {field}. Supply one verified version.')
        if not previous or posted > previous[0][0]:
            candidates[identifier][field] = (version,row['value'])
    counts = {field:sum(bool(items.get(field) and items[field][1].strip()) for items in candidates.values()) for field in sorted(fields)}
    return {'status':'provenance_audit', 'trials':len(trials), 'input_rows':len(rows), 'reported_fields':counts,
            'reasons':dict(results), 'complete_trials':sum(all(field in items and items[field][1].strip() for field in fields) for items in candidates.values()),
            'input_sha256':fingerprint(args.input), 'note':'Checks supplied dates and source identifiers. Verify the raw versions and hashes independently before fitting.'}


def holdout(args):
    prior = {row['nct_id'].strip().upper() for row in read_csv(args.exposed, {'nct_id'})}
    rows = read_csv(args.input, {'nct_id', 'start_date', 'last_observed_date', 'event_observed'})
    boundary = day(args.after)
    seen = set()
    counts = Counter()
    for row in rows:
        identifier = row['nct_id'].strip().upper()
        if not identifier or identifier in seen:
            raise ValueError('The proposed cohort needs one row per nonblank trial ID.')
        seen.add(identifier)
        start, observed = day(row['start_date']), day(row['last_observed_date'])
        if observed < start or row['event_observed'] not in {'0','1'}:
            raise ValueError(f'Invalid outcome follow-up for {identifier}.')
        if identifier in prior:
            counts['previously_exposed'] += 1
        elif start <= boundary:
            counts['not_later'] += 1
        else:
            elapsed = (observed-start).days
            if row['event_observed']=='1':
                counts['prolonged' if elapsed>args.horizon else 'completed_by_horizon'] += 1
            else:
                counts['prolonged' if elapsed>args.horizon else 'insufficient_follow_up'] += 1
    return {'status':'cohort_eligibility_audit', 'candidate_trials':len(rows), 'cutoff_date':str(boundary),
            'horizon_days':args.horizon, 'counts':dict(counts), 'input_sha256':fingerprint(args.input),
            'exposed_sha256':fingerprint(args.exposed), 'note':'Include every previously inspected trial ID. This audit checks eligibility and follow-up, and does not evaluate a model.'}


def score_rows(args, partition):
    rows = read_csv(args.input, {'nct_id','split','model_name','actual_prolonged','prolonged_probability'})
    rows = [row for row in rows if row['model_name']==args.model and row['split']==partition]
    if not rows or len({row['nct_id'] for row in rows})!=len(rows):
        raise ValueError('Expected one row per trial for the selected branch and partition.')
    scores = [(int(row['actual_prolonged']),float(row['prolonged_probability'])) for row in rows]
    if any(label not in {0,1} or not 0<=score<=1 for label,score in scores):
        raise ValueError('Risk outcomes must be binary and scores must be in [0,1].')
    return rows,scores


def operating_point(scores, cutoff):
    cells=Counter((label, score>=cutoff) for label,score in scores)
    tp,fn,fp,tn=cells[1,True],cells[1,False],cells[0,True],cells[0,False]
    return {'cutoff':cutoff,'true_positive':tp,'false_negative':fn,'false_positive':fp,'true_negative':tn,
            'sensitivity':tp/(tp+fn) if tp+fn else None,'precision':tp/(tp+fp) if tp+fp else None,
            'alerts_per_100':100*(tp+fp)/len(scores),'false_alerts_per_100':100*fp/len(scores)}


def retrospective(args):
    rows,scores=score_rows(args,'test')
    ranges=[]
    for lower,upper in [(1,180),(181,365),(366,730),(731,1825),(1826,math.inf)]:
        errors=[float(row['predicted_duration_days'])-float(row['actual_duration_days']) for row in rows if lower<=float(row['actual_duration_days'])<=upper]
        if errors:
            ranges.append({'lower_days':lower,'upper_days':upper if math.isfinite(upper) else None,'n':len(errors),
                           'mae_days':mean(map(abs,errors)),'rmse_days':math.sqrt(mean(e*e for e in errors)), 'bias_days':mean(errors)})
    return {'status':'retrospective_reproduction','branch':args.model,'test_trials':len(rows), 'duration_ranges':ranges,
            'risk_cutoffs':[operating_point(scores,cutoff) for cutoff in (0.10,0.20,0.30,0.50)],'input_sha256':fingerprint(args.input)}


def select_cutoff(args):
    _,scores=score_rows(args,'validation')
    if len({label for label,_ in scores})<2:
        raise ValueError('Development data must contain both risk outcomes.')
    points=[operating_point(scores,i/100) for i in range(101)]
    acceptable=[point for point in points if point['false_alerts_per_100']<=args.false_alert_budget and point['true_positive']>0]
    selected=max(acceptable,key=lambda p:(p['sensitivity'],p['precision'],-p['alerts_per_100']),default=None)
    return {'status':'development_selection','development_trials':len(scores),'branch':args.model,'false_alert_budget_per_100':args.false_alert_budget,
            'selected':selected,'input_sha256':fingerprint(args.input),'note':'Freeze this development choice before independent evaluation.'}


def expert(args):
    import numpy as np

    inputs=read_csv(args.input,{'nct_id','expert_a','expert_b','fixed_reference_pci','training_relative_pci','coverage'})
    if len(inputs)<2 or len({row['nct_id'] for row in inputs})!=len(inputs):
        raise ValueError('Supply at least two independently rated protocols and one row per protocol.')
    values={col:[float(row[col]) for row in inputs] for col in ('expert_a','expert_b','fixed_reference_pci','training_relative_pci','coverage')}
    if any(not 0<=val<=100 for column in values.values() for val in column):
        raise ValueError('Use finite scores and coverage between 0 and 100.')
    ratings=np.column_stack([values['expert_a'],values['expert_b']])
    consensus=ratings.mean(axis=1)
    n=len(ratings)
    grand=ratings.mean()
    by_protocol=ratings.mean(axis=1)
    by_rater=ratings.mean(axis=0)
    ms_protocol=2*np.sum((by_protocol-grand)**2)/(n-1)
    ms_rater=n*np.sum((by_rater-grand)**2)
    ms_error=np.sum((ratings-by_protocol[:,None]-by_rater[None,:]+grand)**2)/(n-1)
    denominator=ms_protocol+ms_error+2*(ms_rater-ms_error)/n
    icc=float((ms_protocol-ms_error)/denominator) if denominator>0 else None
    rng=np.random.default_rng(531)

    def agreement(estimate,truth):
        signed=np.asarray(estimate)-truth
        errors=np.abs(signed)
        means=[errors[rng.integers(0,n,n)].mean() for _ in range(1000)]
        return {'mae_points':float(errors.mean()), 'bias_points':float(signed.mean()),
                'mae_bootstrap_95_percent':np.quantile(means,[.025,.975]).tolist()}

    interrater=agreement(ratings[:,0],ratings[:,1])
    fixed=agreement(values['fixed_reference_pci'],consensus)
    relative=agreement(values['training_relative_pci'],consensus)
    return {'status':'supplied_expert_agreement', 'protocols':n,'expert_to_expert_mae_points':interrater['mae_points'],
            'fixed_reference_to_consensus_mae_points':fixed['mae_points'],
            'training_relative_to_consensus_mae_points':relative['mae_points'],
            'expert_pair_icc_absolute_agreement_single_measure':icc,'expert_pair_agreement':interrater,
            'fixed_reference_agreement':fixed,'training_relative_agreement':relative,
            'mean_input_coverage':mean(values['coverage']), 'input_sha256':fingerprint(args.input),
            'note':'Review sampling, rating independence and uncertainty before making a PCI validity claim.'}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    commands=parser.add_subparsers(dest='command',required=True)
    for name,runner in [('historical',historical),('holdout',holdout),('retrospective',retrospective),('select-cutoff',select_cutoff),('expert',expert)]:
        command=commands.add_parser(name)
        command.add_argument('input',type=Path)
        command.add_argument('--output',type=Path,required=True)
        command.set_defaults(runner=runner)
        if name=='historical':command.add_argument('--field',action='append',required=True)
        if name=='holdout':
            command.add_argument('--exposed',type=Path,required=True)
            command.add_argument('--after',required=True)
            command.add_argument('--horizon',type=int,default=1105)
        if name in {'retrospective','select-cutoff'}:command.add_argument('--model',required=True)
        if name=='select-cutoff':command.add_argument('--false-alert-budget',type=float,required=True)
    args=parser.parse_args()
    try:
        if args.command=='holdout' and args.horizon<1:raise ValueError('Horizon must be positive.')
        if args.command=='select-cutoff' and not 0<=args.false_alert_budget<=100:raise ValueError('False-alert budget must be between 0 and 100.')
        result=args.runner(args)
        with args.output.open('x',encoding='utf-8') as file:
            json.dump(result,file,indent=2,allow_nan=False)
            file.write('\n')
    except (OSError,ValueError,KeyError) as error:
        parser.error(str(error))


if __name__=='__main__':
    main()
