"""Apply a targeted camera-ready revision to the latest LaTeX manuscript."""

import argparse
import json
from pathlib import Path
import re
import shutil

ROOT = Path(__file__).resolve().parents[2]
CURRENT = ROOT / 'outputs/cti-public-evidence/manuscript'


def pct(value):
    return f'{100*value:.1f}\\%'


def load(path):
    return json.loads(path.read_text(encoding='utf-8'))


def replace_line(text, prefix, replacement):
    lines = text.splitlines(keepends=True)
    matches = [i for i, line in enumerate(lines) if line.startswith(prefix)]
    if len(matches) != 1:
        raise ValueError(f'Expected one source line for {prefix!r}, got {len(matches)}.')
    lines[matches[0]] = replacement + '\n' if replacement else ''
    return ''.join(lines)


def replace_block(text, start, end, replacement):
    first, last = text.index(start), text.index(end)
    if first >= last:
        raise ValueError('Unexpected source block order.')
    return text[:first] + replacement.rstrip() + '\n\n' + text[last:]


def build(out):
    temporal = load(out / 'temporal-refresh.json')
    overall, a22, a23 = temporal['results']
    protocol = load(out / 'protocol-audit.json')
    scoring = load(out / 'protocol-scoring.json')
    replay = load(out / 'risk-public-results.json')['results']
    main = [row for row in replay if row['scenario'] == 'full_feasibility' and row['policy']['method'] == 'two_stage']
    random = [row['true_alerts_known'] for row in replay if row['scenario'] == 'full_feasibility'
              and row['policy']['method'] == 'random_expected']
    fast = [row for row in replay if row['scenario'] == 'short_assessment_6h' and row['policy']['method'] == 'two_stage']
    prior = (CURRENT / 'main.tex').read_text(encoding='utf-8')
    text = prior.replace(r'\usepackage[letterpaper,top=0.62in,bottom=0.65in,left=0.62in,right=0.62in,columnsep=0.25in]{geometry}',
                         r'\usepackage[letterpaper,margin=0.75in,columnsep=0.25in]{geometry}', 1)
    text = text.replace(r'\usepackage{times}', (
        r'\usepackage{fontspec}' + '\n' +
        r'\IfFileExists{fonts/times.ttf}{'
        r'\setmainfont[Path=fonts/,BoldFont=timesbd.ttf,ItalicFont=timesi.ttf,'
        r'BoldItalicFont=timesbi.ttf]{times.ttf}}{'
        r'\IfFontExistsTF{Times New Roman}{\setmainfont{Times New Roman}}{\setmainfont{TeX Gyre Termes}}}'
    ), 1)
    text = text.replace(r'\begin{document}', '\\begin{document}\n\\pagestyle{empty}', 1)
    text = text.replace(r'\vspace*{2pt}', r'\vspace*{18pt}', 1)
    text = text.replace('% Visual format follows the supplied "1(vamsifriend).pdf" reference only.',
                        '% ICAAIC 2027 camera-ready dimensions and two-column layout.', 1)
    text = replace_line(text, r'\textbf{\textit{Abstract— }}', (
        r'\textbf{\textit{Abstract— }}\textbf{We present a Clinical Trial Intelligence system that joins registry '
        r'features and protocol text for prolonged-duration prediction, descriptive complexity scoring, and '
        r'explanation. On 8,299 retrospective trials, duration MAE was 244.26 days versus 285.51 '
        r'for the median baseline ($R^2=0.0098$). At cutoff 0.50, risk sensitivity was 20.68\% '
        r'and accuracy was 94.37\%. '
        f'The independent cohort included {overall["screened"]:,} verified pre-start records. An outcome refresh '
        f'yielded {overall["exact_completions"]} exact completions for duration and {overall["resolved_risk"]:,} '
        r'resolved risk outcomes. The replay fell short of the 50\% research sensitivity target at the '
        r'modeled review capacity. Trial-level comparisons showed modest '
        r'agreement with operational complexity ratings. Expert-rated protocol revisions remain unverified.}'
    ))
    text = replace_line(text, r'\textbf{\textit{Index Terms— }}', '')
    text = replace_block(text,
        'Clinical trials involve several study-design',
        '\\section{SYSTEM ARCHITECTURE}', (
            r'Recruitment, eligibility, intervention arms, endpoints and follow-up affect trial complexity and '
            r'duration. AACT was the planned source \cite{aact}. The reported benchmark uses a frozen '
            r'ClinicalTrials.gov API acquisition \cite{ctgov}. Protocol text adds context to registry fields '
            r'\cite{kantor,markey}. Prior work has examined duration prediction and multimodal signals '
            r'\cite{wu,cho,trialbench}.' '\n\n'
            r'We evaluate an integrated system with a leakage-aware data pipeline, a transparent Protocol '
            r'Complexity Index (PCI), biomedical text processing, separate baselines and multimodal models. '
            r'The workbench exposes predictions, data quality and model-specific attributions, including SHAP '
            r'where supported \cite{shap}. A reproducible synthetic pilot checks the software before '
            r'registry evaluation \cite{release}.'
        ))
    text = replace_block(text,
        'Fig. 1 presents the proposed end-to-end architecture',
        '\\begin{figure}[H]', (
            r'Figure~\ref{fig:architecture} traces registry ingestion, schema checks, deduplication and feature '
            r'construction. The structured branch uses enrollment, trial design, arms and outcomes. The text branch '
            r'uses protocol and eligibility text. Separate baselines and fusion are compared on matched splits. '
            r'The pipeline computes PCI, duration risk and model-specific attributions.'
        ))
    concise = {
        'Finally, the processed trial information': (
            'FastAPI exposes the records and analyses to a React workbench for trial search, comparison and data quality.'
        ),
        'The proposed data-science pipeline is illustrated': (
            r'Figure~\ref{fig:pipeline} shows schema checks, harmonization, missingness analysis and feature '
            r'construction. Table~\ref{tab:features} lists the feature groups.'
        ),
        'The processed data are subsequently used': '',
        'The Protocol Complexity Index (PCI) is a research-defined': (
            'PCI is a descriptive index of protocol characteristics. Each component is normalized to [0, 1] before weighting.'
        ),
        'The resulting PCI value lies between': (
            'PCI ranges from 0 to 100. It describes the characteristics included in the index. Its relationship to duration is empirical.'
        ),
        'We compared the score weights with independently': (
            r'Willigers published pre- and post-review consensus scores for 16 studies \cite{willigers}. '
            f'We verified {protocol["protocol_pdfs"]} supplied PDFs for {protocol["unique_protocols"]} studies after '
            f'deduplicating LOGOS. {protocol["dated_after_research_window"]} revisions postdate December 2022, '
            'the reported research window. Individual rating dates were unavailable. '
            f'All six PCI inputs could be checked in {scoring["complete_same_pdf_profiles"]} supplied documents. '
            'No document was linked to an exact rated revision. The TILIA EU/EEA version 1.0 is based on global version 3.0. '
            r'For the four complete profiles, the fixed, equal and development-selected weights had '
            r'pre-review Spearman $\rho=0.40$, $0.20$ and $0.40$ (95\% bootstrap intervals $[-1,1]$).'
        ),
        '3CTN provided 243 linked operational ratings': (
            r'Across independently published 3CTN ratings \cite{ctn_reports}, the four-input PCI yielded '
            r'Spearman $\rho=-0.057$ ($n=194$) and the six-input PCI yielded $0.287$ '
            r'($n=163$, 95\% CI $0.138$--$0.430$). We tested equal and perturbed weights, '
            r'with a design-domain comparator \cite{malikova}. On 55 later records the fixed, equal and '
            r'development-selected weights yielded $\rho=0.196$, $0.138$ and $0.258$. One of 162 complete '
            r'paired trials changed category across report-period anchors. These are study-level comparisons.'
        ),
        'Fig. 4 shows how the experiments': '',
        'The original experiment design considered': '',
        'The experimental configurations are summarized': r'The matched configurations are shown in Fig.~\ref{fig:experiments} and Table~3.',
        'The structured-only model provides a reference': '',
        'The Clinical Trial Intelligence Workbench brings': (
            r'The workbench shows profiles, prediction, explanations, comparisons and field completeness '
            r'(Fig.~\ref{fig:source_dashboard}). Study CSVs label the fixed PCI '
            r'\texttt{fixed\_reference\_pci}. New prediction exports use \texttt{training\_relative\_pci}; '
            r'archived duration exports use \texttt{pci}. The reviewer evidence panel tracks dated documents and their input coverage.'
        ),
        'The workbench connects the processed data': '',
        'The trial-level bootstrap intervals quantify': (
            f'We froze models and cutoff rules and excluded previously seen IDs and aliases. Of 5,347 screened trial starts, '
            f'{overall["screened"]:,} had verified pre-start predictors. The November 28, 2026 registry refresh '
            f'resolved {overall["resolved_risk"]:,} risk outcomes, up by {overall["newly_resolved_risk"]}, '
            f'with {overall["unresolved"]:,} unresolved. On {overall["exact_completions"]} exact completions, '
            f'MAE was {overall["mae_days"]:.2f} versus {overall["median_baseline_mae_days"]:.2f} days for '
            r'the median. The paired 95\% bootstrap interval for the MAE reduction was 78.09--175.04 days. '
            f'Cohort MAEs were {a22["mae_days"]:.2f} days ($n={a22["exact_completions"]}$) and '
            f'{a23["mae_days"]:.2f} ($n={a23["exact_completions"]}$).'
        ),
        'We modeled a flag as a request': (
            r'Prespecified research budgets of 2, 5 and 10 false alerts per 100 evaluated trials '
            r'gave development cutoffs 0.65, 0.47 and 0.34 \cite{feasibility,vickers}. At 0.47 the '
            r'original temporal comparison found six false alerts among 29 known negatives. The resolved '
            r'cases overrepresent prolonged trials.'
        ),
        "We replayed Minnesota's capacity": (
            r'Minnesota reports up to two draft reviews per week with 90-minute panel discussions '
            r'\cite{feasibility,feasibility_timing}. We modeled those slots and replayed locked policies. '
            f'Two-stage screening found {main[0]["true_alerts_known"]:.0f} and {main[1]["true_alerts_known"]:.0f} '
            f'known prolonged cases in 2022 and 2023, versus random expectations of {random[0]:.1f} and {random[1]:.1f}. '
            f'Known-case sensitivity was {pct(main[0]["sensitivity_known"])} '
            f'(95\\% CI {pct(main[0]["sensitivity_known_ci95"][0])}--{pct(main[0]["sensitivity_known_ci95"][1])}) '
            f'and {pct(main[1]["sensitivity_known"])} '
            f'({pct(main[1]["sensitivity_known_ci95"][0])}--{pct(main[1]["sensitivity_known_ci95"][1])}). '
            f'False-alert bounds were 0--{main[0]["false_alerts_per_100_bounds"][1]:.2f} and '
            f'0--{main[1]["false_alerts_per_100_bounds"][1]:.2f} per 100 screened. '
            f'Perfect ranking could cover {pct(main[0]["oracle_sensitivity_known"])} and '
            f'{pct(main[1]["oracle_sensitivity_known"])}. '
            r'A separate short scenario borrowed review times from funding proposals \cite{barnett}. '
            f'At five slots per week, sensitivity was {pct(fast[0]["sensitivity_known"])} and '
            f'{pct(fast[1]["sensitivity_known"])}. '
            r'No modeled policy reached the 50\% research target.'
        ),
        'The source lacks numeric eligibility criterion counts': (
            r'Table~\ref{tab:features} lists lexical counts. The benchmark lacks numeric criterion counts and PCI '
            r'text-complexity inputs. The release preserves the frozen analyses \cite{release}. '
            r'The accompanying versioned evidence package contains the refreshed endpoints and dated-document audits \cite{finalevidence}.'
        ),
        'The retrospective acquisition used retrieval-date fields': (
            f'The refresh left {overall["unresolved"]:,} unresolved risk outcomes. Termination and withdrawal were '
            'tracked separately. Conditional metrics and bounds describe the missing outcomes. '
            'Weekly replay used recorded starts as queue arrivals. Actual review benefit and exact-version PCI agreement remain unmeasured.'
        ),
        'The proposed system is intended for research and operational analysis': (
            'The system supports research analysis. Risk and PCI outputs require interpretation, and attributions describe fitted model behavior.'
        ),
        'The acknowledgment discloses AI assistance': r'We disclose AI assistance under IEEE guidance \cite{ieee}.',
        'This paper presents a modular Clinical Trial Intelligence system': (
            f'The system links structured and text models, complexity scoring and an analyst workbench. '
            f'It improved retrospective MAE by 41.25 days with near-zero $R^2$. The independently screened '
            f'cohort yielded {overall["resolved_risk"]:,} resolved risk outcomes. Two-stage ranking captured more '
            'known prolonged trials than random selection at the same workload, and the modeled review ceiling '
            'remained limiting. Modest study-level PCI agreement and unverified rated versions limit conclusions about the weights.'
        ),
        'OpenAI Codex assisted': (
            'OpenAI Codex assisted with source auditing, analysis code, interpretation, and reviewer-related manuscript and reference edits.'
        ),
    }
    for prefix, rewritten in concise.items():
        text = replace_line(text, prefix, rewritten)
    text = text.replace(r'\bibitem{ieee}', (
        '\\bibitem{finalevidence}\n'
        r'Clinical Trial Intelligence Workbench, \textit{V5.3.1 Reviewer Validation Evidence}, Nov. 2026. '
        r'[Supplementary archive]. Available with the submission as \texttt{CTI\_Final\_Reviewer\_Evidence.zip}.'
        '\n\n' r'\bibitem{ieee}'
    ), 1)
    if len(re.findall(r'\\section\{', text)) != 12:
        raise ValueError('The twelve numbered sections must be preserved.')
    if re.findall(r'\\includegraphics[^}]*}', prior) != re.findall(r'\\includegraphics[^}]*}', text):
        raise ValueError('The existing figure files and layout references must be preserved.')
    bibliography = re.findall(r'\\bibitem\{([^}]+)\}', text)
    ordered = list(dict.fromkeys(k.strip() for group in re.findall(r'\\cite\{([^}]+)\}', text) for k in group.split(',')))
    if ordered != bibliography:
        raise ValueError(f'Reference numbering differs from first use: {ordered}')
    shutil.copytree(CURRENT / 'figures', out / 'figures', dirs_exist_ok=True)
    (out / 'Final_IEEE_Paper.tex').write_text(text, encoding='utf-8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    build(parser.parse_args().output)
