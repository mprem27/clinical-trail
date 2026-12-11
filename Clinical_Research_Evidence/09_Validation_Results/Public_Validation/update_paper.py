"""Apply the evidence-backed manuscript changes and prepare a marked copy."""

from pathlib import Path
import re
import shutil

ROOT = Path(__file__).resolve().parents[3]
BASE = ROOT / 'ICAAIC_198_V5.3.1_Evidence_LaTeX'
OUTPUT = ROOT / 'ICAAIC_198_V5.3.1_Public_Validation_LaTeX'

PCI = r"""
Independent 3CTN operational ratings yielded 243 linked oncology trial records \cite{ctn_reports}. At the reporting-period start, the four-input PCI had Spearman $\rho=-0.057$ ($n=194$, 95\% bootstrap interval $-0.193$ to $0.088$). The six-input subset had $\rho=0.287$ ($n=163$, interval $0.138$ to $0.430$) and weighted $\kappa=0.162$. The ratings cover operational factors beyond PCI, and exact rated amendments remain unverified.
""".strip()

RISK = r"""
Minnesota reports up to two draft reviews weekly, approximately five coordinating specialists and a 90-minute panel discussion \cite{feasibility,feasibility_timing}. Under assumed spare capacity of 0.5--2 reviews per 10--50 weekly screens, no development-selected cutoff met both workload limits and a 50\% sensitivity target in either cohort. The original 0.47 cutoff generated 47.15 and 45.47 alerts per 100 screened and missed 365 and 267 known prolonged trials, respectively. Unresolved outcomes limit false-alert estimates. Local spare capacity and the benefit of review remain unmeasured.
""".strip()

REFERENCES = r"""
\bibitem{ctn_reports}
Canadian Cancer Clinical Trials Network, “3CTN reports,” recruitment performance reports. Accessed: Nov. 28, 2026. [Online]. Available: \url{https://3ctn.ca/our-impact/3ctn-reports/}
""".strip()


def revised(original, highlighted=False):
    def mark(paragraph):
        return '{\\color{blue} ' + paragraph + '}' if highlighted else paragraph

    before = 'These comparisons therefore measure study-level agreement, with exact-version agreement unverified.'
    assert original.count(before) == 1
    result = original.replace(before, before + '\n\n' + mark(PCI))
    old = re.search(r'A published feasibility program reports a 90-minute panel discussion per protocol[^\n]+', result)
    assert old
    result = result[:old.start()] + mark(RISK) + result[old.end():]
    if highlighted and 'xcolor' not in result:
        result = result.replace('\\begin{document}', '\\usepackage{xcolor}\n\\begin{document}', 1)
    bib = '\\bibitem{biobert}'
    assert result.count(bib) == 1
    return result.replace(bib, REFERENCES + '\n\n' + bib)


def main():
    OUTPUT.mkdir(exist_ok=True)
    shutil.copytree(BASE / 'figures', OUTPUT / 'figures', dirs_exist_ok=True)
    baseline = BASE / 'main.tex'
    original = baseline.read_text(encoding='utf-8')
    (OUTPUT / 'main.tex').write_text(revised(original), encoding='utf-8')
    (OUTPUT / 'changes.tex').write_text(revised(original, highlighted=True), encoding='utf-8')
    shutil.copyfile(baseline, OUTPUT / 'original-v531.tex')


if __name__ == '__main__':
    main()
