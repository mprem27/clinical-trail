"""Run the local R1 benchmark, workload, PCI, and regulatory checks."""

import argparse
import json
from pathlib import Path

from import_r1_evidence import DEFAULT, sha256_file
from r1_pci import compare
from r1_regulatory import audit
from r1_risk_models import run


REFERENCE = Path(__file__).resolve().parent/'r1_reference'


def evaluate(data, reference, out):
    out.mkdir(parents=True,exist_ok=True)
    receipt = json.loads((data/'import-receipt.json').read_text(encoding='utf-8'))
    metadata = {'input':receipt,
                'reference_sha256':{p.name:sha256_file(p) for p in sorted(reference.iterdir()) if p.is_file()},
                'registry_release':json.loads((data/'registry/release.json').read_text(encoding='utf-8')),
                'model_usage':{'active':'existing frozen released risk model',
                               'offline_candidates':['structured_logistic','structured_text_logistic'],
                               'selection_metric':'average precision on resolved 2021 outcomes',
                               'outcome_rule':'verified duration > 1105 days'},
                'risk':run(data,out,reference/'Refreshed_Cohort_Scores.csv'),
                'pci':compare(data,reference/'pci-study-level-anchors.csv',reference/'pci-public-weight-lock.json',
                              reference/'pci-paired-version-robustness.csv',out),
                'regulatory':audit(data,out)}
    (out/'R1_Analysis_Summary.json').write_text(json.dumps(metadata,indent=2,allow_nan=False)+'\n',encoding='utf-8')
    return metadata


if __name__ == '__main__':
    arguments = argparse.ArgumentParser(description=__doc__)
    arguments.add_argument('--data',type=Path,default=DEFAULT)
    arguments.add_argument('--reference',type=Path,default=REFERENCE)
    arguments.add_argument('--output',type=Path,required=True)
    args = arguments.parse_args()
    print(json.dumps(evaluate(args.data,args.reference,args.output),indent=2,allow_nan=False))
