"""Check a Workbench participant export against a local CDISC Define-XML XSD."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree
from zipfile import ZipFile


ODM = '{http://www.cdisc.org/ns/odm/v1.3}'
DEFINE = '{http://www.cdisc.org/ns/def/v2.1}'
XLINK = '{http://www.w3.org/1999/xlink}'
MAX_MEMBER_BYTES = 4 * 1024 * 1024


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path, help='ZIP downloaded from Clinical Programming')
    parser.add_argument('--schema', required=True, type=Path, help='Local CDISC define2-1-0.xsd entry point')
    args = parser.parse_args()
    try:
        import pyreadstat
        import xmlschema
    except ImportError:
        parser.exit(2, 'Run this check in the local CORE environment with xmlschema and pyreadstat installed.\n')

    schema = xmlschema.XMLSchema(args.schema.resolve(), allow='local', defuse='always')
    with ZipFile(args.archive) as archive, TemporaryDirectory(prefix='cti-verify-define-') as folder:
        def read_entry(name: str) -> bytes:
            entry = archive.getinfo(name)
            if not 0 < entry.file_size <= MAX_MEMBER_BYTES:
                raise ValueError(f'Invalid size for {name}.')
            return archive.read(entry)

        manifest = json.loads(read_entry('manifest.json'))
        mapping = {'dm.csv', 'dm.xpt', 'dm-define.xml', 'adsl.csv', 'adsl.xpt', 'adsl-define.xml', 'r-runtime.csv'}
        summary = {'participant-summary.csv', 'missing-inputs.csv'}
        expected = set(manifest['files'])
        if expected not in (mapping, mapping | summary) or sorted(archive.namelist()) != sorted(expected | {'manifest.json'}):
            raise ValueError('The archive does not contain the expected participant mapping files.')
        files = {name: read_entry(name) for name in expected}
        for name, data in files.items():
            if sha256(data).hexdigest() != manifest['files'][name]:
                raise ValueError(f'The checksum of {name} differs from the manifest.')

        outcomes = []
        for stem in ('dm', 'adsl'):
            xml = files[f'{stem}-define.xml']
            schema.validate(xml, use_location_hints=False)
            root = ElementTree.fromstring(xml)
            xpt_name = f'{stem}.xpt'
            leaf = root.find(f'.//{DEFINE}leaf')
            if root.get(f'{DEFINE}Context') != 'Other' or leaf is None or leaf.get(f'{XLINK}href') != xpt_name:
                raise ValueError(f'{stem} metadata does not point to its research transport dataset.')
            xpt_path = Path(folder) / xpt_name
            xpt_path.write_bytes(files[xpt_name])
            _, transport = pyreadstat.read_xport(xpt_path, metadataonly=True)
            variables = root.findall(f'.//{ODM}ItemDef')
            names = [variable.attrib['Name'] for variable in variables]
            labels = [variable.findtext(f'{ODM}Description/{ODM}TranslatedText') for variable in variables]
            widths = {variable.attrib['Name']: int(variable.attrib['Length']) for variable in variables}
            if (names != transport.column_names or labels != transport.column_labels or
                    widths != transport.variable_storage_width):
                raise ValueError(f'{stem} metadata does not match the transport names, labels and widths.')
            outcomes.append({'dataset': stem.upper(), 'variables': len(names), 'schema_valid': True,
                             'xpt_sha256': sha256(files[xpt_name]).hexdigest(), 'xml_sha256': sha256(xml).hexdigest()})
        print(json.dumps({'rows': manifest['rows'], 'datasets': outcomes}, indent=2))


if __name__ == '__main__':
    main()
