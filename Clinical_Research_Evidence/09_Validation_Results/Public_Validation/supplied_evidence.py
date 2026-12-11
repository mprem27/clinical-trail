"""Verify and deduplicate the documents supplied in DATA.zip."""

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
from zipfile import ZipFile

import pymupdf
from collect import ROOT, verify


def inventory(source):
    seen = {}
    for entry in sorted(ROOT.glob('sources/**/*')):
        if entry.is_file() and 'supplied' not in entry.relative_to(ROOT).parts:
            seen[hashlib.sha256(entry.read_bytes()).hexdigest()] = entry.relative_to(ROOT).as_posix()
    output = []
    with ZipFile(source) as archive:
        for member in archive.infolist():
            if member.is_dir():
                continue
            name = PurePosixPath(member.filename).name
            payload = archive.read(member)
            kind = name.rsplit('.', 1)[-1].lower()
            title = verify(payload, kind)
            row = {'archive_member': member.filename, 'title': title, 'bytes': len(payload),
                   'sha256': hashlib.sha256(payload).hexdigest(), 'source_url': None,
                   'license': 'Source-specific rights; retained for local review.'}
            if kind == 'pdf':
                with pymupdf.open(stream=payload, filetype='pdf') as document:
                    row['pages'] = document.page_count
                    row['first_page_identification'] = ' '.join(document[0].get_text().split())[:230]
            if row['sha256'] in seen:
                row.update(status='duplicate', file_path=seen[row['sha256']])
            else:
                destination = ROOT / 'sources' / 'supplied' / name
                destination.parent.mkdir(exist_ok=True)
                destination.write_bytes(payload)
                row.update(status='verified', file_path=destination.relative_to(ROOT).as_posix())
                seen[row['sha256']] = row['file_path']
            output.append(row)
    (ROOT / 'supplied-evidence-manifest.json').write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'{len(output)} verified supplied documents, {sum(row["status"] == "duplicate" for row in output)} duplicates.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('zip', type=Path)
    inventory(parser.parse_args().zip)
