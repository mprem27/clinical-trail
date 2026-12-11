"""Check only source-verifiable committee events and keep weaker links separate."""

import json
import re
import pandas as pd
import pymupdf


def verified_codes(folder):
    result = {}
    for path in (folder/'registry_crosswalk_sources').glob('*.json'):
        for study in json.loads(path.read_text(encoding='utf-8')).get('studies',[]):
            item = study['protocolSection']['identificationModule']
            codes = [item.get('orgStudyIdInfo',{}).get('id',''),
                     *(field.get('id','') for field in item.get('secondaryIdInfos',[]))]
            for code in filter(None,codes):
                result.setdefault(code.upper(),set()).add(item['nctId'])
    return result


def audit(root,out):
    folder = root/'workflow'
    fragments = pd.read_csv(folder/'regulatory_agenda_page_fragments.csv')
    machine = pd.read_csv(folder/'registry_linked_agenda_items.csv')
    checked = pd.read_csv(folder/'manually_checked_decisions.csv').merge(
        pd.read_csv(folder/'committee_to_registry_verified_ids.csv')[['sponsor_protocol_id','nct_id']],
        on='sponsor_protocol_id',validate='one_to_one')
    scores = pd.read_csv(folder/'linked_trials_with_prestart_model_scores.csv')
    checked = checked.merge(scores[['nct_id','public_posted_date','start_date','source_version','frozen_probability']],
                            on='nct_id',how='left',validate='one_to_one')
    checks = {'CTQJ230A12301':['recommended for approval','amendment version 05'],
              'D6402C00012':['for further review','complete phase i and phase ii data','renal','dose ranges'],
              'I8F-MC-GPID':['recommended for approval','amendment as presented']}
    codes = verified_codes(folder)
    for row in checked.itertuples(index=False):
        doc = root/row.source_file
        with pymupdf.open(doc) as f:
            page = f[int(row.pdf_page)-1].get_text()
        fragments_of_item = re.split(r'(?m)^\s*[1-4]\.\s*\n\s*(?=(?:CT/|File No\.))',page)
        item = next((t for t in fragments_of_item if row.sponsor_protocol_id in t),'')
        evidence = ' '.join(item.lower().split())
        if not evidence or not all(token in evidence for token in checks[row.sponsor_protocol_id]):
            raise ValueError(f'Committee action did not match the original page for {row.sponsor_protocol_id}')
        if codes.get(row.sponsor_protocol_id)!={row.nct_id}:
            raise ValueError(f'Public registry linkage not verified for {row.sponsor_protocol_id}')
    checked['committee_decision_status'] = 'manually verified in source PDF'
    checked['review_timing_status'] = checked.frozen_probability.notna().map(
        {True:'score available; verify alert exposure separately',False:'no prestart score in supplied linked subset'})
    available = checked.frozen_probability.notna()
    if not (checked.loc[available,'public_posted_date'].lt(checked.loc[available,'start_date']) &
            checked.loc[available,'frozen_probability'].between(0,1)).all():
        raise ValueError('A committee-linked model score lacks pre-start provenance.')
    checked['followup_decision_status'] = 'No independent follow-up verification for CTI effect'
    checked.to_csv(out/'R1_Regulatory_Verified_Decisions.csv',index=False)
    levels = [
        ('machine-extracted fragment',len(fragments),'Page count, not unique regulatory decisions'),
        ('machine-linked trial identifier',machine.nct_id.nunique(),'Unique NCT IDs, action text unverified'),
        ('complete recommendation checked in original PDF',len(checked),'The three original full agenda items'),
        ('source-document-verified trial linkage',len(checked),'Original item plus exact registry sponsor code'),
        ('manually verified committee decision',len(checked),'Committee recommendation or request, not clinical approval'),
        ('source-verified decision with supplied prestart score',int(available.sum()),'Scores do not establish exposure or benefit'),
        ('verified follow-up decision for a CTI alert',0,'No alert exposure and follow-up log'),
        ('uncertain or excluded machine-linked trials',machine.nct_id.nunique()-len(checked),'No quantitative action inference'),
    ]
    pd.DataFrame(levels,columns=['evidence_level','count','interpretation']).to_csv(out/'R1_Regulatory_Evidence_Levels.csv',index=False)
    return {'manually_verified_decisions':len(checked),'machine_linked_prestart_scores':len(scores),
            'checked_decisions_with_prestart_score':int(available.sum()),'verified_followup_cti_benefit':0}
