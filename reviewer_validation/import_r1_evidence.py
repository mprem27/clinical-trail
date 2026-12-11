"""Install the original R1 bundle locally after checking every archived file."""

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import stat
import tempfile
import zipfile


DEFAULT = Path(__file__).resolve().parents[1] / 'research_data' / 'r1-2026-11-29'


def sha256_file(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def safe_member(info):
    name = info.filename
    path = PurePosixPath(name)
    if (not path.parts or path.is_absolute() or '\\' in name or ':' in name or
            any(part in ('.', '..') or part.rstrip(' .') != part or
                part.split('.')[0].upper() in {'CON','NUL','AUX','PRN',*(f'COM{i}' for i in range(1,10)),*(f'LPT{i}' for i in range(1,10))}
                for part in name.rstrip('/').split('/')) or
            stat.S_ISLNK(info.external_attr >> 16)):
        raise ValueError(f'Unsafe ZIP member: {name!r}')
    return name


def extract(archive_path, destination):
    output = destination.resolve()
    if output.exists():
        raise FileExistsError(f'{output} already exists. Use a new destination or verify the installed data.')
    output.parent.mkdir(parents=True, exist_ok=True)
    archive_hash = sha256_file(archive_path)
    with zipfile.ZipFile(archive_path) as archive:
        names = {}
        for item in archive.infolist():
            name = safe_member(item)
            if name.casefold().rstrip('/') in names:
                raise ValueError(f'Duplicate ZIP member: {name!r}')
            names[name.casefold().rstrip('/')] = item
        checksums = {}
        for row in archive.read('SHA256SUMS.txt').decode('utf-8-sig').splitlines():
            match = re.fullmatch(r'([a-f0-9]{64})  (.+)', row)
            if not match or match[2] in checksums:
                raise ValueError('Invalid or repeated file in SHA256SUMS.txt')
            checksums[match[2]] = match[1]
        entries = [item for item in archive.infolist() if not item.is_dir()]
        if {x.filename for x in entries} - {'SHA256SUMS.txt'} != set(checksums):
            raise ValueError('Archive files and the checksum manifest do not match.')
        with tempfile.TemporaryDirectory(prefix='.r1-verify-', dir=output.parent) as temp:
            stage = Path(temp) / 'verified'
            stage.mkdir()
            for entry in entries:
                path = stage / entry.filename
                path.parent.mkdir(parents=True, exist_ok=True)
                digest = hashlib.sha256()
                with archive.open(entry) as incoming, path.open('xb') as outgoing:
                    for piece in iter(lambda: incoming.read(1024 * 1024), b''):
                        digest.update(piece)
                        outgoing.write(piece)
                if entry.filename in checksums and digest.hexdigest() != checksums[entry.filename]:
                    raise ValueError(f'Checksum failed for {entry.filename}')
            receipt = {'archive': archive_path.name, 'archive_sha256': archive_hash,
                       'verified_payload_files': len(checksums), 'archive_members': len(entries),
                       'uncompressed_bytes': sum(x.file_size for x in entries)}
            (stage / 'import-receipt.json').write_text(json.dumps(receipt, indent=2)+'\n', encoding='utf-8')
            stage.rename(output)
    return receipt


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    parser.add_argument('--destination', type=Path, default=DEFAULT)
    args = parser.parse_args()
    print(json.dumps(extract(args.archive, args.destination), indent=2))
