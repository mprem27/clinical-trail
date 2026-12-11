"""Validate independent human ratings against abstracted inputs for the same protocol bytes."""

import argparse
from collections import Counter
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

import numpy as np
import pandas as pd
from scipy.optimize import nnls
from scipy.stats import kendalltau, rankdata
from sklearn.metrics import cohen_kappa_score

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from backend.app.services.pci_service import PCI_SPEC, calculate_pci_details

PARTS = PCI_SPEC['components']
FIELDS = [part['key'] for part in PARTS]
DOMAINS = ['domain_'+field for field in FIELDS]
WEIGHTS = np.asarray([part['weight'] for part in PARTS],float)
HASH = r'[a-f0-9]{64}'
KEYS = ['assignment_id','document_sha256']
RATING_FIELDS = [*KEYS,'reviewer_id','qualification','assessed_on','blinded_to_pci',
                 'blinded_to_other_raters','overall',*DOMAINS,'feedback','assessment_source_url']
ABSTRACTION_FIELDS = [*KEYS,*FIELDS,*(field+'_page' for field in FIELDS),'abstractor_id','abstracted_on']


def read_csv(path, required):
    frame=pd.read_csv(path,dtype=str,keep_default_na=False)
    if not set(required)<=set(frame):
        raise ValueError(f'{path.name} is missing columns: {sorted(set(required)-set(frame))}')
    return frame


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def require_dates(values):
    for value in values:
        if not re.fullmatch(r'\d{4}-\d{2}-\d{2}',value):
            raise ValueError('Dates must be YYYY-MM-DD.')
        date.fromisoformat(value)


def manifest_rows(path):
    frame=read_csv(path,[*KEYS,'nct_id','analysis_partition','protocol_url','registry_document_date','pdf_pages'])
    if (frame.empty or frame.assignment_id.duplicated().any() or frame.document_sha256.duplicated().any()
            or frame.nct_id.duplicated().any() or not frame.document_sha256.str.fullmatch(HASH).all()
            or not set(frame.analysis_partition)<={'development','independent'}):
        raise ValueError('Manifest requires unique assignments, protocol documents and NCT IDs with frozen partitions.')
    require_dates(frame.registry_document_date)
    return frame


def intake(manifest_path, ratings_path, scores_path):
    manifest=manifest_rows(manifest_path)
    ratings=read_csv(ratings_path,RATING_FIELDS)
    scores=read_csv(scores_path,ABSTRACTION_FIELDS)
    if ratings.empty or scores.empty:
        raise ValueError('Genuine blinded ratings and independently abstracted exact-version protocol inputs are required.')
    if scores.assignment_id.duplicated().any() or ratings.duplicated(['assignment_id','reviewer_id']).any():
        raise ValueError('Only one abstraction and one assessment per reviewer per protocol are allowed.')
    blind=[ratings[column].str.lower().eq('yes').all() for column in ('blinded_to_pci','blinded_to_other_raters')]
    people=ratings[['reviewer_id','qualification']].apply(lambda x:x.str.strip())
    if not all(blind) or (people=='').any().any():
        raise ValueError('Every reviewer must report qualifications and attest both kinds of blinding.')
    require_dates(ratings.assessed_on)
    require_dates(scores.abstracted_on)
    known=set(map(tuple,manifest[KEYS].to_numpy()))
    if any(not set(map(tuple,frame[KEYS].to_numpy()))<=known for frame in (scores,ratings)):
        raise ValueError('The assignment and assessed document SHA-256 must match the frozen manifest exactly.')
    for column in ['overall',*DOMAINS]:
        values=pd.to_numeric(ratings[column].replace('',np.nan),errors='raise')
        if (column=='overall' and values.isna().any()) or not values.dropna().isin(range(1,6)).all():
            raise ValueError(f'{column} must be an independent 1–5 assessment.')
        ratings[column]=values
    scored=scores.merge(manifest,on=KEYS,validate='one_to_one')
    normalized=[]
    for row in scored.to_dict('records'):
        if not row['abstractor_id'].strip():
            raise ValueError('Record who abstracted the protocol.')
        data={}
        for part in PARTS:
            field=part['key']
            value=row[field]
            if value=='':
                continue
            number=float(value)
            page=row[field+'_page']
            if (not np.isfinite(number) or number<0 or (field!='text_complexity' and not number.is_integer())
                    or not page.isdecimal() or not 1<=int(page)<=int(row['pdf_pages'])):
                raise ValueError(f'Invalid value or source page for {row["assignment_id"]}/{field}.')
            data[field]=number
        info=calculate_pci_details(data)
        parts={part['key']:info['components'][part['label']]/part['weight'] if part['key'] in data else np.nan
               for part in PARTS}
        normalized.append({**{key:row[key] for key in KEYS},'partition':row['analysis_partition'],
                           'fixed_pci':info['score'],'available_points':info['max_attainable_points'],**parts})
    return ratings,pd.DataFrame(normalized)


def rho(x,y):
    if len(set(x))<2 or len(set(y))<2:
        return None
    return float(np.corrcoef(rankdata(x),rankdata(y))[0,1])


def statistics(x,y, statistic, rng, bootstrap=1000):
    n=len(x)
    if n<4 or len(set(x))<2 or len(set(y))<2:
        return {'n':n,'estimate':None,'bootstrap_ci95':None}
    observed=statistic(x,y)
    draws=[]
    for idx in rng.integers(n,size=(bootstrap,n)):
        if len(set(x[idx]))>1 and len(set(y[idx]))>1:
            draws.append(statistic(x[idx],y[idx]))
    return {'n':n,'estimate':observed,'bootstrap_ci95':np.quantile(draws,[.025,.975]).tolist() if draws else None}


def icc(values):
    patients,raters=values.shape
    if patients<3 or raters<2:
        return None
    total=values.mean()
    row=values.mean(axis=1)
    col=values.mean(axis=0)
    ms_subject=raters*((row-total)**2).sum()/(patients-1)
    ms_rater=patients*((col-total)**2).sum()/(raters-1)
    error=((values-row[:,None]-col+total)**2).sum()/((raters-1)*(patients-1))
    den=ms_subject+(raters-1)*error+raters*(ms_rater-error)/patients
    return float((ms_subject-error)/den) if den else None


def analyze(manifest, ratings_file, scores_file, output):
    ratings,scored=intake(manifest,ratings_file,scores_file)
    aggregated=ratings.groupby('assignment_id')[['overall',*DOMAINS]].median()
    counts=ratings.groupby('assignment_id').reviewer_id.nunique()
    merged=scored.join(aggregated,on='assignment_id').join(counts.rename('rating_count'),on='assignment_id')
    eligible=merged[merged.rating_count.ge(2)]
    dev=eligible[eligible.partition.eq('development')].dropna(subset=FIELDS)
    test=eligible[eligible.partition.eq('independent')].dropna(subset=FIELDS)
    if len(test)<4:
        raise ValueError('At least four independent protocols with complete inputs and overlapping human ratings are needed.')
    rng=np.random.default_rng(531)
    matrix=test[FIELDS].to_numpy(float)
    truth=test.overall.to_numpy(float)
    weights={'fixed':WEIGHTS,'equal':np.full(len(FIELDS),100/len(FIELDS))}
    if len(dev)>=12 and dev.overall.nunique()>=3:
        x=dev[FIELDS].to_numpy(float)
        y=(dev.overall.to_numpy(float)-1)/4
        alternative=nnls(x-x.mean(axis=0),y-y.mean())[0]
        if alternative.sum()>0:
            weights['development_nnls']=100*alternative/alternative.sum()
    for index, field in enumerate(FIELDS):
        for multiplier in (.75,1.25):
            variant=WEIGHTS.copy()
            variant[index]*=multiplier
            weights[f'{field}_x{multiplier}']=100*variant/variant.sum()
    measures={}
    for name, weight in weights.items():
        estimated=test.fixed_pci.to_numpy(float) if name=='fixed' else matrix@weight
        ordinal_pred=np.where(estimated<40,0,np.where(estimated>70,2,1))
        ordinal_true=np.digitize(truth,[2.5,3.5])
        measures[name]={'weights':dict(zip(FIELDS,weight.tolist(),strict=True)),
            'spearman':statistics(estimated,truth,rho,rng),
            'kendall_tau_b':statistics(estimated,truth,lambda x,y:float(kendalltau(x,y).statistic),rng),
            'quadratic_kappa':statistics(ordinal_pred,ordinal_true,
               lambda x,y:float(cohen_kappa_score(x,y,labels=[0,1,2],weights='quadratic')),rng)}
    pairs={}
    independent_ids=set(eligible.loc[eligible.partition.eq('independent'),'assignment_id'])
    pivot=ratings[ratings.assignment_id.isin(independent_ids)].pivot(index='assignment_id',columns='reviewer_id',values='overall')
    for index, a in enumerate(pivot.columns):
        for b in pivot.columns[index+1:]:
            both=pivot[[a,b]].dropna().to_numpy()
            pairs[f'{a} / {b}']=statistics(both[:,0],both[:,1],
                lambda x,y:float(cohen_kappa_score(x,y,labels=[1,2,3,4,5],weights='quadratic')),rng)
    balanced=pivot.dropna().to_numpy()
    bootstrap_icc=[]
    if balanced.shape[0]>=4 and balanced.shape[1]>=2:
        for indexes in rng.integers(len(balanced),size=(1000,len(balanced))):
            value=icc(balanced[indexes])
            if value is not None:
                bootstrap_icc.append(value)
    component={}
    for field, domain in zip(FIELDS,DOMAINS,strict=True):
        part=eligible[eligible.partition.eq('independent')].dropna(subset=[field,domain])
        component[field]=statistics(part[field].to_numpy(),part[domain].to_numpy(),rho,rng)
    result={'manifest_sha256':digest(manifest),'ratings_sha256':digest(ratings_file),'abstractions_sha256':digest(scores_file),
            'n_with_two_ratings':len(eligible),'complete_development_n':len(dev),'complete_independent_n':len(test),
            'attainable_points_by_partition':{label:dict(Counter(map(str,group.available_points)))
                                               for label,group in eligible.groupby('partition')},
            'icc_absolute_agreement_single_rater':icc(balanced),'icc_complete_overlap_n':len(balanced),
            'icc_bootstrap_95_ci':np.quantile(bootstrap_icc,[.025,.975]).tolist() if bootstrap_icc else None,
            'pairwise_quadratic_kappa':pairs,'component_spearman':component,'evaluation':measures}
    output.write_text(json.dumps(result,indent=2,allow_nan=False)+'\n',encoding='utf-8')


def audit_external(file,output):
    """Record submitted external linkages without converting their published score scales."""
    fields=['research_source','rating_id','nct_id','rating_source_url','protocol_url','protocol_sha256',
            'rated_revision_label','protocol_revision_label','proof_location','verified_by','verified_on']
    supplied=read_csv(file,fields)
    if supplied.empty:
        raise ValueError('Supply original independent rating-to-version evidence.')
    require_dates(supplied.verified_on)
    exact=supplied.protocol_sha256.str.fullmatch(HASH)&supplied.rated_revision_label.ne('')
    exact&=supplied.rated_revision_label.eq(supplied.protocol_revision_label)
    exact&=supplied.proof_location.str.strip().ne('')&supplied.verified_by.str.strip().ne('')
    supplied['identity_status']=np.where(exact,'revision_match_attested_requires_source_review','unverified')
    supplied.to_csv(output,index=False)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    commands=parser.add_subparsers(dest='command',required=True)
    sub=commands.add_parser('analyze')
    for field in ('manifest','ratings','inputs','output'):
        sub.add_argument(field,type=Path)
    sub=commands.add_parser('audit-external')
    sub.add_argument('input',type=Path); sub.add_argument('output',type=Path)
    args=parser.parse_args()
    if args.command=='analyze':
        analyze(args.manifest,args.ratings,args.inputs,args.output)
    else:
        audit_external(args.input,args.output)
