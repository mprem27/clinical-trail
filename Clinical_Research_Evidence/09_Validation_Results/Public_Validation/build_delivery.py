"""Package the updated v5.3.1 app and IEEE sources from verified inputs."""

from hashlib import sha256
import json
from pathlib import Path
from shutil import copyfile
from zipfile import ZIP_DEFLATED, ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
PROJECT = ROOT/'Clinical-5.3.1'
PAPER = ROOT/'ICAAIC_198_V5.3.1_Public_Validation_LaTeX'
PREFIX = 'Clinical-Trial-Intelligence-Workbench-v5.3.1/'
EVIDENCE = ROOT/'V5.3.1_Review_Evidence'
PROJECT_EXTRA = (
    'README.md', 'backend/app/v521_routes.py', 'frontend/src/api.ts',
    'frontend/src/components/ReviewerValidation.tsx', 'examples/v531/public-validation-summary.json',
    'docs/v5.3.1-public-validation-run-guide.md', 'tests/test_v530_release.py',
)
LOCAL_ONLY = {'Willigers_Expert_Scores.csv', 'willigers-public-consensus-local.csv'}


def check(zip_path):
    with ZipFile(zip_path) as zipped:
        assert zipped.testzip() is None
        assert len(set(zipped.namelist())) == len(zipped.namelist())
        assert all(name.split('/')[-1] not in {'.env', 'hf_token'} for name in zipped.namelist())
    print(f'{zip_path.name} verified ({zip_path.stat().st_size:,} bytes)')


def lightweight_evidence():
    files = [path for path in HERE.glob('*') if path.is_file() and path.suffix in {'.py','.md','.json'}]
    files += [path for path in (HERE/'deliverables').glob('*') if path.name not in LOCAL_ONLY]
    files += [path for path in (HERE/'results').glob('*')
              if path.is_file() and path.name not in LOCAL_ONLY and path.suffix in {'.json','.csv','.joblib'}]
    return files


def pack_project():
    files = {name: PROJECT/name for name in PROJECT_EXTRA}
    for path in (PROJECT/'frontend/dist').rglob('*'):
        if path.is_file():
            files[path.relative_to(PROJECT).as_posix()] = path
    for path in lightweight_evidence():
        files[path.relative_to(ROOT).as_posix()] = path
    for relpath in ('frozen-review-policy.json','independent-results.json','registry-cohort-candidates.json',
                    'additional_exposed_ids.csv','verified-independent/baseline.json'):
        files['V5.3.1_Review_Evidence/'+relpath] = EVIDENCE/relpath
    prior_audit = ROOT/'Clinical_Research_Evidence/08_Extracted_Research_Data/expert-score-version-audit.json'
    files[prior_audit.relative_to(ROOT).as_posix()] = prior_audit
    path = ROOT/'Clinical-5.3.1-Public-Validation.zip'
    hashes = {}
    with ZipFile(ROOT/'Clinical-5.3.1-Research-Evidence.zip') as prior, ZipFile(path,'w',ZIP_DEFLATED,compresslevel=2) as out:
        for item in prior.infolist():
            name = item.filename.removeprefix(PREFIX)
            if name in files or name=='SHA256SUMS.txt' or name.startswith('frontend/dist/'):
                continue
            data = prior.read(item)
            hashes[name] = sha256(data).hexdigest()
            out.writestr(item,data)
        for name, item in files.items():
            data = item.read_bytes()
            hashes[name] = sha256(data).hexdigest()
            out.writestr(PREFIX+name,data)
        out.writestr(PREFIX+'SHA256SUMS.txt',''.join(f'{value}  {name}\n' for name,value in sorted(hashes.items())))
    check(path)


def pack_paper():
    for old,new in (('main.pdf','IEEE_Revised_Submission.pdf'),('changes.pdf','IEEE_Revised_With_Changes.pdf')):
        copyfile(PAPER/old,PAPER/new)
    copyfile(EVIDENCE/'evidence-paper-build/main.pdf',PAPER/'IEEE_Original_Backup.pdf')
    for name in ('IEEE_Reviewer_Comment_Mapping.md','IEEE_Manuscript_Change_Log.md','IEEE_Pending_Results_Working_Draft.md'):
        copyfile(HERE/name,PAPER/name)
    original = Path(r'P:\Final_Year_Project\Accepted\ieee doc accepted.docx')
    if original.is_file():
        copyfile(original,PAPER/'IEEE_Original_Accepted.docx')
    path = ROOT/'ICAAIC_198_V5.3.1_Public_Validation_LaTeX.zip'
    with ZipFile(path,'w',ZIP_DEFLATED) as out:
        for item in sorted(PAPER.rglob('*')):
            if item.is_file() and (item.parent.name=='figures' or item.name.startswith('IEEE_') or item.suffix=='.tex'):
                out.write(item,item.relative_to(ROOT).as_posix())
    check(path)


def pack_evidence():
    path = ROOT/'Clinical_Research_Evidence_Public_Validation.zip'
    with ZipFile(path,'w',ZIP_DEFLATED) as out:
        for file in lightweight_evidence():
            out.write(file,file.relative_to(ROOT).as_posix())
        manifests = [*json.loads((HERE/'source-manifest.json').read_text(encoding='utf-8')),
                     json.loads((HERE/'aact-source-manifest.json').read_text(encoding='utf-8'))]
        for item in manifests:
            license_ = item.get('license','').lower()
            allowed = license_ == 'cc-by-4.0' or 'creativecommons.org/licenses/by/4.0' in license_
            if allowed and item.get('file_path'):
                file = HERE/item['file_path']
                out.write(file,file.relative_to(ROOT).as_posix())
    check(path)


if __name__=='__main__':
    pack_paper()
    pack_evidence()
    pack_project()
