import {useEffect,useState} from 'react';
import {api,DEMO} from '../api';
import type {ReviewerEvidence} from '../api';
import {Notice,number} from './Shared';

const labels:Record<string,string>={prior_public_posting:'First posted before the reported start',posted_after_start:'First posted after the reported start',same_day:'Posted on the reported start date',day_precision_unavailable:'Exact posting or start date unavailable'};
const indexLabels:Record<string,string> = {
 fixed_structured: 'Fixed-reference PCI, four inputs',
 equal_structured: 'Equal weights, four inputs',
 training_relative: 'Training-relative index',
 fixed_six: 'Fixed-reference PCI, six-input sensitivity analysis',
 equal_six: 'Equal weights, six-input sensitivity analysis',
};

const percent = (value:number|null) => value === null ? number(null) : `${number(100 * value)}%`;

function TemporalResults({report}:{report:NonNullable<ReviewerEvidence['temporal']>}){
 const cohorts = Object.entries(report.cohorts);
 return <>
  <h3>Independent temporal validation</h3>
  <p>Frozen models evaluated on verified registry versions published before trial start. Outcomes were assessed through <time dateTime={report.outcome_cutoff}>{report.outcome_cutoff}</time>.</p>
  <div className="table-wrap"><table>
   <thead><tr><th scope="col">Start year</th><th scope="col">Verified baselines</th><th scope="col">Completed trials</th><th scope="col">Duration MAE (days)</th><th scope="col">Median baseline MAE (days)</th><th scope="col">Recorded phase accuracy</th></tr></thead>
   <tbody>{cohorts.map(([year,row])=><tr key={year}><th scope="row">{year}</th><td>{number(row.verified_baselines)}</td><td>{number(row.completed_duration_n)}</td><td>{number(row.duration_mae_days)}</td><td>{number(row.median_baseline_mae_days)}</td><td>{percent(row.phase_accuracy)} ({number(row.phase_n)} trials)</td></tr>)}</tbody>
  </table></div>
  <h3>Prolonged-duration risk cutoffs</h3>
  <p>Prolonged duration exceeds {number(report.horizon_days)} days. Each false-alert budget is a research staffing assumption. The cutoff was selected on development data and held fixed for both cohorts.</p>
  <div className="table-wrap"><table>
   <thead><tr><th scope="col">Start year</th><th scope="col">Known outcomes (prolonged)</th><th scope="col">Budget per 100</th><th scope="col">Cutoff</th><th scope="col">Sensitivity</th><th scope="col">Precision</th><th scope="col">False alerts per 100</th><th scope="col">False-positive rate among negatives</th></tr></thead>
   <tbody>{cohorts.flatMap(([year,row])=>row.risk_operating_points.map(({budget,point})=><tr key={`${year}-${budget}`}><th scope="row">{year}</th><td>{number(row.risk_n)} ({number(row.risk_positive_n)})</td><td>{number(budget)}</td><td>{point?.cutoff.toFixed(2) ?? number(null)}</td><td>{percent(point?.sensitivity ?? null)}</td><td>{percent(point?.precision ?? null)}</td><td>{point?.false_alerts_per_100.toFixed(2) ?? number(null)}</td><td>{percent(point?.false_positive_rate ?? null)}</td></tr>))}</tbody>
  </table></div>
 </>;
}

function ExpertResults({report}:{report:NonNullable<ReviewerEvidence['expert_pci']>}){
 return <>
  <h3>Published expert consensus comparison</h3>
  <p>{number(report.archive_linked_n)} studies linked by registry ID. {report.alignment} <a href={`https://doi.org/${report.publication_doi}`}>Published assessments</a></p>
  <div className="table-wrap"><table>
   <thead><tr><th scope="col">Score</th><th scope="col">Trials</th><th scope="col">Spearman ρ before protocol review</th><th scope="col">Spearman ρ after protocol review</th></tr></thead>
   <tbody>{Object.entries(indexLabels).map(([key,label])=><tr key={key}><th scope="row">{label}</th><td>{number(report.results.before_pct[key]?.n)}</td><td>{report.results.before_pct[key]?.spearman_rho?.toFixed(2) ?? number(null)}</td><td>{report.results.after_pct[key]?.spearman_rho?.toFixed(2) ?? number(null)}</td></tr>)}</tbody>
  </table></div>
 </>;
}

function PairedResults({report}:{report:NonNullable<ReviewerEvidence['paired_reassessment']>}){
 return <>
  <h3>Paired trial-start reassessment</h3>
  <p>Compared both input snapshots on {number(report.matched_count)} of the original {number(report.original_test_count)} benchmark trials.</p>
  <div className="table-wrap"><table>
   <thead><tr><th scope="col">Registry inputs</th><th scope="col">Duration MAE (days)</th><th scope="col">Risk average precision</th></tr></thead>
   <tbody>
    <tr><th scope="row">Verified pre-start version</th><td>{report.archived_predictions.mae_days.toFixed(2)}</td><td>{report.archived_predictions.average_precision.toFixed(4)}</td></tr>
    <tr><th scope="row">Original benchmark version</th><td>{report.original_predictions.mae_days.toFixed(2)}</td><td>{report.original_predictions.average_precision.toFixed(4)}</td></tr>
   </tbody>
  </table></div>
 </>;
}

function ReviewWorkload({report}:{report:NonNullable<ReviewerEvidence['workload']>}){
 return <>
  <h3>Review workload sensitivity</h3>
  <p>Projected panel time at the historical prolonged-trial prevalence of {percent(report.historical_reference_prevalence)}. The published workflow reports a {number(report.panel_minutes_per_full_feasibility_discussion)}-minute panel discussion per protocol. <a href={`https://doi.org/${report.timing_source_doi}`}>Published feasibility workflow</a></p>
  <div className="table-wrap"><table>
   <thead><tr><th scope="col">Start year</th><th scope="col">Locked cutoff</th><th scope="col">Scenario cap (panel hours per 100)</th><th scope="col">False alerts (panel hours per 100)</th><th scope="col">All alerts (panel hours per 100)</th></tr></thead>
   <tbody>{Object.entries(report.cohorts).flatMap(([year,points])=>points.map(point=><tr key={`${year}-${point.cutoff}`}><th scope="row">{year}</th><td>{point.cutoff.toFixed(2)}</td><td>{number(point.scenario_false_alert_panel_hour_cap_per_100)}</td><td>{number(point.standardized_false_alert_panel_hours_per_100)}</td><td>{number(point.standardized_total_alert_panel_hours_per_100)}</td></tr>))}</tbody>
  </table></div>
  <p className="small">These sensitivity estimates use observed cohort error rates and a fixed reference prevalence. Local review capacity and the benefit of acting on an alert still need measurement.</p>
 </>;
}

function PublicValidation({report}:{report:NonNullable<ReviewerEvidence['public_validation']>}){
 return <>
  <h3>External oncology complexity and review workload</h3>
  <p>{number(report.matched_rating_records)} independent 3CTN rating records, with {number(report.exact_rated_revision_matches)} exact protocol revision matches. These results compare operational complexity and PCI at the trial level.</p>
  <div className="table-wrap"><table>
   <thead><tr><th scope="col">Fixed-reference PCI</th><th scope="col">Trials</th><th scope="col">Spearman ρ</th><th scope="col">95% bootstrap interval</th></tr></thead>
   <tbody>{report.indexes.map(row=><tr key={row.inputs}><th scope="row">{row.inputs === 'four' ? 'Four inputs' : 'Six inputs'}</th><td>{number(row.n)}</td><td>{row.estimate.toFixed(3)}</td><td>{row.bootstrap_95_ci.map(value=>value.toFixed(3)).join(' to ')}</td></tr>)}</tbody>
  </table></div>
  <p>{number(report.cohort_scenario_passes)} of {number(report.cohort_scenario_evaluations)} cohort evaluations met both the assumed workload cap and the research sensitivity target.</p>
  <div className="table-wrap"><table>
   <thead><tr><th scope="col">Cohort at cutoff 0.47</th><th scope="col">All alerts per 100</th><th scope="col">Known prolonged trials missed</th><th scope="col">Unresolved outcomes</th></tr></thead>
   <tbody>{report.risk_cohorts.map(row=><tr key={row.year}><th scope="row">{row.year}</th><td>{number(row.all_alerts_per_100)}</td><td>{number(row.known_misses)}</td><td>{number(row.unresolved_outcomes)}</td></tr>)}</tbody>
  </table></div>
 </>;
}

export function ReviewerValidation(){
 const [screen,setScreen]=useState<ReviewerEvidence|null>(null),[error,setError]=useState('');
 useEffect(()=>{
  if(DEMO)return;
  const controller=new AbortController();
  api.reviewerValidation(controller.signal).then(value=>{if(!controller.signal.aborted)setScreen(value)})
   .catch(cause=>{if(!controller.signal.aborted)setError(cause.message)});
  return()=>controller.abort();
 },[]);
 return <section className="panel"><header className="panel-heading"><h2>Reviewer validation evidence</h2></header><div className="panel-padding">
  <h3>Trial-start posting screen</h3>
  {error?<Notice kind="error">{error}</Notice>:screen?<><p>{number(screen.source_records)} bundled ClinicalTrials.gov records</p>
   <div className="table-wrap"><table><thead><tr><th scope="col">Posting and start date comparison</th><th scope="col">Records</th></tr></thead><tbody>
    {Object.entries(labels).map(([key,label])=><tr key={key}><th scope="row">{label}</th><td>{number(screen.counts[key]??0)}</td></tr>)}
  </tbody></table></div><p className="small">The posting screen was calculated on the original registry snapshot. The later archived cohorts below establish which predictor values were available at trial start.</p></>:<p role="status">{DEMO?'Open the installed project for the source evidence.':'Loading reviewer validation evidence…'}</p>}
  {screen?.temporal && <TemporalResults report={screen.temporal}/>}
  {screen?.workload && <ReviewWorkload report={screen.workload}/>}
  {screen?.paired_reassessment && <PairedResults report={screen.paired_reassessment}/>}
  {screen?.expert_pci && <ExpertResults report={screen.expert_pci}/>}
  {screen?.expert_version_audit && <p className="small">The source audit found {number(screen.expert_version_audit.published_study_id_links)} published trial ID links, {number(screen.expert_version_audit.public_documents_downloaded)} verified public protocol files, and {number(screen.expert_version_audit.verified_exact_rated_versions)} confirmed matches to an expert-rated protocol revision.</p>}
  {screen?.public_validation && <PublicValidation report={screen.public_validation}/>}
  <p className="small">The run guide documents the input files and commands used to reproduce the reported results.</p>
 </div></section>;
}
