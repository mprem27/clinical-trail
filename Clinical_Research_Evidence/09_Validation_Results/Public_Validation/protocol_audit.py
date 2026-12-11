"""Inventory candidate protocol documents and preserve revision evidence."""

import hashlib
import json
import re

import pandas as pd
import pymupdf

from pci import EVIDENCE, ISO_DATE, NCT, RAW, RESULTS, ROOT, clean, expert_scores


def audit_file(path, group):
    with pymupdf.open(path) as document:
        cover = '\n'.join(page.get_text() for page in document[:2])
        lines = [clean(line) for line in cover.splitlines()]
        revision_lines = [line[:220] for line in lines if re.search(
            r'\b(?:version|amendment|revision|protocol date|document date)\b', line, re.I)]
        cover_ids = sorted({'NCT' + match[1] for match in NCT.finditer(cover)})
        filename_nct = re.search(r'NCT\d{8}', path.name).group()
        return {'comparison': group, 'nct_id': filename_nct, 'filename': path.name,
                'relative_file_path': path.relative_to(ROOT.parents[2]).as_posix(),
                'sha256': hashlib.sha256(path.read_bytes()).hexdigest(), 'pages': len(document),
                'cover_nct_ids': '; '.join(cover_ids),
                'cover_contains_target_nct_id': filename_nct in cover_ids,
                'cover_revision_evidence': ' | '.join(revision_lines[:12]),
                'cover_iso_dates': '; '.join(dict.fromkeys(ISO_DATE.findall(cover))),
                'independent_assessment_document_identifier': None, 'exact_rated_revision_verified': False,
                'alignment_basis': 'Protocol PDF linked publicly by trial ID; independent rating source omits the rated revision.'}


def main():
    willigers = ROOT.parents[1] / '07_Protocol_PDFs'
    current = RAW / 'registry/protocols'
    rows = [audit_file(path, group) for directory, group in ((willigers, 'willigers'), (current, '3ctn'))
            for path in sorted(directory.glob('NCT*.pdf'))]
    pd.DataFrame(rows).to_csv(RESULTS / 'protocol-revision-audit.csv', index=False)
    supplement = RAW / 'willigers/supplement.docx'
    if not supplement.exists():
        supplement = EVIDENCE / 'published-consensus-supplement.docx'
    scores = expert_scores(supplement)
    result = {'willigers_scored_studies': len(scores), 'willigers_protocol_files_checked': sum(
        row['comparison'] == 'willigers' for row in rows),
        '3ctn_protocol_files_checked': sum(row['comparison'] == '3ctn' for row in rows),
        'exact_assessment_document_matches': sum(row['exact_rated_revision_verified'] for row in rows)}
    (RESULTS / 'protocol-revision-audit.json').write_text(json.dumps(result, indent=2), encoding='utf-8')


if __name__ == '__main__':
    main()
