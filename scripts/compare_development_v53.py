"""Compare structured model candidates on the frozen retrospective tuning partitions."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor
from sklearn.metrics import accuracy_score, average_precision_score, brier_score_loss, f1_score, mean_absolute_error
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OrdinalEncoder
from sklearn.utils.class_weight import compute_sample_weight
from threadpoolctl import threadpool_limits


ROOT = Path(__file__).resolve().parents[1]
PREPARED = ROOT / 'data/registry-v5205-training'
FROZEN = ROOT / 'examples/registry-v5205'
NUMERIC = ['planned_enrollment','number_of_arms','primary_outcomes','secondary_outcomes','intervention_count',
           'eligibility_line_count','eligibility_word_count','eligibility_char_count','reported_sites','reported_countries']
CATEGORICAL = ['study_type','design_allocation','design_masking','primary_purpose','sponsor_class']


def trial_split(frame, task):
    partition = pd.read_csv(PREPARED / f'{task}_partitions.csv', usecols=['nct_id','split'])
    retained = partition[partition.split.isin(['train','validation'])].merge(frame, on='nct_id', validate='one_to_one')
    return retained[retained.split.eq('train')], retained[retained.split.eq('validation')]


def preprocessor(categorical):
    return ColumnTransformer([('category',OrdinalEncoder(handle_unknown='use_encoded_value',unknown_value=-1),categorical)],
                             remainder='passthrough', sparse_threshold=0)


def matched_predictions(task, names, training_rows):
    file = 'phase_held_out_predictions.csv' if task == 'phase' else 'held_out_predictions.csv'
    saved = pd.read_csv(FROZEN / task / file, low_memory=False)
    match = saved[saved.split.eq('validation') & saved.model_name.isin(names)].set_index('nct_id')
    assert not match.index.has_duplicates and set(match.index)==set(training_rows.nct_id)
    return match.loc[training_rows.nct_id]


def compare():
    columns = ['nct_id','phase','start_date','completion_date',*NUMERIC,*CATEGORICAL]
    frame = pd.concat((pd.read_parquet(path,columns=columns) for path in sorted((PREPARED/'shards').glob('*.parquet'))),ignore_index=True)
    for key in NUMERIC:
        frame[key] = pd.to_numeric(frame[key],errors='coerce')
    for key in ['phase',*CATEGORICAL]:
        frame[key] = frame[key].fillna('Unknown').astype(str)
    train,tune = trial_split(frame,'duration')
    categories = ['phase',*CATEGORICAL]
    features = categories+NUMERIC
    x_train,x_tune = train[features],tune[features]
    delta = lambda rows:(pd.to_datetime(rows.completion_date)-pd.to_datetime(rows.start_date)).dt.days
    y_train,y_tune = delta(train),delta(tune)
    saved = matched_predictions('duration',{'design_task_selected'},tune)
    assert np.array_equal(saved.actual_duration_days.to_numpy(),y_tune.to_numpy())
    threshold = float(saved.prolonged_threshold_days.iloc[0])
    risk_train,risk_tune=y_train.gt(threshold),y_tune.gt(threshold)
    def risk_metrics(predicted):
        return {'average_precision':average_precision_score(risk_tune,predicted),'brier':brier_score_loss(risk_tune,predicted)}
    duration = {'tuning_trials':len(tune), 'risk_events':int(risk_tune.sum()),
                'released_mae_days':mean_absolute_error(y_tune,saved.predicted_duration_days),
                'released_risk':risk_metrics(saved.prolonged_probability)}
    with threadpool_limits(limits=4):
        regression=make_pipeline(preprocessor(categories),HistGradientBoostingRegressor(max_iter=160,l2_regularization=5,random_state=42))
        estimate=np.expm1(regression.fit(x_train,np.log1p(y_train)).predict(x_tune)).clip(min=0)
        duration['log_boosting_mae_days']=mean_absolute_error(y_tune,estimate)
        classifier=make_pipeline(preprocessor(categories),HistGradientBoostingClassifier(max_iter=160,l2_regularization=5,random_state=42))
        if risk_train.nunique()==2:
            classifier.fit(x_train,risk_train,histgradientboostingclassifier__sample_weight=compute_sample_weight('balanced',risk_train))
            duration['weighted_boosting_risk']=risk_metrics(classifier.predict_proba(x_tune)[:,1])
        train,tune=trial_split(frame,'phase')
        from src.clinical_trial_intelligence.phase_model import normalize_phase
        truth=tune.phase.map(normalize_phase)
        candidate=make_pipeline(preprocessor(CATEGORICAL),HistGradientBoostingClassifier(max_iter=160,l2_regularization=5,random_state=42))
        features=CATEGORICAL+NUMERIC
        predicted=candidate.fit(train[features],train.phase.map(normalize_phase)).predict(tune[features])
    saved = matched_predictions('phase', {'phase_logistic'}, tune)
    assert np.array_equal(saved.actual_phase.to_numpy(),truth.to_numpy())
    phase={'tuning_trials':len(tune),'released_accuracy':accuracy_score(truth,saved.predicted_phase),
           'released_macro_f1':f1_score(truth,saved.predicted_phase,average='macro'),
           'structured_boosting_accuracy':accuracy_score(truth,predicted),
           'structured_boosting_macro_f1':f1_score(truth,predicted,average='macro')}
    return {'evidence_role':'Retrospective development experiments on previously inspected tuning partitions. No model promotion.',
            'feature_timing':'Source as retrieved. Planned enrollment uses explicitly estimated enrollment only. Other reported fields may reflect amendments.',
            'duration_and_risk':duration,'phase':phase}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',required=True,type=Path)
    args=parser.parse_args()
    result=compare()
    with args.output.open('x',encoding='utf-8') as file:
        json.dump(result,file,indent=2,allow_nan=False)
        file.write('\n')
