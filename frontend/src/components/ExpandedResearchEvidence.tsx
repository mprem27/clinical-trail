import {useState} from 'react';
import data from './r1WorkbenchEvidence.json';

const pct = (value: number | null) => value === null ? 'Unavailable' : `${(100 * value).toFixed(1)}%`;
const count = (value: number) => value.toLocaleString();
type Cohort = keyof typeof data.cohorts;
type FreshMetric = {positive:number; negative:number; release:string; auroc:number; auroc_ci95_low:number; auroc_ci95_high:number};
type Pilot = {pilot_n:number; negative:number; unresolved:number; fresh_prescored_id_overlap:number; snapshot:string};
const policies: Record<string,string> = {
  arrival_order: 'Arrival order', random_seeded: 'Random selection', frozen_top_k: 'Frozen score ranking',
  cutoff_first_fifo_fill: 'Cutoff first, then arrival order', two_stage_frozen: 'Two-stage frozen ranking',
};

export function ExpandedResearchEvidence() {
  const [cohort, setCohort] = useState<Cohort>('expanded_2022_2023');
  const [budget, setBudget] = useState(10);
  const rows = data.replays.filter(row => row.cohort === cohort && row.budget_per_100 === budget);
  const cases = data.cohorts[cohort];
  const fresh = (data.freshMetrics as Partial<Record<Cohort,FreshMetric>>)[cohort];
  const pilot = data.aactPilot as Pilot | null;
  return (
    <details>
      <summary>Expanded R1 research evidence</summary>
      <p>{count(data.modelReady)} verified pre-start records include {count(data.unresolved)} with unresolved outcomes. The archive overlaps the original study cohorts.</p>
      <p className="small muted">The candidate refit used eventual outcomes. The frozen model remains active. All budget scenarios are research replays.</p>
      <label>
        Cohort{' '}
        <select value={cohort} onChange={event => setCohort(event.target.value as Cohort)}>
          {[['expanded_2022_2023','Expanded 2022–2023'],['original_4503','Original independent cohort'],
            ['registered_phase_I_IV_drug','Fresh Phase I–IV drug subset'],
            ['all_interventional','Fresh broad interventional cohort']].filter(([key]) => key in data.cohorts)
            .map(([key,label]) => <option key={key} value={key}>{label}</option>)}
        </select>
      </label>{' '}
      <label>
        Reviews per 100{' '}
        <select value={budget} onChange={event => setBudget(Number(event.target.value))}>
          {[5,10,20].map(value => <option key={value} value={value}>{value}</option>)}
        </select>
      </label>
      <p className="small muted">{count(cases.screened)} screened, including {count(cases.unresolved)} unresolved. Precision and false-alert ranges use alternate assignments to missing outcomes.</p>
      {fresh && (
        <p className="small muted">
          Registry release <time dateTime={fresh.release}>{fresh.release.slice(0,10)}</time>.
          {' '}{count(fresh.positive)} prolonged and {count(fresh.negative)} non-prolonged.
          {' '}Resolved-case AUROC {fresh.auroc.toFixed(3)} (95% CI {fresh.auroc_ci95_low.toFixed(3)}–{fresh.auroc_ci95_high.toFixed(3)}).
        </p>
      )}
      {pilot && (
        <p className="small muted">
          AACT {pilot.snapshot} feasibility pilot. {pilot.pilot_n} eligible, {pilot.negative} non-prolonged, {pilot.unresolved} unresolved.
          {' '}{pilot.fresh_prescored_id_overlap} also in the fresh scored cohort. No frozen-model performance estimate for this pilot.
        </p>
      )}
      <div className="table-wrap">
        <table>
          <thead><tr>
            <th scope="col">Review policy</th><th scope="col">Reviewed</th>
            <th scope="col">Known-case sensitivity</th><th scope="col">Precision bounds</th>
            <th scope="col">False-alert bounds per 100</th>
          </tr></thead>
          <tbody>{rows.map(row => (
            <tr key={row.policy}>
              <th scope="row">{policies[row.policy]}</th><td>{count(row.reviewed)}</td>
              <td>{pct(row.known_sensitivity)}</td>
              <td>{pct(row.precision_low)}–{pct(row.precision_high)}</td>
              <td>{row.false_alerts_low_per_100.toFixed(2)}–{row.false_alerts_high_per_100.toFixed(2)}</td>
            </tr>
          ))}</tbody>
        </table>
      </div>
      <p>PCI robustness compared {data.pci.variants} formulations on {data.pci.complete_matches} complete 3CTN profiles. {data.pci.incomplete_matches} incomplete profiles were evaluated separately. Exact expert-rated revisions verified: {data.pci.exact_expert_rated_revisions}.</p>
      <p className="small muted">{data.regulatory.manually_verified_decisions} committee decisions were verified against source pages. {data.regulatory.checked_decisions_with_prestart_score} had pre-start scores. Alert exposure and workflow benefit remain unverified.</p>
    </details>
  );
}
