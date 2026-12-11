"""Freeze a diverse sample of dated ClinicalTrials.gov protocol PDFs."""

from concurrent.futures import ThreadPoolExecutor
import csv
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

import pymupdf
import requests

API = 'https://clinicaltrials.gov/api/v2/studies'
STRATA = {'oncology':'breast cancer','cardiovascular':'heart failure','neurology':'epilepsy',
          'metabolic':'type 2 diabetes','respiratory':'asthma','mental health':'depression',
          'infectious disease':'influenza'}


def get(url, file, parameters=None):
    if file.exists():
        return file.read_bytes()
    response = requests.get(url,params=parameters,timeout=(12,45))
    response.raise_for_status()
    data = response.content
    if file.suffix=='.pdf':
        if not data.startswith(b'%PDF-'):
            raise ValueError('Response was not a PDF.')
        with pymupdf.open(stream=data,filetype='pdf') as document:
            if not document.page_count:
                raise ValueError('Empty PDF.')
    else:
        json.loads(data)
    file.write_bytes(data)
    return data


def candidates(stratum, condition, folder):
    params = {'query.cond':condition,'filter.overallStatus':'COMPLETED','pageSize':100}
    rows = []
    for index in range(4):
        cache=folder/'registry_queries'/f'{stratum.replace(" ","-")}-{index}.json'
        page=json.loads(get(API,cache,params))
        for trial in page['studies']:
            section=trial['protocolSection']
            identity=section['identificationModule']
            nct=identity['nctId']
            sponsor=section.get('sponsorCollaboratorsModule',{}).get('leadSponsor',{}).get('name')
            sponsor_id=identity.get('orgStudyIdInfo',{}).get('id')
            if section.get('designModule',{}).get('studyType')!='INTERVENTIONAL' or not sponsor or not sponsor_id:
                continue
            docs=trial.get('documentSection',{}).get('largeDocumentModule',{}).get('largeDocs',[])
            available=[d for d in docs if d.get('hasProtocol') and re.fullmatch(
                r'\d{4}-\d{2}-\d{2}',d.get('date','')) and re.fullmatch(r'[\w.-]+\.pdf',d.get('filename',''))]
            if not available:
                continue
            doc=max(available,key=lambda item:(item['date'],item['filename']))
            date.fromisoformat(doc['date'])
            rows.append(dict(nct_id=nct,stratum=stratum,sponsor=sponsor,sponsor_protocol_id=sponsor_id,
                phase=' / '.join(section.get('designModule',{}).get('phases',[])) or 'Unspecified',
                registry_document_date=doc['date'],registry_document_label=doc.get('label',''),
                protocol_url=f'https://cdn.clinicaltrials.gov/large-docs/{nct[-2:]}/{nct}/{doc["filename"]}',
                registry_source=f'https://clinicaltrials.gov/study/{nct}',registry_query_file=cache.name,
                document_filename=doc['filename']))
        if len(rows)>=22 or not page.get('nextPageToken'):
            break
        params['pageToken']=page['nextPageToken']
    return rows


def verify(row,folder):
    path=folder/'protocols'/f'{row["nct_id"]}-{row["document_filename"]}'
    data=get(row['protocol_url'],path)
    with pymupdf.open(stream=data,filetype='pdf') as doc:
        cover='\n'.join(page.get_text() for page in doc[:4])
        lines=[line.strip() for line in cover.splitlines() if re.search(
            r'\b(?:protocol amendment|amendment\s+(?:no\.|number)|protocol version|version\s*:)',line,re.I)]
        version=' | '.join(lines[:8])[:650]
        numbers=re.findall(r'\bamendment\s*(?:no\.?|number|:|#)?\s*(\d+(?:\.\d+)?)\b',version,re.I)
        return {**row,'document_sha256':sha256(data).hexdigest(),'pdf_pages':len(doc),
                'cover_amendment':numbers[0] if len(set(numbers))==1 else '',
                'cover_revision_text':version,'local_pdf':path.relative_to(folder).as_posix(),
                'version_basis':'Dated public registry attachment, with exact file SHA-256'}


def sorted_candidates(rows):
    groups={}
    for row in sorted(rows,key=lambda item:sha256(('CTI-531:'+item['nct_id']).encode()).hexdigest()):
        groups.setdefault(row['phase'],[]).append(row)
    while any(groups.values()):
        for group in sorted(groups):
            if groups[group]:
                yield groups[group].pop(0)


def main(folder):
    for name in ('registry_queries','protocols'):
        (folder/name).mkdir(parents=True,exist_ok=True)
    cohort,errors=[],[]
    seen,families,hashes=set(),set(),set()
    with ThreadPoolExecutor(max_workers=6) as executor:
        queries={key:executor.submit(candidates,key,term,folder) for key,term in STRATA.items()}
        for key,future in queries.items():
            try:
                rows=list(sorted_candidates(future.result()))
            except (ValueError,requests.RequestException) as error:
                errors.append({'scope':key,'error':str(error)})
                continue
            chosen=[]
            for start in range(0,len(rows),4):
                block=[r for r in rows[start:start+4] if r['nct_id'] not in seen]
                for row,job in zip(block,[executor.submit(verify,row,folder) for row in block],strict=True):
                    try:
                        item=job.result()
                    except (ValueError,RuntimeError,requests.RequestException) as error:
                        errors.append({'scope':row['nct_id'],'error':str(error)})
                        continue
                    sponsor_key=tuple(re.sub(r'[^a-z0-9]','',item[f].lower()) for f in ('sponsor','sponsor_protocol_id'))
                    if item['nct_id'] in seen or sponsor_key in families or item['document_sha256'] in hashes:
                        continue
                    seen.add(item['nct_id'])
                    families.add(sponsor_key)
                    hashes.add(item['document_sha256'])
                    item['assignment_id']='CTI-'+sha256(item['nct_id'].encode()).hexdigest()[:10].upper()
                    item['analysis_partition']='development' if len(chosen)%4==0 else 'independent'
                    chosen.append(item)
                    if len(chosen)==8:
                        break
                if len(chosen)==8:
                    break
            cohort.extend(chosen)
            print(key,len(chosen),flush=True)
    if not cohort:
        raise ValueError('No dated protocol PDFs were verified.')
    with (folder/'Protocol_Version_Manifest.csv').open('w',newline='',encoding='utf-8') as file:
        writer=csv.DictWriter(file,fieldnames=list(cohort[0]))
        writer.writeheader()
        writer.writerows(cohort)
    (folder/'Protocol_Acquisition_Errors.json').write_text(json.dumps(errors,indent=2)+'\n',encoding='utf-8')
    print(f'{len(cohort)} proposed protocols')


if __name__=='__main__':
    main(Path(sys.argv[1]))
