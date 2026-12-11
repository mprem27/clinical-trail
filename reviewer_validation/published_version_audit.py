"""Recheck the public rating inventory and its documented candidate version links."""

import csv
from hashlib import sha256
import json
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
PAST=ROOT/'Clinical_Research_Evidence/09_Validation_Results/Public_Validation'
RESULTS=HERE/'results'


def main():
    ratings=list(csv.DictReader((PAST/'results/3ctn-ratings-all-reports.csv').open(encoding='utf-8')))
    doc_rows=list(csv.DictReader((PAST/'results/protocol-revision-audit.csv').open(encoding='utf-8')))
    for row in doc_rows:
        document=ROOT/row['relative_file_path']
        if sha256(document.read_bytes()).hexdigest()!=row['sha256']:
            raise ValueError(f'Failed protocol integrity check for {row["nct_id"]}')
    supplement=PAST/'sources/willigers/supplement.docx'
    namespace={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
    with ZipFile(supplement) as archive:
        manuscript=ET.fromstring(archive.read('word/document.xml'))
    tables=[]
    for table in manuscript.findall('.//w:tbl',namespace):
        cells=[[' '.join(text.text or '' for text in cell.findall('.//w:t',namespace))
                for cell in row.findall('w:tc',namespace)] for row in table.findall('w:tr',namespace)]
        if cells and cells[0][:4]==['Study','Domain','Pre-PCT','Post-PCT']:
            tables.append(cells)
    assert len(tables)==1
    assert all(not row['exact_rated_revision'] for row in ratings)
    assert all(row['exact_rated_revision_verified']=='False' for row in doc_rows)
    candidate=[
        {'source':'3CTN','nct_id':'NCT05183035','european_id':'2023-510160-12-00',
         'primary_lookup':'https://euclinicaltrials.eu/ctis-public/view/2023-510160-12-00',
         'protocol_id':'ITCC-101/APAL2020D','evidence':'Portfolio rating lacks a rated revision.'},
        {'source':'3CTN','nct_id':'NCT06809322','european_id':'2024-519404-27-00',
         'primary_lookup':'https://euclinicaltrials.eu/ctis-public/view/2024-519404-27-00',
         'protocol_id':'EORTC-2427-BTG','evidence':'Portfolio rating lacks a rated revision.'},
        {'source':'Willigers','nct_id':'NCT05624450','european_id':'2023-507031-38-00',
         'primary_lookup':'https://clinicaltrials.gov/study/NCT05624450',
         'protocol_id':'TILIA','evidence':'Paper and supplement identify the trial and both scores. Exact scored pre/post revisions are unspecified.'},
    ]
    records={row['nct_id'] for row in ratings}
    assert all(row['nct_id'] in records for row in candidate if row['source']=='3CTN')
    data={'public_rating_rows_checked':len(ratings),'existing_protocol_pdfs_verified':len(doc_rows),
          'willigers_score_rows':sum(row[1]=='Total' for row in tables[0][1:]),
          'willigers_supplement_sha256':sha256(supplement.read_bytes()).hexdigest(),
          'italian_opal_availability':'Individual trial data are available on author request.',
          'italian_opal_source':'https://link.springer.com/article/10.1007/s43441-026-01006-x',
          'public_crosslinks_checked':candidate,'exact_rating_to_revision_matches':0}
    (RESULTS/'Published_Exact_Version_Audit.json').write_text(json.dumps(data,indent=2)+'\n',encoding='utf-8')
    print(f'{len(ratings)} rating entries and {len(doc_rows)} protocol files checked. Zero exact rated-version matches.')


if __name__=='__main__':
    main()
