"""Download only the tables needed to replay the reviewer benchmark."""

import argparse
import json
from pathlib import Path


SOURCE = 'anamnesis-data/clinical_trials_history'
REVISION = '3ed2eaf4a29e318030e95da1dd7b5b664fe9db12'
TABLES = ('core', 'arm_groups', 'interventions', 'conditions', 'phases',
          'primary_outcomes', 'secondary_outcomes', 'locations', 'id_aliases', 'documents')


def main():
    from huggingface_hub import snapshot_download

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    args = parser.parse_args()
    manifest = args.directory / 'acquisition.json'
    if manifest.exists() and json.loads(manifest.read_text(encoding='utf-8'))['revision'] != REVISION:
        raise ValueError('Use a separate directory for this pinned revision.')
    snapshot_download(SOURCE, repo_type='dataset', revision=REVISION, token=True,
                      local_dir=args.directory, allow_patterns=[f'{table}/*.parquet' for table in TABLES])
    files = {table: len(list((args.directory / table).glob('*.parquet'))) for table in TABLES}
    if not all(files.values()):
        raise RuntimeError('Download did not return every required registry table.')
    state = {'source': SOURCE, 'revision': REVISION, 'files_by_table': files}
    temporary = manifest.with_suffix('.tmp')
    temporary.write_text(json.dumps(state, indent=2) + '\n', encoding='utf-8')
    temporary.replace(manifest)
    print(f'Acquired {sum(files.values())} files from pinned revision {REVISION}.')


if __name__ == '__main__':
    main()
