"""Apply the verified locked-replay result to the existing manuscript text."""

import json
from pathlib import Path
import re
import shutil
import sys

PROJECT = Path(__file__).resolve().parents[1]
ROOT = PROJECT.parent
BASE = ROOT/'ICAAIC_198_V5.3.1_Public_Validation_LaTeX'
FINAL = ROOT/'ICAAIC_198_V5.3.1_Capacity_PCI_LaTeX'
REPORTS = ROOT/'Clinical_Research_Evidence/09_Validation_Results/Public_Validation'
HERE = Path(__file__).resolve().parent


def prepare():
    evaluation=json.loads((HERE/'results/Risk_Capacity_Results.json').read_text())
    rows=evaluation['results']
    assert len(rows)==18 and not any(row['meets_both_targets'] for row in rows)
    first,second=[point for point in rows if point['volume']==10 and point['slots']==2]
    sensitivity=f'{100*first["sensitivity"]:.1f}\\% and {100*second["sensitivity"]:.1f}\\%'
    para=(
        'Minnesota reports up to two draft reviews weekly and a 90-minute panel discussion '
        '\\cite{feasibility,feasibility_timing}. Under assumed spare capacity of 0.5--2 reviews per '
        '10--50 incoming records, no fixed cutoff met both the workload and 50\\% sensitivity targets. '
        'We then locked nine rank-based policies using development data and replayed them on the same '
        '2022 and 2023 cohorts. All policies stayed within capacity. At two reviews per ten records, '
        f'sensitivity was {sensitivity}. In 2022, even perfect ranking could cover only '
        f'{first["capacity_slots"]} of {first["positive_outcomes"]} known prolonged cases. '
        'Spare capacity and benefit in the intended workflow remain unmeasured.'
    )
    original=(BASE/'main.tex').read_text(encoding='utf-8')
    current=re.search(r'Minnesota reports up to two draft reviews weekly[^\n]+',original)
    assert current
    FINAL.mkdir(exist_ok=True)
    shutil.copytree(BASE/'figures',FINAL/'figures',dirs_exist_ok=True)
    shutil.copy2(BASE/'main.tex',FINAL/'previous-main.tex')
    shutil.copy2(BASE/'IEEE_Revised_Submission.pdf',FINAL/'IEEE_Previous_Revision.pdf')
    (FINAL/'main.tex').write_text(original[:current.start()]+para+original[current.end():],encoding='utf-8')
    annotated='{\\color{blue} '+para+'}'
    highlighted=original[:current.start()]+annotated+original[current.end():]
    if 'xcolor' not in highlighted:
        highlighted=highlighted.replace('\\begin{document}','\\usepackage{xcolor}\n\\begin{document}',1)
    (FINAL/'changes.tex').write_text(highlighted,encoding='utf-8')
    text=(REPORTS/'IEEE_Reviewer_Requirement_Coverage.md').read_text(encoding='utf-8')
    target='No candidate met modeled capacity and the sensitivity target. Local spare staffing and practical decision costs remain unmeasured.'
    assert target in text
    text=text.replace(target, 'No candidate met modeled capacity and the sensitivity target. The follow-up added nine locked rank-based policies and replayed the two previously evaluated cohorts. All policies respected the modeled capacity and none reached 50% sensitivity. Local spare staffing and real workflow value remain unmeasured.')
    target='The study-level results do not establish the fixed weights at protocol-version level.'
    text=text.replace(target,target+' A blinded collection kit now identifies 56 dated public PDF versions with SHA-256 and preserves separate development and independent evaluation assignments. Human ratings and same-PDF component abstractions are still required.')
    (FINAL/'IEEE_Reviewer_Response.md').write_text(text,encoding='utf-8')
    sys.path.insert(0,str(REPORTS))
    from render_reports import render
    render(FINAL/'IEEE_Reviewer_Response.pdf',text)
    shutil.copy2(HERE/'Pending_Manuscript_Working_Draft.md',FINAL/'Pending_Manuscript_Working_Draft.md')


if __name__=='__main__':
    prepare()
