"""Create the v5.3.1 reviewer follow-up archives from the verified release and results."""

from hashlib import sha256
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

HERE=Path(__file__).resolve().parent
PROJECT=HERE.parent
ROOT=PROJECT.parent
FORMS=ROOT/'outputs/cti-reviewer-forms'
PAPER=ROOT/'ICAAIC_198_V5.3.1_Capacity_PCI_LaTeX'
PREFIX='Clinical-Trial-Intelligence-Workbench-v5.3.1/'


def verify(path):
    with ZipFile(path) as archive:
        assert archive.testzip() is None
        assert len(set(archive.namelist()))==len(archive.namelist())
        assert not any(name.endswith('/.env') for name in archive.namelist())
    print(f'{path.name}, {path.stat().st_size:,} bytes, integrity verified.')


def package_review():
    forms={f'reviewer_validation/forms/{file.name}':file for file in FORMS.glob('*.xlsx')}
    names={p.relative_to(PROJECT).as_posix():p for p in HERE.iterdir()
           if p.is_file() and p.suffix in ('.py','.md','.html')}
    evidence={p.relative_to(PROJECT).as_posix():p for p in (HERE/'results').iterdir()
              if p.is_file() and p.suffix in ('.csv','.json','.jsonl','.joblib')}
    selected={**names,**evidence,**forms,'README.md':PROJECT/'README.md'}
    assert len(forms)==3
    path=ROOT/'Clinical-5.3.1-Reviewer-Validation.zip'
    hashes={}
    with ZipFile(ROOT/'Clinical-5.3.1-Public-Validation.zip') as base, ZipFile(path,'w',ZIP_DEFLATED,compresslevel=2) as release:
        for item in base.infolist():
            name=item.filename.removeprefix(PREFIX)
            if name in selected or name=='SHA256SUMS.txt':
                continue
            payload=base.read(item)
            hashes[name]=sha256(payload).hexdigest()
            release.writestr(item,payload)
        for name,file in selected.items():
            payload=file.read_bytes()
            hashes[name]=sha256(payload).hexdigest()
            release.writestr(PREFIX+name,payload)
        release.writestr(PREFIX+'SHA256SUMS.txt',''.join(f'{hash_}  {name}\n' for name,hash_ in sorted(hashes.items())))
    verify(path)


def package_manuscript():
    path=ROOT/'ICAAIC_198_V5.3.1_Capacity_PCI_LaTeX.zip'
    with ZipFile(path,'w',ZIP_DEFLATED) as archive:
        for file in sorted(PAPER.rglob('*')):
            if file.is_file() and (file.parent.name=='figures' or file.suffix in {'.tex','.pdf','.md'}):
                archive.write(file,file.relative_to(ROOT).as_posix())
    verify(path)


def package_blinded():
    path=ROOT/'Blinded_PCI_Reviewer_Packet.zip'
    with ZipFile(path,'w',ZIP_DEFLATED) as archive:
        archive.write(HERE/'reviewer-forms.html','reviewer-forms.html')
        archive.write(FORMS/'Expert_PCI_Assessment_Form.xlsx','Expert_PCI_Assessment_Form.xlsx')
        archive.write(HERE/'results/Blinded_Protocol_Assignments.csv','Blinded_Protocol_Assignments.csv')
        archive.writestr('Read_me.txt',
            'Use the protocol URL and assignment hash from the assignment index.\n'
            'Open reviewer-forms.html to verify the downloaded PDF and record your independent assessment.\n'
            'Return your CSV to the study coordinator and keep the submitted ratings private.\n')
    verify(path)


if __name__=='__main__':
    package_manuscript()
    package_blinded()
    package_review()
