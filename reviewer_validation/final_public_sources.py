"""Cache verified public outcome records and missing review-audit supplements."""

import argparse
import csv
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parents[2]
BASELINE = ROOT / 'V5.3.1_Review_Evidence/verified-independent/baseline.json'
API = 'https://clinicaltrials.gov/api/v2/studies'
FIELDS = 'NCTId,StatusModule'
BURFORD = 'https://static-content.springer.com/esm/art%3A10.1186%2Fs13063-025-08763-4/MediaObjects/'
RATE = threading.Lock()
last_request = 0.0


def fetch(url):
    global last_request
    for attempt in range(3):
        with RATE:
            time.sleep(max(0, .35 - (time.monotonic() - last_request)))
            last_request = time.monotonic()
        request = Request(url, headers={'User-Agent': 'CTI-academic-validation/5.3.1'})
        try:
            with urlopen(request, timeout=22) as response:
                return response.read(25_000_000)
        except HTTPError as error:
            if error.code not in (408, 429, 500, 502, 503, 504) or attempt == 2:
                raise
            retry_after = error.headers.get('Retry-After', '')
            time.sleep(min(int(retry_after), 30) if retry_after.isdigit() else 2**attempt)
        except (TimeoutError, URLError):
            if attempt == 2:
                raise
            time.sleep(2**attempt)


def write_json(path, obj):
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False, allow_nan=False) + '\n', encoding='utf-8')


def identifier(study):
    return study['protocolSection']['identificationModule']['nctId']


def load_batch_binary(binary, ids):
    data = json.loads(binary)
    returned = [identifier(s) for s in data['studies']]
    if not returned or len(returned) != len(set(returned)):
        raise ValueError('Empty or duplicate API batch.')
    if set(returned) - set(ids):
        raise ValueError('API returned studies outside the ID filter.')
    if set(returned) != set(ids) and data.get('nextPageToken'):
        raise ValueError('The batch needs pagination for omitted study IDs.')
    return returned


def retrieve(out):
    sources = out / 'source_data'
    batches = sources / 'verified_registry_outcomes'
    batches.mkdir(parents=True, exist_ok=True)
    data = json.loads(BASELINE.read_text(encoding='utf-8'))
    ids = sorted(row['nct_id'] for row in data['records'])
    if len(ids) != len(set(ids)):
        raise ValueError('Duplicate prediction anchors.')
    tasks = []
    for begin in range(0, len(ids), 100):
        batch = ids[begin:begin+100]
        params = urlencode({'filter.ids': ','.join(batch), 'pageSize': 100, 'fields': FIELDS})
        tasks.append((f'{API}?{params}', batches / f'{begin//100:03d}.json', 'registry outcomes', batch))
    for n in range(1, 4):
        filename = f'13063_2025_8763_MOESM{n}_ESM.pdf'
        tasks.append((BURFORD + filename, sources / filename, 'Burford supplementary PDF', None))
    for nct_id in ('NCT01704495', 'NCT05624450', 'NCT05692180', 'NCT03953300', 'NCT04609904',
                   'NCT04625725', 'NCT04847232', 'NCT05056727', 'NCT04986202', 'NCT04609878',
                   'NCT05492877', 'NCT05573464', 'NCT04191304', 'NCT05202262', 'NCT03619213'):
        tasks.append((f'{API}/{nct_id}', sources / f'{nct_id}-document-index.json',
                      'official document index', nct_id))

    def get(task):
        url, path, kind, wanted = task
        row = {'source_url': url, 'kind': kind, 'local_path': path.relative_to(out).as_posix(),
               'retrieved_utc': '', 'license_or_access': ('CC BY 4.0 subject to credited exclusions'
                                                         if wanted is None else 'public registry metadata'),
               'sha256': '', 'bytes': '', 'status': '', 'details': ''}
        metadata = path.with_suffix(path.suffix + '.meta.json')
        try:
            cached = path.exists() and metadata.exists()
            data = path.read_bytes() if cached else fetch(url)
            if wanted is None:
                if not data.startswith(b'%PDF-') or b'%%EOF' not in data[-4096:]:
                    raise ValueError('The response is not a complete PDF.')
            elif isinstance(wanted, list):
                got = load_batch_binary(data, wanted)
                row['details'] = f'{len(got)}/{len(wanted)} requested study IDs returned'
            elif identifier(json.loads(data)) != wanted:
                raise ValueError('Mismatched public registry document index.')
            digest = sha256(data).hexdigest()
            if cached:
                previous = json.loads(metadata.read_text(encoding='utf-8'))
                if digest != previous['sha256'] or url != previous['source_url']:
                    raise ValueError('Cached file is inconsistent with its source manifest.')
                row['retrieved_utc'] = previous['retrieved_utc']
            else:
                row['retrieved_utc'] = datetime.now(timezone.utc).isoformat()
                path.write_bytes(data)
                write_json(metadata, {'sha256': digest, 'source_url': url, 'retrieved_utc': row['retrieved_utc']})
            row.update(sha256=digest, bytes=len(data), status='verified_cache' if cached else 'downloaded')
        except (HTTPError, URLError, TimeoutError, ValueError, KeyError) as error:
            row.update(status='unavailable', details=f'{type(error).__name__}: {error}')
        return row

    with ThreadPoolExecutor(max_workers=3) as pool:
        rows = list(pool.map(get, tasks))
    with (out / 'Source_Download_Manifest.csv').open('w', encoding='utf-8', newline='') as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f'Validated {sum(r["status"] != "unavailable" for r in rows)}/{len(rows)} public responses.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    retrieve(parser.parse_args().output)
