"""Compare PCI formulations on a fixed, later 3CTN trial-level sample."""

import json
import numpy as np
import pandas as pd
from scipy.stats import kendalltau, rankdata, spearmanr
from sklearn.metrics import cohen_kappa_score


KEYS = ['criteria_count','primary_outcomes','secondary_outcomes','number_of_arms','enrollment','text_complexity']
WEIGHTS = np.array([25.,20.,20.,15.,10.,10.])
ORDINAL = {'Low':0,'Standard':1,'High':2}


def formulations(alternative):
    yield 'fixed', WEIGHTS.copy(), None
    yield 'equal', np.full(6,100/6), None
    yield 'prior_dev_selected', alternative, None
    for i,key in enumerate(KEYS):
        for shift in (-.20,-.10,.10,.20):
            edited = WEIGHTS.copy()
            edited[i] *= 1+shift
            yield f'{key}_relative_{shift:+.0%}', edited*100/edited.sum(), None
        edited = WEIGHTS.copy()
        edited[i] = 0
        yield f'{key}_removed', edited, key
        yield f'{key}_removed_renormalized', edited*100/edited.sum(), key


def classify(values):
    rounded = np.floor(values*100+.5000000001)/100
    return np.where(rounded < 40,0,np.where(rounded <= 70,1,2))


def bootstrap(x, y, seed=198):
    idx = np.random.default_rng(seed).integers(0,len(x),(1000,len(x)))
    first,second = rankdata(x[idx],axis=1),rankdata(y[idx],axis=1)
    first -= first.mean(axis=1,keepdims=True)
    second -= second.mean(axis=1,keepdims=True)
    denom = np.sqrt((first**2).sum(axis=1)*(second**2).sum(axis=1))
    valid = denom > 0
    correlations = (first*second).sum(axis=1)[valid]/denom[valid]
    return np.clip(np.quantile(correlations,[.025,.975]),-1,1) if valid.any() else [None,None]


def compare(root, anchors_path, weights_path, revisions_path, out):
    uploaded = pd.read_csv(root/'complexity/3ctn_one_row_per_nct.csv')
    source = pd.read_csv(anchors_path)
    fixed = source[source.comparison.eq('3ctn') & source.anchor.eq('report_start') &
                   source.partition.eq('heldout')]
    linked = fixed.merge(uploaded[['nct_id','consistent_study_class']],on='nct_id',validate='one_to_one')
    linked = linked[linked.consistent_study_class.eq(linked.rating) & linked.rating.isin(ORDINAL)].copy()
    fields = [f'normalized_{key}' for key in KEYS]
    raw = linked[fields].to_numpy()
    missing = linked[KEYS].isna().to_numpy()
    keep = ~missing.any(axis=1)
    frame = linked.loc[keep].reset_index(drop=True)
    model_input = frame[fields].to_numpy()
    if len(frame) < 4 or frame.rating.nunique() < 2:
        raise ValueError('Insufficient complete 3CTN matches with varying labels.')
    alt = json.loads(weights_path.read_text(encoding='utf-8'))
    alternate = np.array([alt['weights'][alt['chosen']][key] for key in KEYS])
    baseline = frame.fixed.to_numpy()
    if not np.isfinite(baseline).all() or not np.allclose(linked.available_points,(~missing)@WEIGHTS):
        raise ValueError('The archived component coverage and fixed scores disagree.')
    y = frame.rating.map(ORDINAL).to_numpy()
    variants, transitions, scores = [], [], []
    baseline_category = classify(baseline)
    for name, weights, removed in formulations(alternate):
        v = baseline if name=='fixed' else np.round(model_input @ weights,10)
        cat = classify(v)
        low,high = bootstrap(v,y)
        variants.append({'variant':name,'n':len(frame),'source_components_observed':6,
                         'scored_components':int((weights>0).sum()),
                         'original_weight_mass_retained':float(WEIGHTS[weights>0].sum()),
                         'applicable_points_maximum':float(weights.sum()),
                         'mean_change_from_fixed':np.mean(v-baseline),
                         'rank_order_vs_fixed':spearmanr(v,baseline).statistic,
                         'spearman_3ctn':spearmanr(v,y).statistic,'spearman_ci_low':low,'spearman_ci_high':high,
                         'kendall_tau_b':kendalltau(v,y).statistic,
                         'weighted_kappa':cohen_kappa_score(y,cat,weights='quadratic',labels=[0,1,2]),
                         'category_changes':int((cat!=baseline_category).sum()),'removed_observed_component':removed,
                         **{f'weight_{k}':w for k,w in zip(KEYS,weights)}})
        for f in range(3):
            for t in range(3):
                transitions.append({'variant':name,'from_fixed':f,'to_variant':t,
                                    'n':int(((baseline_category==f)&(cat==t)).sum())})
        scores.extend({'variant':name,'nct_id':key,'score':value,'rank':rank,'same_trial_fixed_score':base}
                      for key,value,rank,base in zip(frame.nct_id,v,rankdata(-v),baseline))
    pd.DataFrame(variants).to_csv(out/'R1_PCI_Robustness.csv',index=False)
    pd.DataFrame(transitions).to_csv(out/'R1_PCI_Category_Transitions.csv',index=False)
    pd.DataFrame(scores).to_csv(out/'R1_PCI_Variant_Scores.csv',index=False)
    coverage = pd.DataFrame({'nct_id':linked.nct_id,'components_available':(~missing).sum(axis=1),
                             'weighted_completeness':(~missing)@WEIGHTS,'external_operational_class':linked.rating,
                             'observed_fixed_points':np.nan_to_num(raw)@WEIGHTS,
                             'fixed_score_if_complete':linked.fixed.where(keep),
                             'classification':np.where(keep,'complete','withheld_due_to_missing_inputs')})
    coverage.to_csv(out/'R1_PCI_Completeness.csv',index=False)
    y_all = linked.rating.map(ORDINAL).to_numpy()
    completeness = []
    for name,mask in [('complete',keep),('incomplete',~keep)]:
        v = (np.nan_to_num(raw)@WEIGHTS)[mask]
        label = y_all[mask]
        comparable = len(v)>3 and len(set(label))>1 and len(set(v))>1
        low,high = bootstrap(v,label) if comparable else [None,None]
        completeness.append({'profile_scope':name,'n':int(mask.sum()),
                             'descriptive_observed_points_rho':spearmanr(v,label).statistic if comparable else None,
                             'rho_ci_low':low,'rho_ci_high':high,
                             'category_agreement_admissible':name=='complete'})
    pd.DataFrame(completeness).to_csv(out/'R1_PCI_Completeness_Comparison.csv',index=False)
    revisions = pd.read_csv(revisions_path)
    revisions = revisions[revisions.comparison.eq('3ctn') & revisions.nct_id.isin(frame.nct_id)]
    revisions.to_csv(out/'R1_PCI_Revision_Pairs.csv',index=False)
    ratings = pd.read_csv(root/'complexity/willigers_score_to_edition.csv')
    printed = ratings.pivot(index='study',columns='scoring_stage',values='published_total')
    change = printed['after'].sub(printed['before']).round(8)
    earlier_counts = pd.read_csv(root/'complexity/published_score_direction_audit.csv')
    previous = earlier_counts.loc[0,['decreased','unchanged','increased']].astype(int).tolist()
    directions = [int(change.lt(0).sum()),int(change.eq(0).sum()),int(change.gt(0).sum())]
    if len(printed)!=16 or directions!=previous:
        raise ValueError('Willigers paired totals do not match their published-source audit.')
    earlier_counts.to_csv(out/'R1_Willigers_Score_Direction_Audit.csv',index=False)
    return {'complete_matches':len(frame),'incomplete_matches':int((~keep).sum()),'variants':len(variants),
            'fixed_rho':float(variants[0]['spearman_3ctn']),
            'max_absolute_ranking_change':float(max(abs(x['rank_order_vs_fixed']-1) for x in variants)),
            'paired_registry_versions':len(revisions),'pair_category_changes':int(revisions.category_change.sum()),
            'exact_expert_rated_revisions':int(ratings.rated_version.notna().sum())}
