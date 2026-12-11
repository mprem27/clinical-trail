"""Verify and extract the public September 2024 AACT design-group snapshot."""

from collections import Counter
import csv
import hashlib
import json
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parent
DATASET = 'https://zenodo.org/records/13984069'
API = 'https://zenodo.org/api/records/13984069'
FILENAME = 'design_groups.txt'


def main():
    manifest = requests.get(API, timeout=30)
    manifest.raise_for_status()
    record = manifest.json()
    info = next(item for item in record['files'] if item['key']==FILENAME)
    target = ROOT/'sources'/'registry'/'aact-20240927'/FILENAME
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        temporary = target.with_suffix('.partial')
        with requests.get(info['links']['self'],stream=True,timeout=(15,90)) as response:
            response.raise_for_status()
            with temporary.open('wb') as handle:
                for data in response.iter_content(1_048_576):
                    handle.write(data)
        with temporary.open('rb') as handle:
            if (temporary.stat().st_size!=info['size'] or
                    'md5:'+hashlib.file_digest(handle,'md5').hexdigest()!=info['checksum']):
                raise ValueError('AACT snapshot size or published checksum mismatch.')
        temporary.replace(target)
    with target.open('rb') as handle:
        if 'md5:'+hashlib.file_digest(handle,'md5').hexdigest()!=info['checksum']:
            raise ValueError('Cached AACT snapshot differs from the published record.')
        handle.seek(0)
        digest = hashlib.file_digest(handle,'sha256').hexdigest()
    cohorts = set(pd.read_csv(ROOT/'results/3ctn-ratings-cohort.csv').nct_id)
    counts = Counter()
    for table in pd.read_csv(target, sep='|', usecols=['nct_id'], chunksize=100_000):
        counts.update(table.loc[table.nct_id.isin(cohorts),'nct_id'])
    with (ROOT/'deliverables/AACT_20240927_Design_Group_Crosscheck.csv').open('w', newline='', encoding='utf-8') as file:
        writer = csv.writer(file)
        writer.writerow(('nct_id','groups_present','snapshot','scope'))
        writer.writerows((nct,count,'2024-09-27','Registry snapshot cross-check; rated amendment remains unknown.')
                         for nct,count in sorted(counts.items()))
    status = {'source_url':DATASET, 'retrieved_url':info['links']['self'], 'title':record['title'], 'doi':record['doi'],
              'download_date':'2026-11-28', 'file_path':target.relative_to(ROOT).as_posix(), 'sha256':digest,
              'published_checksum':info['checksum'], 'bytes':target.stat().st_size, 'status':'verified',
              'license':record.get('metadata',{}).get('license',{}).get('id','See Zenodo record'),
              'nct_matches_with_design_groups':len(counts)}
    (ROOT/'aact-source-manifest.json').write_text(json.dumps(status,indent=2),encoding='utf-8')
    print(f'Verified AACT design-group data and found {len(counts)} matching NCT IDs.')


if __name__ == '__main__':
    main()
