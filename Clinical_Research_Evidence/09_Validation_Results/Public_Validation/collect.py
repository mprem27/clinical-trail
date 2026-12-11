"""Collect public sources with format checks and an auditable manifest."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
from html.parser import HTMLParser
from io import BytesIO
import json
from pathlib import Path
import re
from urllib.parse import urljoin, urlsplit
from xml.etree import ElementTree
from zipfile import ZipFile

import pymupdf
import requests

ROOT = Path(__file__).resolve().parent
RAW = ROOT / 'sources'
ACCESS_DATE = '2026-11-28'
REPORTS = 'https://3ctn.ca/our-impact/3ctn-reports/'
GUIDE = 'https://3ctn.ca/wp-content/uploads/2022/08/Portfolio-Weighting-Guidelines-v3.0.pdf'
PORTFOLIO = 'https://3ctn.ca/for-researchers/trial-portfolio/portfolio-assessment/'
POWERBI = 'https://app.powerbi.com/view?r=eyJrIjoiNDJjMzA5MTItMDk4YS00ODYwLWEyODUtZmM5OTZkODhhNmRhIiwidCI6IjlkZjk0OWY4LWE2ZWItNDE5ZC05Y2FhLTFmOGM4M2RiNjc0ZiJ9'
PCT = 'https://static-content.springer.com/esm/art%3A10.1186%2Fs12874-025-02652-9/MediaObjects/12874_2025_2652_MOESM1_ESM.docx'
QUARTERS = (
    '2025/10/Performance-Report-2025-26-Y12Q1.pdf',
    '2025/07/Performance-Report-2024-25-Y11Q4.pdf',
    '2025/04/Performance-Report-2024-25-Y11Q3.pdf',
    '2024/09/Performance-Report-2024-25-Y11Q1-1.pdf',
)
SUPPLIED = [
    *(('https://pmc.ncbi.nlm.nih.gov/articles/' + id_ + '/', f'workload/{id_}.xml', 'jats')
      for id_ in ('PMC10337011', 'PMC9118562', 'PMC12434995', 'PMC11566598', 'PMC2577036')),
    ('https://doi.org/10.1017/cts.2026.10606', 'workload/minnesota-2026.html', 'html'),
    ('https://doi.org/10.1200/OP.20.00821', 'workload/asco.html', 'html'),
    (REPORTS, '3ctn/reports-index.html', 'html'),
    *((urljoin('https://3ctn.ca/wp-content/uploads/', subpath),
       f'3ctn/{subpath.rsplit("/", 1)[1]}', 'pdf') for subpath in QUARTERS),
    (GUIDE, '3ctn/weighting-guidelines.pdf', 'pdf'),
    (PORTFOLIO, '3ctn/assessment.html', 'html'),
    (POWERBI, '3ctn/powerbi-listing.html', 'html'),
    ('https://clinicaltrials.gov/api/v2/studies', 'registry/api-example.json', 'json'),
    ('https://clinicaltrials.gov/data-api/api', 'registry/api-docs.html', 'html'),
    ('https://clinicaltrials.gov/study-basics/how-to-read-study-record', 'registry/record-guide.html', 'html'),
    ('https://aact.ctti-clinicaltrials.org/downloads/snapshots?type=flatfiles', 'registry/aact-snapshot-index.html', 'html'),
    ('https://euclinicaltrials.eu/search-clinical-trials-reports/?lang=en', 'registry/ema-ctis-index.html', 'html'),
    ('https://huggingface.co/datasets/JulesCan/clinicaltrial-protocol-corpus', 'registry/protocol-corpus.html', 'html'),
    (PCT, 'willigers/supplement.docx', 'docx'),
]
FALLBACKS = [
    ('https://pmc.ncbi.nlm.nih.gov/articles/PMC10337011/', 'workload/PMC10337011.html', 'html'),
    ('https://pmc.ncbi.nlm.nih.gov/articles/PMC2577036/', 'workload/PMC2577036.html', 'html'),
    ('https://pubmed.ncbi.nlm.nih.gov/33405975/', 'workload/asco-pubmed.html', 'html'),
    ('https://institutionalrepository.aah.org/surgoncfaculty/20/', 'workload/asco-repository.html', 'html'),
    ('https://aact.ctti-clinicaltrials.org/landing', 'registry/aact-landing.html', 'html'),
    ('https://aact.ctti-clinicaltrials.org/snapshots', 'registry/aact-snapshot-access.html', 'html'),
    ('https://huggingface.co/api/datasets/JulesCan/clinicaltrial-protocol-corpus', 'registry/protocol-corpus-metadata.json', 'json'),
    ('https://clinicaltrials.gov/api/v2/studies/NCT05624450', 'willigers/tilia-current.json', 'json'),
]


class Links(HTMLParser):
    def __init__(self, html, base):
        super().__init__()
        self.urls = set()
        self.base = base
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        href = dict(attrs).get('href')
        if tag == 'a' and href:
            self.urls.add(urljoin(self.base, href))


def verify(data, kind):
    if kind == 'pdf':
        if not data.startswith(b'%PDF-'):
            raise ValueError('Response is not a PDF.')
        with pymupdf.open(stream=data, filetype='pdf') as doc:
            if not doc.page_count:
                raise ValueError('PDF has no pages.')
            doc[0].get_text()
            return (doc.metadata.get('title') or '').strip()
    if kind == 'docx':
        with ZipFile(BytesIO(data)) as doc:
            ElementTree.fromstring(doc.read('word/document.xml'))
            return 'Additional File 3 and companion supplementary material, Willigers et al.'
    if kind == 'jats':
        article = ElementTree.fromstring(data)
        if article.tag != 'article' or article.find('.//body') is None:
            raise ValueError('Response is not an article with full text.')
        return ' '.join(article.find('.//article-title').itertext())
    if kind == 'json':
        parsed = json.loads(data)
        if not isinstance(parsed, (dict, list)) or not parsed:
            raise ValueError('Empty or invalid JSON evidence.')
        return ''
    html = data.decode('utf-8', errors='replace')
    if '<html' not in html[:18000].lower() or re.search(
        r'<title[^>]*>[^<]*(?:just a moment|access denied|checking your browser|404 not found)', html, re.I
    ):
        raise ValueError('Response is not an accessible source page.')
    title = re.search(r'<title[^>]*>(.*?)</title>', html, re.I | re.S)
    return title.group(1).strip() if title else ''


def fetch(source, path, kind, query=None):
    file = RAW / path
    entry = {'source_url': source, 'download_date': ACCESS_DATE, 'file_path': None}
    try:
        target = source
        if kind == 'jats':
            pmc = source.strip('/').rsplit('/', 1)[-1]
            target = f'https://www.ebi.ac.uk/europepmc/webservices/rest/{pmc}/fullTextXML'
        if file.exists():
            data = file.read_bytes()
            destination = target
        else:
            response = requests.get(target, params=query, timeout=(12, 60))
            response.raise_for_status()
            data, destination = response.content, response.url
        title = verify(data, kind)
        if not file.exists():
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(data)
        entry.update(status='verified', retrieved_url=destination, file_path=file.relative_to(ROOT).as_posix(),
                     title=title or Path(path).stem, sha256=hashlib.sha256(data).hexdigest(), bytes=len(data),
                     license='Public source; separate redistribution grant unverified')
        doi = re.search(r'doi\.org/(10\.[^?#]+)', source)
        if doi:
            entry['doi'] = doi.group(1)
        if kind == 'jats':
            article = ElementTree.fromstring(data)
            entry['doi'] = article.findtext(".//article-id[@pub-id-type='doi']")
            license_ = article.find('.//permissions/license')
            if license_ is not None:
                entry['license'] = license_.get('{http://www.w3.org/1999/xlink}href') or ' '.join(' '.join(license_.itertext()).split())
        if source == PCT:
            entry.update(doi='10.1186/s12874-025-02652-9', license='Article CC BY-NC-ND 4.0; supplementary rights checked separately')
        if source.startswith('https://3ctn.ca'):
            entry['license'] = '3CTN copyright; no general redistribution grant identified'
    except (OSError, ValueError, requests.RequestException, ElementTree.ParseError) as error:
        entry.update(status='unavailable', error=str(error))
    return entry


def local(path, url, title):
    data = path.read_bytes()
    return {'source_url': url, 'file_path': str(path.relative_to(ROOT.parents[2])),
            'status': 'verified_existing', 'title': title, 'sha256': hashlib.sha256(data).hexdigest(),
            'license': 'Prior evidence manifest applies', 'download_date': None}


def collect():
    with ThreadPoolExecutor(max_workers=8) as pool:
        entries = list(pool.map(lambda item: fetch(*item), SUPPLIED + FALLBACKS))
        known = {item['source_url'] for item in entries}
        index = RAW / '3ctn/reports-index.html'
        discoveries = set()
        if index.exists():
            links = Links(index.read_text(encoding='utf-8'), REPORTS).urls
            discoveries.update(link for link in links if urlsplit(link).hostname == '3ctn.ca' and '/wp-content/uploads/' in link
                               and re.search(r'(performance|recruitment|y\d+q\d+).*\.pdf', link, re.I))
        wp_results = []
        for query in ('performance report', 'recruitment performance', 'quarterly report'):
            entry = fetch('https://3ctn.ca/wp-json/wp/v2/media', f'3ctn/discovery-{query.replace(" ", "-")}.json',
                          'json', {'search': query, 'per_page': 100, 'media_type': 'application'})
            wp_results.append(entry)
            if entry['file_path']:
                rows = json.loads((ROOT / entry['file_path']).read_text(encoding='utf-8'))
                if isinstance(rows, list):
                    discoveries.update(row['source_url'] for row in rows if row.get('source_url', '').lower().endswith('.pdf')
                                       and re.search(r'(performance|recruitment).*report|y\d+q\d+', row['source_url'], re.I))
        entries.extend(wp_results)
        # Additional official PDFs found in indexed search results.
        discoveries.update(urljoin('https://3ctn.ca/wp-content/uploads/', extra) for extra in (
            '2025/01/Performance-Report-2024-25-Y11Q2.pdf',
            '2023/03/Performance-Report-2022-23-Y9Q1.pdf',
        ))
        jobs = [(source, '3ctn/' + urlsplit(source).path.rsplit('/', 1)[-1], 'pdf')
                for source in sorted(discoveries - known)]
        entries.extend(pool.map(lambda item: fetch(*item), jobs))
    (ROOT / 'source-manifest.json').write_text(json.dumps(entries, indent=2, ensure_ascii=False), encoding='utf-8')
    print(f'{sum(row["status"] == "verified" for row in entries)} verified of {len(entries)} acquisition entries')


if __name__ == '__main__':
    argparse.ArgumentParser(description=__doc__).parse_args()
    collect()
