import {useEffect,useState} from 'react';
import {api,downloadText,safeCell} from '../../api';
import {nice,number} from '../Shared';

type Completeness={field:string;missing_rows:number;reported_rows:number;missing_fraction:number|null};
type Scope={datasetId:string;phase:string;status:string;onSelect:(id:string)=>void};
type Summary={source_sha256:string;source_rows:number;cohort_rows:number;excluded_by_filters:number;
  characteristics:{phase:string;trials:number;enrollment_reported:number;median_reported_enrollment:number|null}[];
  completeness:Completeness[];missingness_rule:string};
type Listing={missing_rows:number;items:{nct_id:string;title:string}[]};
type Benchmark={test_trials:number;branch:string;input_sha256:string;
  duration_ranges:{lower_days:number;upper_days:number|null;n:number;mae_days:number;rmse_days:number;bias_days:number}[];
  risk_cutoffs:{cutoff:number;sensitivity:number;precision:number;false_positive:number;false_negative:number}[];
  items:{nct_id:string;actual_days:number;predicted_days:number;risk_score:number;training_relative_pci:number}[]};

function saveCsv(file:string,rows:unknown[][]){downloadText(rows.map(row=>row.map(safeCell).join(',')).join('\n'),file,'text/csv')}

export function MissingEvidence({fields,datasetId,phase,status,count,onSelect,initialField}:{fields:Completeness[];count:number;initialField?:string}&Scope){
  const [field,setField]=useState(initialField||fields.find(item=>item.field==='enrollment')?.field||fields[0]?.field||'');
  const [visible,setVisible]=useState(Boolean(initialField)),[offset,setOffset]=useState(0),[listing,setListing]=useState<Listing|null>(null),[error,setError]=useState('');
  const metric=fields.find(item=>item.field===field),key=[datasetId,phase,status,field,offset].join('|');
  const [loadedKey,setLoadedKey]=useState('');
  useEffect(()=>{
    if(!visible||!field)return;
    const request=new AbortController();setError('');
    api.clinicalTables(datasetId,{phase,status,field,offset:String(offset)},request.signal)
      .then(value=>{if(!request.signal.aborted){setListing(value as Listing);setLoadedKey(key)}})
      .catch(cause=>{if(!request.signal.aborted)setError(cause.message)});
    return()=>request.abort();
  },[datasetId,phase,status,field,key,offset,visible]);
  if(!metric)return null;
  const page=loadedKey===key?listing:null;
  const fraction=count?metric.reported_rows/count*100:0;
  return <div className="cti-data-evidence">
    <label>Field <select aria-label="Completeness field" value={field} onChange={event=>{setField(event.target.value);setOffset(0)}}>
      {fields.map(item=><option key={item.field} value={item.field}>{nice(item.field)}</option>)}
    </select></label>
    <div className="cti-evidence-meter" aria-hidden="true"><span key={`${field}-${count}-${metric.reported_rows}`} style={{width:`${fraction}%`}}/></div>
    <p className="cti-evidence-caption" role="status">{count?`${nice(field)} is missing for ${number(metric.missing_rows)} of ${number(count)} trials in this cohort. ${number(metric.reported_rows)} trials report this field.`:'No trials match these filters.'}</p>
    <button type="button" className="text-btn" aria-expanded={visible} onClick={()=>{setOffset(0);setVisible(!visible)}}>{visible?'Hide study listing':'View studies with missing values'}</button>
    {visible&&<div className="cti-evidence-table">{error?<p role="alert">{error}</p>:!page?<p role="status">Loading studies…</p>:page.items.length===0?<p>No studies with missing values.</p>:<>
      <table><thead><tr><th>Trial ID</th><th>Title</th></tr></thead><tbody>{page.items.map(item=><tr key={item.nct_id}><th><button className="study-link" onClick={()=>onSelect(item.nct_id)}>{item.nct_id}</button></th><td>{item.title}</td></tr>)}</tbody></table>
      <div className="pagination"><button className="text-btn" disabled={!offset} onClick={()=>setOffset(Math.max(0,offset-25))}>Previous</button><span>{number(offset+1)}–{number(offset+page.items.length)} of {number(page.missing_rows)}</span><button className="text-btn" disabled={offset+25>=page.missing_rows} onClick={()=>setOffset(offset+25)}>Next</button></div>
    </>}</div>}
  </div>;
}

export function ClinicalTables({datasetId,phase,status,onSelect}:Scope){
  const [data,setData]=useState<Summary|null>(null),[error,setError]=useState('');
  const [showBenchmark,setShowBenchmark]=useState(false);
  useEffect(()=>{
    const request=new AbortController();setData(null);setError('');
    api.clinicalTables(datasetId,{phase,status},request.signal).then(value=>{if(!request.signal.aborted)setData(value as Summary)}).catch(cause=>{if(!request.signal.aborted)setError(cause.message)});
    return()=>request.abort();
  },[datasetId,phase,status]);
  if(error)return <p role="alert">{error}</p>;
  if(!data)return <p role="status">Preparing clinical tables…</p>;
  const scope=['Dataset ID','Source SHA-256','Phase filter','Status filter','Source trials','Selected trials','Excluded by filters'];
  const scopeRow=[datasetId,data.source_sha256,phase,status,data.source_rows,data.cohort_rows,data.excluded_by_filters];
  return <section className="cti-clinical-tables">
    <h3>Cohort disposition</h3><p>{number(data.source_rows)} source trials · {number(data.excluded_by_filters)} excluded by filters · {number(data.cohort_rows)} selected</p>
    <p>Phase {phase?nice(phase):'all'} · Status {status?nice(status):'all'}</p>
    <h3>Trial characteristics by phase</h3>
    <div className="cti-evidence-table"><table><thead><tr><th>Recorded phase</th><th>Trials</th><th>Enrollment reported</th><th>Median enrollment (participants)</th></tr></thead><tbody>{data.characteristics.map(row=><tr key={row.phase}><th>{nice(row.phase)}</th><td>{number(row.trials)}</td><td>{number(row.enrollment_reported)}</td><td>{number(row.median_reported_enrollment)}</td></tr>)}</tbody></table></div>
    <button className="text-btn" onClick={()=>saveCsv('clinical-trial-characteristics.csv',[[...scope,'Recorded phase','Trials','Enrollment reported','Median enrollment (participants)'],...data.characteristics.map(row=>[...scopeRow,row.phase,row.trials,row.enrollment_reported,row.median_reported_enrollment])])}>Export characteristics CSV</button>
    <h3>Field completeness</h3><p>{data.missingness_rule}</p>
    <p>Numeric eligibility criterion count and eligibility text length are separate fields. For the bundled acquisition, the numeric count is unavailable.</p>
    <MissingEvidence fields={data.completeness} count={data.cohort_rows} {...{datasetId,phase,status,onSelect}}/>
    <button className="text-btn" onClick={()=>saveCsv('clinical-field-completeness.csv',[[...scope,'Field','Reported','Missing','Missing fraction','Missingness rule'],...data.completeness.map(row=>[...scopeRow,row.field,row.reported_rows,row.missing_rows,row.missing_fraction,data.missingness_rule])])}>Export completeness CSV</button>
    {datasetId==='registry-v5205'&&<><button className="text-btn" aria-expanded={showBenchmark} onClick={()=>setShowBenchmark(!showBenchmark)}>{showBenchmark?'Hide benchmark results':'Show retrospective benchmark results'}</button>{showBenchmark&&<BenchmarkTables datasetId={datasetId} onSelect={onSelect}/>}</>}
    <details><summary>Source version</summary><code>{data.source_sha256}</code></details>
  </section>;
}

function BenchmarkTables({datasetId,onSelect}:{datasetId:string;onSelect:(id:string)=>void}){
  const [offset,setOffset]=useState(0),[report,setReport]=useState<Benchmark|null>(null),[error,setError]=useState('');
  useEffect(()=>{
    const request=new AbortController();setReport(null);setError('');
    api.clinicalBenchmark(datasetId,offset,request.signal).then(value=>{if(!request.signal.aborted)setReport(value as Benchmark)}).catch(cause=>{if(!request.signal.aborted)setError(cause.message)});
    return()=>request.abort();
  },[datasetId,offset]);
  if(error)return <p role="alert">{error}</p>;
  if(!report)return <p role="status">Loading benchmark evidence…</p>;
  return <section>
    <h3>Retrospective duration and risk benchmark</h3>
    <p>{number(report.test_trials)} test trials · {report.branch} · V5.2.0.5 saved predictions</p>
    <p>These test cohorts follow the frozen model protocol. Overview filters apply to the registry tables above.</p>
    <div className="cti-evidence-table"><table><caption>Duration error by observed range</caption><thead><tr><th>Range (days)</th><th>Trials</th><th>MAE (days)</th><th>RMSE (days)</th><th>Bias (days)</th></tr></thead><tbody>{report.duration_ranges.map(row=><tr key={row.lower_days}><th>{row.lower_days}–{row.upper_days??'and above'}</th><td>{number(row.n)}</td><td>{number(row.mae_days)}</td><td>{number(row.rmse_days)}</td><td>{number(row.bias_days)}</td></tr>)}</tbody></table></div>
    <div className="cti-evidence-table"><table><caption>Descriptive risk score thresholds</caption><thead><tr><th>Cutoff</th><th>Sensitivity</th><th>Precision</th><th>False alerts</th><th>Missed prolonged trials</th></tr></thead><tbody>{report.risk_cutoffs.map(row=><tr key={row.cutoff}><th>{row.cutoff.toFixed(2)}</th><td>{(100*row.sensitivity).toFixed(2)}%</td><td>{(100*row.precision).toFixed(2)}%</td><td>{number(row.false_positive)}</td><td>{number(row.false_negative)}</td></tr>)}</tbody></table></div>
    <button className="text-btn" onClick={()=>downloadText(JSON.stringify({...report,listing_offset:offset},null,2),'retrospective-benchmark.json','application/json')}>Export benchmark and current listing page</button>
    <h3>Saved test predictions</h3><div className="cti-evidence-table"><table><thead><tr><th>Trial ID</th><th>Observed days</th><th>Estimated days</th><th>Raw risk score</th><th>Training-relative PCI</th></tr></thead><tbody>{report.items.map(row=><tr key={row.nct_id}><th><button className="study-link" onClick={()=>onSelect(row.nct_id)}>{row.nct_id}</button></th><td>{number(row.actual_days)}</td><td>{number(row.predicted_days)}</td><td>{row.risk_score.toFixed(4)}</td><td>{number(row.training_relative_pci)}</td></tr>)}</tbody></table></div>
    <div className="pagination"><button className="text-btn" disabled={!offset} onClick={()=>setOffset(offset-25)}>Previous predictions</button><span>{number(offset+1)}–{number(offset+report.items.length)} of {number(report.test_trials)}</span><button className="text-btn" disabled={offset+25>=report.test_trials} onClick={()=>setOffset(offset+25)}>Next predictions</button></div>
  </section>;
}
