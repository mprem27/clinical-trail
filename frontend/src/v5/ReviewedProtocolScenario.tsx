import {useState,type FormEvent} from 'react';
import {api} from '../api';
import type {Study} from '../types';
import {nice,number,Notice} from '../components/Shared';

const fields=['phase','enrollment','number_of_arms','primary_outcomes','secondary_outcomes','criteria_count'];
const assumptions={sites:'Sites',monthly_rate_per_site:'Participants per site per month',startup_months:'Startup months',followup_months:'Follow-up months'};

export function ReviewedProtocolScenario({datasetId,rows,protocolId,reviewed}:{datasetId:string;rows:Study[];protocolId:string;reviewed:Record<string,unknown>}){
 const [study,setStudy]=useState(''),[values,setValues]=useState<Record<string,string>>({});
 const [result,setResult]=useState<{base:any;scenario:any;id:string;warning?:string}|null>(null),[busy,setBusy]=useState(false),[error,setError]=useState('');
 const overrides=Object.fromEntries(fields.filter(field=>typeof reviewed[field]==='number'||field==='phase'&&typeof reviewed[field]==='string').map(field=>[field,reviewed[field]]));
 async function run(event:FormEvent){
  event.preventDefault();setBusy(true);setError('');setResult(null);
  try{setResult(await api.scenario(datasetId,study,overrides,{sites:Number(values.sites),monthly_rate_per_site:Number(values.monthly_rate_per_site),startup_months:Number(values.startup_months),followup_months:Number(values.followup_months)},`Reviewed protocol ${protocolId}`))}
  catch(cause){setError(cause instanceof Error?cause.message:'The scenario could not be estimated.')}
  finally{setBusy(false)}
 }
 return <section className="panel panel-padding"><h2>Compare reviewed design with a registry trial</h2>
  <p>This hypothetical scenario applies the reviewed fields to the selected registry trial. The model estimates depend on its available inputs and training coverage.</p>
  <ul>{Object.entries(overrides).map(([field,value])=><li key={field}>{nice(field)}: {String(value)}</li>)}</ul>
  <form onSubmit={run} className="detail-columns"><label>Registry comparator<select required value={study} onChange={event=>{setStudy(event.target.value);setResult(null)}}><option value="">Select a trial</option>{rows.map(row=><option key={row.nct_id} value={row.nct_id}>{row.nct_id} · {row.title}</option>)}</select></label>
  {Object.entries(assumptions).map(([field,label])=><label key={field}>{label}<input required type="number" min={field==='sites'?1:field==='monthly_rate_per_site'?0.01:0} step={field==='sites'?1:'any'} value={values[field]??''} onChange={event=>{setValues(current=>({...current,[field]:event.target.value}));setResult(null)}}/></label>)}
  <button type="submit" className="btn primary" disabled={busy||!Object.keys(overrides).length}>{busy?'Estimating…':'Save and compare scenario'}</button></form>
  {error&&<Notice kind="error">{error}</Notice>}
  {result&&<div role="status"><p>Saved scenario {result.id}</p>{[['Registry comparator',result.base.duration],['Hypothetical design',result.scenario.duration]].map(([label,duration])=><p key={label}>{label}: {duration?.status==='available'?`${number(duration.duration_days)} days (${duration.model_name})${duration.uncertainty?.lower_days!=null&&duration.uncertainty?.upper_days!=null?` · interval ${number(duration.uncertainty.lower_days)}–${number(duration.uncertainty.upper_days)} days`:''}`:duration?.reason||'Duration estimate unavailable'}</p>)}{result.warning&&<p>{result.warning}</p>}</div>}
 </section>;
}
