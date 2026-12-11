"""Audit chronology and compare frozen and retrospective fitted risk models."""

from collections import Counter
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from r1_workload import summarize


NUMERIC = ['planned_enrollment','number_of_arms','primary_outcomes','secondary_outcomes',
           'intervention_count','eligibility_word_count','reported_sites','reported_countries']
CATEGORICAL = ['phase','design_allocation','design_masking','primary_purpose','sponsor_class']
TEXT = 'eligibility_criteria'
LABEL = 'prolonged_1105_days'


def read(root):
    folder = root / 'risk'
    df = pd.read_parquet(folder/'model_ready_prestart.parquet')
    roles = pd.read_csv(folder/'model_columns.csv').set_index('field').role
    selected = NUMERIC + CATEGORICAL + [TEXT]
    if not roles.loc[selected].eq('baseline_predictor').all():
        raise ValueError('A selected predictor lacks explicit pre-start provenance.')
    if not df.nct_id.is_unique or not df.nct_id.str.fullmatch(r'NCT\d{8}').all():
        raise ValueError('Each model row must have a unique valid trial ID.')
    df['start_date'] = pd.to_datetime(df.start_date,errors='raise')
    df['public_posted_date'] = pd.to_datetime(df.public_posted_date,errors='raise')
    dates = df.public_posted_date.notna() & df.start_date.notna() & df.public_posted_date.lt(df.start_date)
    if not dates.all() or not df.source_version.str.fullmatch('[a-f0-9]{40}:\\d+').all():
        raise ValueError('A model row lacks a dated, versioned pre-start snapshot.')
    if not df.frozen_probability.between(0,1).all() or not df[LABEL].dropna().isin([0,1]).all():
        raise ValueError('Invalid benchmark predictions or outcome labels.')
    extra = pd.read_csv(folder/'expanded_outcomes.csv',usecols=['nct_id','last_update_posted','completion_date',
        'status_verified','latest_status','alias_or_id_exposed','in_original_frozen_cohort'])
    df = df.merge(extra,on='nct_id',validate='one_to_one')
    latest = pd.to_datetime(df.last_update_posted,format='%Y-%m-%d',errors='coerce')
    horizon = df.start_date + pd.to_timedelta(1106,unit='D')
    # A current/outcome snapshot's publication is a conservative usable-at date.
    # It is not evidence that any prior registry version already disclosed the label.
    completion = pd.to_datetime(df.completion_date,format='%Y-%m-%d',errors='coerce')
    outcome_date = horizon.where(df[LABEL].eq(1),completion)
    df['availability_bound'] = pd.concat([latest,outcome_date],axis=1).max(axis=1).where(
        latest.notna() & outcome_date.notna() & df[LABEL].notna())
    return df, selected


def availability(df):
    records = []
    for name, start, end, cutoff in [
        ('prescribed_training','2018-01-01','2021-01-01','2021-01-01'),
        ('prescribed_tuning','2021-01-01','2022-01-01','2022-01-01'),
        ('alternative_training','2018-01-01','2020-01-01','2023-01-01'),
        ('alternative_tuning','2020-01-01','2022-01-01','2023-01-01'),
        ('late_alternative_training','2018-01-01','2021-01-01','2023-07-01'),
        ('late_alternative_tuning','2021-01-01','2023-01-01','2023-07-01'),
    ]:
        subset = df[df.start_date.ge(start) & df.start_date.lt(end)]
        known = subset[subset.availability_bound.lt(cutoff)]
        records.append({'partition':name,'start_from':start,'start_to_exclusive':end,
                        'label_cutoff_exclusive':cutoff,'n':len(subset),
                        'unresolved':int(subset[LABEL].isna().sum()),'eventual_positive':int(subset[LABEL].eq(1).sum()),
                        'eventual_negative':int(subset[LABEL].eq(0).sum()),
                        'available_positive':int(known[LABEL].eq(1).sum()),
                        'available_negative':int(known[LABEL].eq(0).sum())})
    return pd.DataFrame(records)


def fit_candidates(df):
    raw = df.copy()
    raw[CATEGORICAL] = raw[CATEGORICAL].fillna('missing')
    raw[TEXT] = raw[TEXT].fillna('')
    train = raw.start_date.lt('2021-01-01') & raw[LABEL].notna()
    tune = raw.start_date.ge('2021-01-01') & raw.start_date.lt('2022-01-01') & raw[LABEL].notna()
    evaluation = raw.start_date.ge('2022-01-01')
    subsets = {'tuning_2021':raw[tune], '2022_2023_all':raw[evaluation & raw[LABEL].notna()],
               '2022_2023_no_prior_exposure_or_frozen':raw[evaluation & raw[LABEL].notna() &
                                                       ~raw.alias_or_id_exposed & ~raw.in_original_frozen_cohort]}
    trained = {}
    for candidate in ('structured_logistic','structured_text_logistic'):
        transforms = [
            ('numeric',make_pipeline(SimpleImputer(strategy='median',add_indicator=True),StandardScaler()),NUMERIC),
            ('categorical',OneHotEncoder(handle_unknown='ignore',min_frequency=4),CATEGORICAL),
        ]
        if candidate == 'structured_text_logistic':
            transforms.append(('text',TfidfVectorizer(max_features=12000,ngram_range=(1,2),min_df=4,
                                                       strip_accents='unicode'),TEXT))
        trial = make_pipeline(ColumnTransformer(transforms),LogisticRegression(C=1,max_iter=800,random_state=198))
        trial.fit(raw.loc[train],raw.loc[train,LABEL].astype(int))
        trained[candidate] = trial
    tuning_scores = {name:average_precision_score(raw.loc[tune,LABEL],model.predict_proba(raw.loc[tune])[:,1])
                     for name,model in trained.items()}
    best = max(tuning_scores,key=tuning_scores.get)
    summary, predictions = [], []
    for group, subset in subsets.items():
        if subset[LABEL].nunique() < 2:
            continue
        y = subset[LABEL].to_numpy()
        scores = {'frozen':subset.frozen_probability.to_numpy(),
                  **{key:model.predict_proba(subset)[:,1] for key,model in trained.items()}}
        rng = np.random.default_rng(198)
        by_class = [np.flatnonzero(y==label) for label in (0,1)]
        sample = np.concatenate([rng.choice(k,size=(500,len(k))) for k in by_class],axis=1)
        for name, p in scores.items():
            fixed = scores['frozen']
            ap = average_precision_score(y,p)
            boot = np.array([average_precision_score(y[row],p[row]) for row in sample])
            reference = np.array([average_precision_score(y[row],fixed[row]) for row in sample])
            summary.append({'cohort':group,'model':name,'chosen_by_tuning_ap':name==best,
                            'resolved_n':len(y),'positive_count':int(y.sum()),'prevalence':float(y.mean()),
                            'average_precision':ap,'auroc':roc_auc_score(y,p),'brier':brier_score_loss(y,p),
                            'ap_ci_low':float(np.quantile(boot,.025)),'ap_ci_high':float(np.quantile(boot,.975)),
                            'paired_ap_vs_frozen_ci_low':float(np.quantile(boot-reference,.025)),
                            'paired_ap_vs_frozen_ci_high':float(np.quantile(boot-reference,.975))})
            predictions.append(pd.DataFrame({'cohort':group,'nct_id':subset.nct_id,'model':name,
                                             'score':p,'outcome':y}))
    return pd.DataFrame(summary),pd.concat(predictions),best


def replay_budgets(root,out,df,first_stage):
    expanded = df[df.start_date.ge('2022-01-01')].assign(
        score=lambda d:d.frozen_probability,label=lambda d:d[LABEL],
        competing=lambda d:d.latest_status.isin(['TERMINATED','WITHDRAWN']))
    original = pd.read_csv(root/'risk/original_cohort_refresh.csv').assign(
        score=lambda d:d.frozen_probability,label=lambda d:d.final_label,
        competing=lambda d:d.latest_status.isin(['TERMINATED','WITHDRAWN']))
    if first_stage is not None:
        stage = pd.read_csv(first_stage,usecols=['nct_id','plain_structured_boosting']).rename(
            columns={'plain_structured_boosting':'first_stage'})
        original = original.merge(stage,on='nct_id',how='left',validate='one_to_one')
        if not original.first_stage.between(0,1).all():
            raise ValueError('The original cohort lacks a compatible frozen first-stage score.')
    replay = []
    for key, frame in [('original_4503',original),('expanded_2022_2023',expanded)]:
        for budget in (5,10,20):
            replay.extend({'cohort':key,**row} for row in summarize(frame,budget))
    pd.DataFrame(replay).to_csv(out/'R1_Review_Budgets.csv',index=False)
    return original, expanded


def run(root,out,first_stage=None):
    df, chosen = read(root)
    columns = pd.DataFrame({'field':chosen,'schema_role':'baseline_predictor','versions_strictly_prestart':len(df),
                            'available_values':[int(df[key].notna().sum()) for key in chosen],
                            'excluded_version_rows':0})
    columns.to_csv(out/'R1_Feature_Leakage_Audit.csv',index=False)
    availability(df).to_csv(out/'R1_Temporal_Label_Availability.csv',index=False)
    performance, predictions, selected = fit_candidates(df)
    performance.to_csv(out/'R1_Model_Comparison.csv',index=False)
    predictions.to_csv(out/'R1_Matched_Scores.csv',index=False)
    original, expanded = replay_budgets(root,out,df,first_stage)
    counts = Counter({key:int((df[LABEL].eq(label) if label is not None else df[LABEL].isna()).sum())
                      for key,label in [('prolonged',1),('non_prolonged',0),('unresolved',None)]})
    overlap = original.merge(df[['nct_id','frozen_probability']],on='nct_id',validate='one_to_one')
    max_diff = float(np.max(abs(overlap.frozen_probability_x-overlap.frozen_probability_y)))
    if max_diff > 1e-8:
        raise ValueError('Frozen score reproduction failed on overlapping trials.')
    disjoint = expanded[~expanded.alias_or_id_exposed & ~expanded.in_original_frozen_cohort]
    return {'model_ready':len(df),'outcomes':dict(counts),'frozen_overlap':len(overlap),'max_score_difference':max_diff,
            'expanded_holdout_n':len(expanded),'expanded_holdout_unknown':int(expanded.label.isna().sum()),
            'expanded_holdout_positive':int(expanded.label.eq(1).sum()),
            'expanded_holdout_negative':int(expanded.label.eq(0).sum()),
            'less_exposed_holdout':{'n':len(disjoint),'positive':int(disjoint.label.eq(1).sum()),
                                    'negative':int(disjoint.label.eq(0).sum()),'unknown':int(disjoint.label.isna().sum())},
            'candidate_selected_by_2021_ap':selected,'active_released_model':'frozen',
            'candidate_design':'Retrospective refit based on eventually observed outcomes. No candidate is activated.'}
