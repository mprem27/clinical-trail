"""Describe the Workbench's subject datasets in Define-XML 2.1."""
import csv
from datetime import datetime
from io import StringIO
from xml.etree.ElementTree import Element, SubElement, indent, tostring

from ..config import PROJECT_ROOT


SUBJECT_METADATA = PROJECT_ROOT / 'configs' / 'clinical_subject_variables.csv'
DATASET_STANDARDS = {
    'DM': ('SDTMIG', '3.4', 'Demographics', 'Tabulation', 'SPECIAL PURPOSE'),
    'ADSL': ('ADaMIG', '1.2', 'Subject-Level Analysis Dataset', 'Analysis', 'SUBJECT LEVEL ANALYSIS DATASET'),
}


def _description(parent: Element, text: str) -> None:
    description = SubElement(parent, 'Description')
    SubElement(description, 'TranslatedText', {'xml:lang': 'en'}).text = text


def subject_define_xml(dataset: str, study_id: str, table: bytes, generated_at: datetime) -> bytes:
    standard, version, label, purpose, group_class = DATASET_STANDARDS[dataset]
    reader = csv.DictReader(StringIO(table.decode('utf-8'), newline=''))
    with SUBJECT_METADATA.open(encoding='utf-8', newline='') as source:
        variables = [row for row in csv.DictReader(source) if row['dataset'] == dataset]
    if reader.fieldnames != [variable['variable'] for variable in variables]:
        raise ValueError('Output columns do not match the subject metadata definitions.')
    rows = list(reader)
    oid_prefix = f'{study_id}.{dataset}'
    standard_oid = f'STD.{standard}.{version}'
    xpt_filename = dataset.lower() + '.xpt'
    leaf_id = f'LF.{dataset}'
    root = Element('ODM', {
        'xmlns': 'http://www.cdisc.org/ns/odm/v1.3',
        'xmlns:def': 'http://www.cdisc.org/ns/def/v2.1',
        'xmlns:xlink': 'http://www.w3.org/1999/xlink',
        'ODMVersion': '1.3.2', 'def:Context': 'Other', 'FileType': 'Snapshot',
        'FileOID': f'CTI.{oid_prefix}', 'CreationDateTime': generated_at.isoformat(timespec='seconds'),
        'SourceSystem': 'Clinical Trial Intelligence Workbench',
    })
    study = SubElement(root, 'Study', {'OID': f'STUDY.{study_id}'})
    globals_ = SubElement(study, 'GlobalVariables')
    SubElement(globals_, 'StudyName').text = study_id
    SubElement(globals_, 'StudyDescription').text = 'Participant-data mapping draft'
    SubElement(globals_, 'ProtocolName').text = study_id
    metadata = SubElement(study, 'MetaDataVersion', {
        'OID': f'MDV.{oid_prefix}', 'Name': f'{dataset} metadata draft',
        'Description': 'Dataset metadata for the Workbench participant mapping', 'def:DefineVersion': '2.1.0',
    })
    standards = SubElement(metadata, 'def:Standards')
    SubElement(standards, 'def:Standard', {
        'OID': standard_oid, 'Name': standard, 'Version': version, 'Type': 'IG', 'Status': 'Final',
    })
    group_attributes = {
        'OID': f'IG.{dataset}', 'Name': dataset, 'SASDatasetName': dataset, 'Purpose': purpose,
        'Repeating': 'No', 'IsReferenceData': 'No', 'def:Structure': 'One record per participant',
        'def:StandardOID': standard_oid, 'def:ArchiveLocationID': leaf_id,
    }
    if dataset == 'DM':
        group_attributes['Domain'] = 'DM'
    group = SubElement(metadata, 'ItemGroupDef', group_attributes)
    _description(group, label)

    for order, variable in enumerate(variables, 1):
        name = variable['variable']
        attributes = {'ItemOID': f'IT.{dataset}.{name}', 'OrderNumber': str(order),
                      'Mandatory': variable['mandatory']}
        if name == 'USUBJID':
            attributes['KeySequence'] = '1'
        if variable['origin'] == 'Derived':
            attributes['MethodOID'] = f'MT.{dataset}.{name}'
        SubElement(group, 'ItemRef', attributes)
    SubElement(group, 'def:Class', {'Name': group_class})
    leaf = SubElement(group, 'def:leaf', {'ID': leaf_id, 'xlink:href': xpt_filename})
    SubElement(leaf, 'def:title').text = xpt_filename

    for variable in variables:
        name = variable['variable']
        width = max(1, max((len(row[name].encode('utf-8')) for row in rows), default=0))
        attributes = {'OID': f'IT.{dataset}.{name}', 'Name': name, 'SASFieldName': name,
                      'DataType': variable['type'], 'Length': str(width if variable['type'] == 'text' else 8)}
        if name == 'TRTSDT':
            attributes['def:DisplayFormat'] = 'DATE9.'
        item = SubElement(metadata, 'ItemDef', attributes)
        _description(item, variable['label'])
        origin = SubElement(item, 'def:Origin', {'Type': variable['origin']})
        _description(origin, variable['source'])
    for variable in variables:
        if variable['origin'] == 'Derived':
            name = variable['variable']
            method = SubElement(metadata, 'MethodDef', {'OID': f'MT.{dataset}.{name}',
                                                       'Name': f'Derive {name}', 'Type': 'Computation'})
            _description(method, variable['source'])
    indent(root)
    return tostring(root, encoding='utf-8', xml_declaration=True)
