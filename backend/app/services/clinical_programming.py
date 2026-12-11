"""Run the bundled participant-data mapping and verify the resulting artifacts."""
import csv
from datetime import date, datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory
import zipfile

from ..config import PROJECT_ROOT
from .clinical_define import SUBJECT_METADATA, subject_define_xml

MAX_BYTES = 1024 * 1024
MAX_ROWS = 5000
FIELDS = ('STUDYID', 'USUBJID', 'SUBJID', 'RFSTDTC', 'RFXSTDTC', 'AGE_YEARS',
          'SEX', 'ARMCD', 'ARM', 'ACTARMCD', 'ACTARM', 'COUNTRY')
OUTPUTS = ('dm.csv', 'dm.xpt', 'adsl.csv', 'adsl.xpt', 'participant-summary.csv', 'missing-inputs.csv', 'r-runtime.csv')
ID = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._-]{0,49}$')
ARM_CODE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_-]{0,7}$')
MAPPING = PROJECT_ROOT / 'scripts' / 'clinical_subjects.R'
TIMEOUT = 60


class ClinicalInputError(ValueError):
    pass


class ClinicalRuntimeError(RuntimeError):
    pass


def validate_subject_csv(raw: bytes) -> list[dict[str, str]]:
    if not raw or len(raw) > MAX_BYTES:
        raise ClinicalInputError('Provide a nonempty UTF-8 CSV up to 1 MiB.')
    try:
        source = csv.reader(io.StringIO(raw.decode('utf-8-sig'), newline=''), strict=True)
        header = next(source, [])
        if len(header) != len(FIELDS) or set(header) != set(FIELDS):
            raise ClinicalInputError('Use the participant template. It requires exactly the listed columns.')
        rows = []
        subjects, study_subjects = set(), set()
        for row in source:
            line = source.line_num
            if len(row) != len(FIELDS) or len(rows) >= MAX_ROWS:
                raise ClinicalInputError(f'Row {line} has the wrong number of columns or exceeds the 5,000-row limit.')
            values = dict(zip(header, (value.strip() for value in row)))
            _validate_row(values, line)
            study_subject = (values['STUDYID'], values['SUBJID'])
            if values['USUBJID'] in subjects or study_subject in study_subjects:
                raise ClinicalInputError(f'Row {line} duplicates a participant identifier.')
            if rows and values['STUDYID'] != rows[0]['STUDYID']:
                raise ClinicalInputError(f'Row {line} has another study ID. Run one study at a time.')
            subjects.add(values['USUBJID'])
            study_subjects.add(study_subject)
            rows.append(values)
    except (UnicodeDecodeError, csv.Error):
        raise ClinicalInputError('The participant CSV must be well-formed UTF-8 text.') from None
    if not rows:
        raise ClinicalInputError('The CSV needs at least one participant row.')
    return rows


def _validate_row(values: dict[str, str], line: int) -> None:
    for key in ('STUDYID', 'USUBJID', 'SUBJID'):
        if not ID.fullmatch(values[key]):
            raise ClinicalInputError(f'Row {line} needs a valid {key} identifier.')
    for key in ('RFSTDTC', 'RFXSTDTC'):
        value = values[key]
        if value:
            try:
                if date.fromisoformat(value).isoformat() != value:
                    raise ValueError
            except ValueError:
                raise ClinicalInputError(f'Row {line} needs a full calendar date or blank for {key}.') from None
    age = values['AGE_YEARS']
    if age and (not re.fullmatch(r'[0-9]{1,3}', age) or int(age) > 120):
        raise ClinicalInputError(f'Row {line} needs an integer AGE_YEARS from 0 through 120 or blank.')
    if values['SEX'] not in {'M', 'F', 'U', ''}:
        raise ClinicalInputError(f'Row {line} needs M, F, U or blank in SEX for this workflow.')
    if values['COUNTRY'] and not re.fullmatch(r'[A-Z]{3}', values['COUNTRY']):
        raise ClinicalInputError(f'Row {line} needs a three-letter uppercase COUNTRY code or blank.')
    for code, label in (('ARMCD', 'ARM'), ('ACTARMCD', 'ACTARM')):
        if bool(values[code]) != bool(values[label]):
            raise ClinicalInputError(f'Row {line} must provide both {code} and {label} together.')
        if values[code] and not ARM_CODE.fullmatch(values[code]):
            raise ClinicalInputError(f'Row {line} needs a valid {code} code with up to eight characters.')
        arm = values[label]
        if arm and (len(arm) > 100 or not arm.isascii() or not arm.isprintable() or arm[0] in '=+@-'):
            raise ClinicalInputError(f'Row {line} needs a printable text label in {label}.')


def find_rscript(configured: str) -> Path | None:
    value = configured.strip() or shutil.which('Rscript')
    if not value:
        return None
    path = Path(value)
    if path.is_absolute() and path.name.lower() in {'rscript', 'rscript.exe'} and path.is_file():
        return path
    return None


def build_subject_bundle(raw: bytes, rscript: Path, r_library: str = '') -> tuple[bytes, dict]:
    rows = validate_subject_csv(raw)
    runtime_keys = ('PATH', 'TEMP', 'TMP', 'TMPDIR', 'HOME', 'USERPROFILE')
    if os.name == 'nt':
        # Native R needs Windows system and processor metadata when starting with a fresh environment.
        runtime_keys += ('SYSTEMROOT', 'WINDIR', 'APPDATA', 'LOCALAPPDATA', 'OS',
                         'NUMBER_OF_PROCESSORS', 'PROCESSOR_ARCHITECTURE')
    else:
        runtime_keys += ('LANG', 'LC_ALL', 'LC_CTYPE')
    env = {key: os.environ[key] for key in runtime_keys if key in os.environ}
    if r_library.strip():
        env['R_LIBS_USER'] = str(Path(r_library).resolve())
    with TemporaryDirectory(prefix='cti-subject-map-') as temporary:
        root = Path(temporary)
        input_path = root / 'subject-input.csv'
        with input_path.open('w', encoding='utf-8', newline='') as stream:
            writer = csv.DictWriter(stream, fieldnames=FIELDS)
            writer.writeheader()
            writer.writerows(rows)
        try:
            subprocess.run([str(rscript), '--vanilla', str(MAPPING), str(input_path), str(root), str(SUBJECT_METADATA)],
                           cwd=root, env=env, check=True, capture_output=True, timeout=TIMEOUT)
        except subprocess.TimeoutExpired:
            raise ClinicalRuntimeError('The local R transformation exceeded its time limit.') from None
        except subprocess.CalledProcessError as exc:
            if b'CTI_LIBRARY_UNAVAILABLE' in exc.stderr:
                raise ClinicalRuntimeError('The selected R library needs haven and admiral.') from None
            raise ClinicalRuntimeError('R could not produce and verify both transport datasets.') from None
        except OSError:
            raise ClinicalRuntimeError('The configured Rscript could not be started.') from None
        result = {}
        for name in OUTPUTS:
            path = root / name
            if not path.is_file() or not 0 < path.stat().st_size <= 4 * MAX_BYTES:
                raise ClinicalRuntimeError('R returned an incomplete or oversized export.')
            result[name] = path.read_bytes()

    generated_at = datetime.now(timezone.utc)
    try:
        for dataset in ('DM', 'ADSL'):
            stem = dataset.lower()
            result[f'{stem}-define.xml'] = subject_define_xml(dataset, rows[0]['STUDYID'], result[f'{stem}.csv'], generated_at)
    except (ValueError, KeyError, OSError):
        raise ClinicalRuntimeError('The exports could not be matched to their dataset metadata.') from None

    manifest = {
        'workflow': 'Participant demographics and subject-level analysis mapping draft',
        'scope': 'Local subject mapping, SAS transport verification and Define-XML for research review.',
        'created_at': generated_at.isoformat(),
        'input_sha256': hashlib.sha256(raw).hexdigest(),
        'rows': len(rows),
        'r_program_sha256': hashlib.sha256(MAPPING.read_bytes()).hexdigest(),
        'variable_metadata_sha256': hashlib.sha256(SUBJECT_METADATA.read_bytes()).hexdigest(),
        'transport_version': 5,
        'define_xml': {'version': '2.1.0', 'context': 'Other', 'protocol_label_source': 'Input STUDYID'},
        'descriptive_outputs': {
            'participant-summary.csv': 'Observed participants overall and by supplied planned treatment arm. '
                                       'Missing age is excluded from mean, sample SD and type-7 quartiles.',
            'missing-inputs.csv': 'Flags input missingness by de-identified subject. No values are imputed.',
        },
        'derivations': {
            'DM.DOMAIN': 'Constant DM for the mapped demographics dataset.',
            'DM.AGE': 'Numeric input AGE_YEARS. Missing age remains missing.',
            'DM.AGEU': 'YEARS for observed AGE_YEARS.',
            'ADSL.TRT01P': 'Copied from supplied planned treatment label ARM.',
            'ADSL.TRT01A': 'Copied from supplied actual treatment label ACTARM.',
            'ADSL.TRTSDT': 'Derived in admiral from full RFXSTDTC. No date component imputation.',
        },
        'files': {name: hashlib.sha256(data).hexdigest() for name, data in result.items()},
    }
    bundle = io.BytesIO()
    with zipfile.ZipFile(bundle, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        for name, data in result.items():
            archive.writestr(name, data)
        archive.writestr('manifest.json', json.dumps(manifest, indent=2, allow_nan=False) + '\n')
    return bundle.getvalue(), manifest
