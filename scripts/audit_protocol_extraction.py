"""Record reproducible document extraction checks without copying the protocol text."""
import argparse
from collections import Counter
import json
from pathlib import Path
import time

from backend.app.services.protocol_service import extract_document


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('protocol', type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    start = time.monotonic()
    result = extract_document(args.protocol.read_bytes(), args.protocol.name)
    page_numbers = {page['page'] for page in result['pages']}
    outline = result['outline']
    text_lines = {page['page']: page['text'].splitlines() for page in result['pages']}
    locations = [(item['page'], item['line'], item['quote']) for item in outline['sections'] + outline['visits']]
    record = {
        'file': args.protocol.name,
        'source_sha256': result['source_sha256'],
        'text_sha256': result['text_sha256'],
        'pages': len(page_numbers),
        'methods': dict(Counter(page.get('method', 'uploaded text') for page in result['pages'])),
        'sampled_evidence': len(result['evidence']),
        'valid_references': all(evidence['page'] in page_numbers and bool(evidence['quote']) for evidence in result['evidence']),
        'candidate_fields': sorted(result['features']),
        'domain_candidates': {name: domain['evidence_count'] for name, domain in result['domains'].items()},
        'structured_outline': {
            'heading_pages': {kind: sorted({section['page'] for section in outline['sections']
                                           if section['kind'] == kind})
                              for kind in sorted({section['kind'] for section in outline['sections']})},
            'visit_reference_count': len(outline['visits']),
            'undetected_headings': outline['undetected_headings'],
            'quotes_match_extracted_lines': all(text_lines[page][line - 1].strip().startswith(quote)
                                                for page, line, quote in locations),
        },
        'elapsed_seconds': round(time.monotonic() - start, 3),
        'scope': 'Operational extraction audit. Candidate counts do not establish clinical accuracy.',
    }
    body = json.dumps(record, indent=2, allow_nan=False) + '\n'
    with args.output.open('x', encoding='utf-8') as stream:
        stream.write(body)
    print(body, end='')


if __name__ == '__main__':
    main()
