"""Audit supplied protocol files and extract human consensus scores and dated PCI inputs."""

import argparse
from collections import defaultdict
import csv
from datetime import date, datetime
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import sys
from xml.etree import ElementTree
from zipfile import ZipFile

import pymupdf

ROOT = Path(__file__).resolve().parents[2]
PROJECT = ROOT / 'Clinical-5.3.1'
sys.path.insert(0, str(PROJECT))
from src.clinical_trial_intelligence.nlp.text_features import text_complexity

PUBLISHER = 'https://doi.org/10.1186/s12874-025-02652-9'
WORD = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
PROJECT_WINDOW_END = date(2022, 12, 31)
DOMAINS = {'study_design', 'patient_burden', 'site_burden', 'operational_execution', 'regulatory_oversight', 'total'}
EU_LINKS = {'D3250C00059': '2023-506614-40-00', 'D3250C00024': '2022-501344-14-00',
            'D9185C00001': '2023-507031-38-00'}
VERSION_FIELDS = re.compile(
    r'(?im)^\s*Version\s*\n\s*(?:Version\s+)?([0-9]+\.[0-9]+)([^\n]*)\n\s*(?:Date\s*\n\s*)?([^\n]+)'
)
SECTION = re.compile(r'(?im)^[\t ]*((?:[1-9]\d*\.)+\d+)\.?\s+(?:key\s+)?(inclusion|exclusion)\s+criteria[\t ]*$')
ITEM = re.compile(r'(?m)^([ \t]*)(\d{1,2})(?:[ \t]*[.)](?:[ \t]+|\s*\n[ \t]*)|[ \t]*\n[ \t]*)(?=\w)')
DATE_TOKEN = re.compile(r'\b(\d{1,2})(?:st|nd|rd|th)?\s*[- ]?\s*'
                        r'(January|February|March|April|May|June|July|August|September|October|November|December|'
                        r'Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)\s*[- ,]?\s*(20\d{2})\b', re.I)
SOURCE_PDF = 'https://cdn.clinicaltrials.gov/large-docs'


def checksum(path):
    with path.open('rb') as f:
        return sha256(f.read()).hexdigest()


def write_csv(path, rows):
    if not rows:
        raise ValueError(f'Cannot export an empty untyped table: {path.name}')
    with path.open('w', encoding='utf-8', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def date_from_line(text):
    match = DATE_TOKEN.search(text)
    if not match:
        return None
    day, month, year = match.groups()
    return datetime.strptime(f'{int(day)} {month[:3].title()} {year}', '%d %b %Y').date()


def expert_ratings(path):
    with ZipFile(path) as doc:
        xml = ElementTree.fromstring(doc.read('word/document.xml'))
    for table in xml.iter(WORD + 'tbl'):
        rows = [
            [' '.join(t.text or '' for t in cell.iter(WORD + 't')).strip() for cell in row.findall(WORD + 'tc')]
            for row in table.findall(WORD + 'tr')
        ]
        if not rows or rows[0][:4] != ['Study', 'Domain', 'Pre-PCT', 'Post-PCT']:
            continue
        result = []
        for number, (study, domain, before, after, _) in enumerate(rows[1:], 2):
            if study:
                label = ' '.join(study.split())
                match_id = re.search(r'\bNCT\d{8}\b', label)
                sponsor = re.search(r'\bD[A-Z0-9]{8,}\b', label)
                nct = match_id.group() if match_id else ''
                code = sponsor.group() if sponsor else ''
                evidence = 'Additional File 3'
                if label.casefold() == 'nimbus':
                    nct, code = 'NCT01704495', 'D3551C00001'
                    evidence += ' and publisher article Table 2'
            domain = '_'.join(domain.lower().split())
            limit = 5 if domain == 'total' else 1
            if domain not in DOMAINS or not all(0 <= float(score) <= limit for score in (before, after)):
                raise ValueError(f'Unrecognized rating row {number}.')
            result.append({'study': label, 'nct_id': nct, 'sponsor_protocol_id': code, 'domain': domain,
                           'pre_pct': float(before), 'post_pct': float(after), 'scale_max': limit,
                           'published_table_row': number, 'rated_revision': '', 'assessment_date': '',
                           'identifier_source': evidence, 'source_url': PUBLISHER,
                           'source_docx_sha256': checksum(path)})
        domains = defaultdict(list)
        for row in result:
            domains[row['study']].append(row['domain'])
        if len(domains) != 16 or any(len(v) != 6 or set(v) != DOMAINS for v in domains.values()):
            raise ValueError('The supplement must contain 16 assessments with five domains and a total.')
        return result
    raise ValueError('The published Additional File 3 table was not found.')


def primary_text(page):
    text = page.get_text()
    return '\n'.join(line for line in text.splitlines()
                     if not re.search(r'CONFIDENTIAL AND PROPRIETARY|\b\d{1,3}\s*(?:of|\()\s*\d{2,3}\)?\s*$'
                                      r'|^\s*Clinical Study Protocol\s*[–-]|^\s*AstraZeneca\s*$'
                                      r'|^\s*Doc ID:|^\s*Template Version Number|^\s*[^.]{1,70}\s+[–-]\s+D[A-Z0-9]{8,}\s*$',
                                      line, re.I))


def eligibility_candidate(pages):
    sequence = []
    for num, text in enumerate(pages, 1):
        clean = primary_text(text)
        sequence.append(clean)
    full = '\n'.join(sequence)
    positives = list(SECTION.finditer(full))
    offsets = [0]
    for text in sequence:
        offsets.append(offsets[-1] + len(text) + 1)

    def page_for(offset):
        return next((i for i, end in enumerate(offsets[1:], 1) if offset < end), len(pages))

    sections = {}
    for hit in positives:
        prefix = hit.group(1).split('.')[:-1]
        target_number = str(int(hit.group(1).split('.')[-1]) + 1)
        subsection = '.'.join(prefix + [target_number])
        root = str(int(prefix[0]) + 1) if prefix else target_number
        end = re.search(r'(?m)^[ \t]*(?:' + re.escape(subsection) + r'(?:\.\d+)?[.]?(?:[ \t]+|\s*\n\s*)[A-Z]|'
                        + re.escape(root) + r'[.]?(?:[ \t]+|\s*\n\s*)[A-Z][A-Z /\-]{5,}[ \t]*$)', full[hit.end():])
        if not end or end.start() > 23000:
            continue
        finish = hit.end() + end.start()
        text = full[hit.end():finish]
        if '...' in text[:400]:
            continue
        markers = [int(m.group(2)) for m in ITEM.finditer(text)]
        if not markers or markers != list(range(1, len(markers) + 1)):
            continue
        sections.setdefault(hit.group(2).lower(), {
            'pages': f'{page_for(hit.start())}–{page_for(finish - 1)}',
            'count': len(markers), 'start': hit.start(), 'end': finish,
            'text': text.strip(), 'section_label': hit.group(1),
        })
    if set(sections) != {'inclusion', 'exclusion'}:
        return sections, None
    text = ' '.join(s['text'] for s in sections.values())
    # Remove list labels and line wraps, preserving the project's declared sentence proxy.
    text = ' '.join(ITEM.sub('', text).split())
    return sections, text_complexity(text)['avg_sentence_words']


def cover_identity(document, code):
    cover = document[0].get_text()
    fields = VERSION_FIELDS.search(cover)
    if not fields:
        # The OCR layer of KALOS splits letters and digits within words.
        compact = re.sub(r'\s+', '', cover)
        fields = re.search(r'Version([0-9]+\.[0-9]+)()Date(\d{1,2}[A-Za-z]+20\d{2})', compact, re.I)
    if not fields or code not in re.sub(r'\s+', '', cover):
        raise ValueError(f'Missing cover identity or version fields for {code}.')
    version = fields.group(1)
    document_date = date_from_line(fields.group(3))
    if not document_date:
        raise ValueError(f'No recognizable cover date for {code}.')
    return cover, version, document_date


def index_documents(inbox, archive_path, out):
    supplied = list(sorted(inbox.iterdir()))
    out.mkdir(parents=True, exist_ok=True)
    originals = out / 'private_inputs'
    originals.mkdir(exist_ok=True)
    sha_by_file = {}
    with ZipFile(archive_path) as archive:
        members = [entry for entry in archive.infolist() if not entry.is_dir()]
        if len(members) != len(supplied) or archive.testzip() is not None:
            raise ValueError('Source ZIP failed integrity or inventory comparison.')
        for entry in members:
            name = Path(entry.filename).name
            if name in sha_by_file:
                raise ValueError('Two archive entries have the same basename.')
            sha_by_file[name] = sha256(archive.read(entry)).hexdigest()
    for source in supplied:
        digest = checksum(source)
        if digest != sha_by_file.get(source.name):
            raise ValueError(f'Source file differs from the ZIP for {source.name}.')
        target = originals / source.name
        if target.exists() and checksum(target) != digest:
            raise ValueError(f'The staged original differs for {source.name}.')
        if not target.exists():
            shutil.copy2(source, target)
    ratings = expert_ratings(originals / '12874_2025_2652_MOESM1_ESM.docx')
    totals = {r['sponsor_protocol_id']: r for r in ratings if r['domain'] == 'total'}
    write_csv(out / 'Independent_Expert_Ratings.csv', ratings)
    audited, histories, candidates, review = [], [], [], []
    seen = {}
    for source in sorted(originals.glob('*.pdf')):
        if source.name.startswith('s12874'):
            continue
        digest = sha_by_file[source.name]
        with pymupdf.open(source) as document:
            cover = document[0].get_text()
            codes = [key for key in totals if key and key in re.sub(r'\s+', '', cover)]
            if len(codes) != 1:
                raise ValueError(f'No unique sponsor code for {source.name}.')
            code = codes[0]
            rating = totals[code]
            nct_id = rating['nct_id']
            cover, version, doc_date = cover_identity(document, code)
            # A registry or publisher match establishes study identity only.
            alias = seen.get(digest, '')
            if alias and source.read_bytes() != (originals / alias).read_bytes():
                raise ValueError('Files with the same digest have different bytes.')
            seen.setdefault(digest, source.name)
            scope, basis = 'as published on cover', ''
            if code == 'D9185C00001':
                second = ' '.join(document[1].get_text().split())
                if not re.search(r'Global version 3\.0,\s*22 August\s*2024', second):
                    raise ValueError('The TILIA regional/global cross-reference is absent.')
                scope, basis = 'EU/EEA', 'Global v3.0, 2024-08-22 (PDF page 2)'
            eu = EU_LINKS.get(code)
            url = (f'https://euclinicaltrials.eu/ctis-public/view/{eu}' if eu else
                   f'{SOURCE_PDF}/{nct_id[-2:]}/{nct_id}/Prot_000.pdf')
            record = {'filename': source.name, 'sha256': digest, 'pdf_pages': len(document),
                      'study': rating['study'], 'nct_id': nct_id, 'sponsor_protocol_id': code,
                      'protocol_version': version, 'version_scope': scope, 'global_version_basis': basis,
                      'protocol_date': doc_date.isoformat(), 'after_2022_12': doc_date > PROJECT_WINDOW_END,
                      'duplicate_of': alias, 'candidate_source_url': url, 'expert_rated_revision': '',
                      'expert_assessment_date': '', 'exact_match_status': 'unverified',
                      'document_provenance': 'manual upload verified against data.zip and PDF cover'}
            audited.append(record)
            if alias:
                continue
            texts = [page.get_text() for page in document]
            for j, page in enumerate(texts[:22], 1):
                clean = ' '.join(page.split())
                if not re.search(r'Document History|Amendment History|Version Scope|Amendment Summary', clean, re.I):
                    continue
                if clean.count('...') > 4:
                    continue
                dates = sorted({date_from_line(m.group()).isoformat() for m in DATE_TOKEN.finditer(clean)})
                for cited in dates:
                    histories.append({'nct_id': nct_id, 'sponsor_protocol_id': code, 'file_sha256': digest,
                                      'pdf_page': j, 'date_mentioned_in_history': cited,
                                      'record_type': 'history date mention requiring exact revision crosswalk'})
            sections, readability = eligibility_candidate(document)
            eligible = sum(x['count'] for x in sections.values()) if readability is not None else ''
            candidates.append({'nct_id': nct_id, 'pdf_sha256': digest,
                               'candidate_criteria_count': eligible, 'candidate_text_complexity': readability,
                               'inclusion_count': sections.get('inclusion', {}).get('count', ''),
                               'exclusion_count': sections.get('exclusion', {}).get('count', ''),
                               'inclusion_pages': sections.get('inclusion', {}).get('pages', ''),
                               'exclusion_pages': sections.get('exclusion', {}).get('pages', ''),
                               'status': 'candidate requires checked page boundaries' if eligible else 'unconfirmed'})
            review.append(f'{nct_id} {source.name}\n' + '\n'.join(
                f'{name} {item["section_label"]} pages {item["pages"]} count {item["count"]}\n'
                f'{item["text"][:160]}\n[...]\n{item["text"][-240:]}' for name, item in sections.items()))
    distinct = [r for r in audited if not r['duplicate_of']]
    if len(audited) != 15 or len(distinct) != 14 or sum(r['after_2022_12'] for r in distinct) != 10:
        raise ValueError('The claimed 15 documents, 14 unique and 10 post-2022 revisions did not reproduce.')
    write_csv(out / 'Protocol_Document_Manifest.csv', audited)
    write_csv(out / 'Protocol_Amendment_History.csv', histories)
    write_csv(out / 'Protocol_Eligibility_Candidates.csv', candidates)
    (originals / 'eligibility-audit-snippets.txt').write_text('\n\n'.join(review), encoding='utf-8')
    by_code = {r['sponsor_protocol_id']: r for r in distinct}
    matches = []
    for code, rating in totals.items():
        document = by_code.get(code)
        different = bool(document and document['after_2022_12'])
        matches.append({
            'study': rating['study'], 'nct_id': rating['nct_id'], 'sponsor_protocol_id': code,
            'human_pre_pct_total': rating['pre_pct'], 'human_post_pct_total': rating['post_pct'],
            'candidate_version': document['protocol_version'] if document else '',
            'candidate_date': document['protocol_date'] if document else '',
            'candidate_file_sha256': document['sha256'] if document else '',
            'status': 'study_level_only' if document else 'protocol_unavailable',
            'caution': 'After the reported research window. ' * different
                       + 'Exact assessment date and rated revision unspecified.',
        })
    write_csv(out / 'Exact_Version_Matching_Results.csv', matches)
    write_csv(out / 'Missing_Expert_Evidence.csv', [
        {'study': r['study'], 'nct_id': r['nct_id'], 'sponsor_protocol_id': r['sponsor_protocol_id'],
         'missing_evidence': ('Exact pre/post scored revision mapping and independent assessment dates'
                              if r['candidate_version'] else
                              'Matching protocol PDF and rated-revision mapping; official trial ID where absent'),
         'public_source': PUBLISHER}
        for r in matches
    ])
    summary = {'source_zip_sha256': checksum(archive_path), 'protocol_pdfs': len(audited),
               'unique_protocols': len(distinct), 'duplicate_files': len(audited) - len(distinct),
               'duplicate_method': 'SHA-256 and full byte comparison',
               'scored_studies': len(matches), 'scored_domains_or_totals': len(ratings),
               'retrospective_study_level_coverage': len(distinct) / len(matches),
               'dated_after_research_window': sum(r['after_2022_12'] for r in distinct),
               'verified_rated_revision_matches': 0}
    (out / 'protocol-audit.json').write_text(json.dumps(summary, indent=2) + '\n', encoding='utf-8')
    print(summary)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input_directory', type=Path)
    parser.add_argument('archive', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    index_documents(args.input_directory, args.archive, args.output)
