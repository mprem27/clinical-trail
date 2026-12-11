"""Recover auditable PCI inputs from two explicitly paginated public protocol sections."""

import argparse
import csv
from pathlib import Path
import re
import sys

import pymupdf

from public_evidence_risk import ROOT, PROJECT, PRIOR, fingerprint

sys.path.insert(0, str(PROJECT))
from src.clinical_trial_intelligence.nlp.text_features import text_complexity


def recover(out):
    with (PRIOR / 'protocol-revision-audit.csv').open(encoding='utf-8', newline='') as file:
        audit = {row['nct_id']: row for row in csv.DictReader(file)}
    rows = []
    for key in ('NCT04864405', 'NCT07202052'):
        source = audit[key]
        path = ROOT / source['relative_file_path']
        digest = fingerprint(path)
        if digest != source['sha256']:
            raise ValueError(f'Public protocol checksum differs for {key}.')
        with pymupdf.open(path) as document:
            cover = document[0].get_text()
            if key == 'NCT04864405':
                page = 13
                section = document[page - 1].get_text().split('4.1 Inclusion Criteria', 1)[1]
                inclusion, exclusion = section.split('4.2 Exclusion Criteria', 1)
                exclusion = exclusion.split('STATISTICAL ANALYSIS', 1)[0]
                exclusion = re.sub(r'\s+5\s*$', '', exclusion)
                counts = (inclusion.count('•'), exclusion.count('•'))
                assert counts == (5, 3) and 'Amendments: 2' in cover and '12 Sept 2021' in cover
                target = re.search(r'to a total of (\d+)', document[13].get_text())
                assert target and int(target.group(1)) == 235
                clean = re.sub(r'•', ' ', inclusion + ' ' + exclusion)
                complexity = text_complexity(' '.join(clean.split()))['avg_sentence_words']
                criteria_count, planned_enrollment = sum(counts), int(target.group(1))
                scope = 'Whole-protocol eligibility section and stated enrollment target'
                version = 'Amendment 2, 2021-09-12'
                note = 'Eligibility on PDF page 13. Target enrollment on page 14. Rated revision unverified.'
            else:
                page = 24
                section = document[page - 1].get_text().split('Core participant Inclusion criteria', 1)[1]
                inclusion, exclusion = section.split('Core participant exclusion criteria', 1)
                exclusion = exclusion.split('Additional eligibility criteria', 1)[0]
                count_options = re.compile(r'^\s*\d+\.\s+\S', re.M)
                counts = tuple(len(count_options.findall(text)) for text in (inclusion, exclusion))
                assert counts == (5, 1) and '1.0' in cover and '12-Nov-2023' in cover
                complexity = criteria_count = planned_enrollment = None
                scope = 'Platform core only'
                version = 'Core v1.0, 2023-11-12'
                note = 'The core names domain-specific appendices. Six core criteria cannot stand in for the complete trial list.'
        rows.append({'nct_id': key, 'document_version': version, 'pdf_sha256': digest,
                     'criteria_pdf_page': page, 'source_url': (
                         f'https://cdn.clinicaltrials.gov/large-docs/{key[-2:]}/{key}/'
                         f'{path.name.removeprefix(key + "-")}'),
                     'scope': scope, 'inclusion_items_in_segment': counts[0],
                     'exclusion_items_in_segment': counts[1], 'full_criteria_count': criteria_count,
                     'eligibility_mean_words_per_sentence': complexity, 'planned_enrollment': planned_enrollment,
                     'exact_rated_revision_verified': False, 'notes': note})
    with (out / 'protocol-pdf-input-recovery.csv').open('w', encoding='utf-8', newline='') as file:
        writer = csv.DictWriter(file, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    recover(parser.parse_args().output)
