"""Build the targeted LaTeX revision and reviewer response from result files."""

import argparse
from pathlib import Path
import json
import shutil

from public_evidence_risk import ROOT, PRIOR


BASE = ROOT / 'ICAAIC_198_V5.3.1_Submission_LaTeX'
OLD_RESPONSE = PRIOR.parent / 'IEEE_Reviewer_Requirement_Coverage.md'


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8'))


def write(path, content):
    path.write_text(content.rstrip() + '\n', encoding='utf-8')


def replace_paragraph(text, prefix, new):
    lines = text.splitlines(keepends=True)
    matches = [i for i, line in enumerate(lines) if line.startswith(prefix)]
    if len(matches) != 1:
        raise ValueError(f'Expected one manuscript paragraph starting with {prefix!r}.')
    lines[matches[0]] = new + '\n'
    return ''.join(lines)


def percent(value):
    return f'{100 * value:.1f}\\%'


def manuscript(out, data):
    paper = out / 'manuscript'
    paper.mkdir(exist_ok=True)
    shutil.copytree(BASE / 'figures', paper / 'figures', dirs_exist_ok=True)
    original = (BASE / 'main.tex').read_text(encoding='utf-8')
    a, b, c, d, hold, selected, stability = data
    n = hold['n_complete_six']
    fixed, equal, fitted = (hold['comparisons'][key]['spearman'] for key in ['fixed', 'equal', selected])
    ci_low, ci_high = hold['comparisons']['fixed']['spearman_ci95']
    stable = stability['3ctn']
    revised = replace_paragraph(original, 'Independent 3CTN operational ratings yielded', (
        r'3CTN provided 243 linked operational ratings \cite{ctn_reports}. At period start, separate '
        r'complete-case samples yielded Spearman $\rho=-0.057$ ($n=194$, four inputs) and $0.287$ '
        r'($n=163$, six inputs, interval $0.138$ to $0.430$, $\kappa=0.162$). We tested equal and '
        r'perturbed weights and an alternative based on design domains \cite{malikova}. '
        rf'In {n} later complete records, $\rho$ was {fixed:.2f} with fixed weights (95\% interval '
        f'{ci_low:.2f} to {ci_high:.2f}), {equal:.2f} with equal weights and {fitted:.2f} with weights '
        f'selected using earlier reports. {stable["category_changes"]} of {stable["paired_complete_n"]} paired '
        'trials changed category across reporting-period boundaries. Rated protocol revisions remain unverified.'
    ))
    revised = replace_paragraph(revised, 'The published Minnesota feasibility workflow reports', (
        "We replayed Minnesota's capacity of two weekly feasibility reviews with 90-minute discussions "
        r'\cite{feasibility,feasibility_timing} on the 2022 and 2023 cohorts with development-locked policies. '
        f'Two-stage selection identified {a["true_alerts_known"]:.0f} of {a["known_prolonged"]} and '
        f'{b["true_alerts_known"]:.0f} of {b["known_prolonged"]} known prolonged trials, respectively. '
        f'Random selection expected {a["expected_random"]:.1f} and {b["expected_random"]:.1f} detections '
        'at the same workloads. The weekly limits could cover at most '
        f'{percent(a["oracle_sensitivity_known"])} and {percent(b["oracle_sensitivity_known"])} of '
        r'known cases. At five briefs per week in a separate short-assessment scenario \cite{barnett}, '
        f'two-stage sensitivity was {percent(c["sensitivity_known"])} and {percent(d["sensitivity_known"])}. '
        r'No policy reached 50\%. Unresolved outcomes widened precision and false-alert bounds.'
    ))
    revised = replace_paragraph(revised, 'The retrospective source includes completed trials', (
        'The retrospective acquisition used retrieval-date fields, which can change after trial start. '
        'Planned enrollment requires an estimated value. The independent cohort excluded previously acquired '
        'completed trials, leaving 3,009 unresolved risk labels and enriching the resolved subset for prolonged trials. '
        'Duration metrics use exact completions. The replay used recorded starts as queue arrivals. '
        'Clinical utility remains unmeasured. The PCI analysis is limited by small expert samples and '
        'unverified rated revisions.'
    ))
    revised = revised.replace(r'\bibitem{biobert}', (
        '\\bibitem{malikova}\n'
        r'M. A. Malikova, “Optimization of protocol design: A path to efficient, lower cost clinical trial execution,” '
        r'\textit{Future Sci. OA}, vol. 2, no. 1, Art. no. FSO89, 2016, doi: 10.4155/fso.15.89.'
        '\n\n' r'\bibitem{biobert}'
    ), 1)
    revised = revised.replace(r'\bibitem{ieee}', (
        '\\bibitem{barnett}\n'
        r'A. G. Barnett \textit{et al.}, “Streamlined research funding using short proposals and accelerated '
        r'peer review: An observational study,” \textit{BMC Health Serv. Res.}, vol. 15, Art. no. 55, 2015, '
        'doi: 10.1186/s12913-015-0721-7.\n\n' r'\bibitem{ieee}'
    ), 1)
    revised = revised.replace(r'\begin{thebibliography}{99}', (
        '\\begin{thebibliography}{99}\n'
        '\\setlength{\\itemsep}{1pt}\\setlength{\\parsep}{0pt}'
    ), 1)
    write(paper / 'main.tex', revised)


def responses(out, data):
    a, b, c, d, hold, selected, stability = data
    n = hold['n_complete_six']
    fixed, equal, alternative = (hold['comparisons'][key] for key in ['fixed', 'equal', selected])
    robust = stability['3ctn']
    old = OLD_RESPONSE.read_text(encoding='utf-8')
    lines = [
        '# Response to reviewers for ICAAIC 198',
        '',
        'The revised manuscript addresses all 11 comments. Nine are fully addressed by the verified evidence '
        'and revisions below. The risk operating point and exact-version PCI assessment remain partially resolved.',
        '',
    ]
    for line in old.splitlines()[3:]:
        if line.startswith('2. **Risk sensitivity'):
            line = (
                '**2. Risk sensitivity and operating points.** We retain the cutoff and precision–recall '
                'results in Section X. We now compare arrival-order and random baselines, fixed cutoffs with a weekly cap, '
                'risk ranking, and two-stage screening. Policy settings were chosen using development scores. '
                f'Two-stage screening flagged {a["true_alerts_known"]:.0f} and {b["true_alerts_known"]:.0f} '
                f'known prolonged trials under the same {a["reviews"]:.0f} and {b["reviews"]:.0f} review slots '
                f'as random selection, whose expected detections were {a["expected_random"]:.1f} and '
                f'{b["expected_random"]:.1f}. The shorter, separately modeled assessment also fell short of the '
                '50% research target. We report uncertainty from follow-up and from week-to-week variation. '
                'The benefit of prioritization in a live workflow remains unmeasured.'
            )
        elif line.startswith('5. **Independent PCI'):
            line = (
                '**5. Independent PCI validation.** Section IV explains the 65-point ceiling when the two eligibility '
                'inputs are unavailable. We compared the six-component PCI against independent 3CTN ratings using dated '
                f'registry versions. Fixed, equal, and development-selected weights yielded Spearman correlations of '
                f'{fixed["spearman"]:.3f}, {equal["spearman"]:.3f}, and {alternative["spearman"]:.3f}, respectively, '
                f'for {n} complete records from 2024 onward. {robust["category_changes"]} of '
                f'{robust["paired_complete_n"]} paired complete records changed category from reporting-period start to end. '
                'The Willigers assessments provide a separate comparison. We could verify no rated-revision links '
                'from the public reports and protocol PDFs. The paper therefore reports study-level agreement '
                'and version robustness.'
            )
        elif line.startswith('See the scientific report'):
            continue
        lines.append(line)
    write(out / 'IEEE_Reviewer_Response.md', '\n'.join(lines))


def generate(out):
    risk = read_json(out / 'risk-public-results.json')
    pci = read_json(out / 'pci/pci-public-results.json')
    lock = read_json(out / 'pci/pci-public-weight-lock.json')

    def result(year, scenario):
        rows = [r for r in risk['results'] if r['cohort'] == year and r['scenario'] == scenario]
        random = next(r['true_alerts_known'] for r in rows if r['policy']['method'] == 'random_expected')
        return {**next(r for r in rows if r['policy']['method'] == 'two_stage'), 'expected_random': random}

    a, b = (result(year, 'full_feasibility') for year in (2022, 2023))
    c, d = (result(year, 'short_assessment_6h') for year in (2022, 2023))
    hold = next(r for r in pci['comparisons'] if r['comparison'] == '3ctn'
                and r['partition'] == 'heldout' and r['anchor'] == 'report_start')
    data = (a, b, c, d, hold, lock['chosen'], pci['robustness'])
    manuscript(out, data)
    responses(out, data)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    generate(parser.parse_args().output)
