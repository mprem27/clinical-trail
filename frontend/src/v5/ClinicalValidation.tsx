import {useState} from 'react';
import {errorText,platformRequest} from './client';

type Validator = 'cdisc-core'|'pinnacle21';
type Issue = {dataset:string;rule:string;count:number;severity:string};
type ValidationSummary = {
  source_sha256:string;
  metadata:{engine_version?:string;engine_label?:string;standard?:string;standard_version?:string;datasets?:number;warnings?:string[]};
  rule_status_counts:Record<string,number>;
  issue_summary_rows:number;
  reported_occurrences:number;
  issues:Issue[];
};

export function ClinicalValidation({available}:{available:boolean}) {
  const [source,setSource] = useState<Validator>('cdisc-core');
  const [file,setFile] = useState<File|null>(null);
  const [result,setResult] = useState<ValidationSummary>();
  const [error,setError] = useState('');
  const [busy,setBusy] = useState(false);
  const core = source==='cdisc-core';

  async function importReport(event:React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if(!available||!file||busy)return;
    const body=new FormData();
    body.append('file',file);
    setBusy(true);
    setResult(undefined);
    setError('');
    try{
      setResult(await platformRequest<ValidationSummary>(`/clinical-programming/validation-report/${source}`,{method:'POST',body}));
    }catch(cause){setError(errorText(cause))}
    finally{setBusy(false)}
  }

  return <section className="panel panel-padding" aria-label="Independent validation report">
    <h2>Independent validation report</h2>
    <p>Run your validator locally, then import its report to review dataset-level findings. The workbench shows the checksum and summary and leaves record-level details in the original report.</p>
    <form onSubmit={importReport}>
      <fieldset disabled={!available||busy}>
        <legend>Import validator output</legend>
        <label htmlFor="clinical-validator-source">Validator</label>
        <select id="clinical-validator-source" value={source} onChange={event=>{setSource(event.target.value as Validator);setFile(null);setResult(undefined);setError('')}}>
          <option value="cdisc-core">CDISC CORE</option>
          <option value="pinnacle21">Pinnacle 21 Community</option>
        </select>
        <label>Validator report<input key={source} type="file" accept={core?'.json':'.xlsx'}
          onChange={event=>{setFile(event.target.files?.[0]||null);setResult(undefined);setError('')}} /></label>
        <p className="small muted">{core?'Use the CDISC CORE JSON conformance report.':'Use the Pinnacle 21 XLSX validation report.'} Files up to 5 MiB.</p>
        <button className="btn primary" type="submit" disabled={!file||busy}>{busy?'Reading report…':'Import validation report'}</button>
      </fieldset>
    </form>
    {error&&<p role="alert">{error}</p>}
    {result&&<section aria-label="Validation report summary">
      <h3>Reported findings</h3>
      {result.metadata.engine_version&&<p>{core
        ? `CORE ${result.metadata.engine_version} · ${result.metadata.standard} ${result.metadata.standard_version} · ${result.metadata.datasets} dataset(s)`
        : `Pinnacle 21 ${result.metadata.engine_version}${result.metadata.engine_label ? ` · ${result.metadata.engine_label}` : ''}`}</p>}
      <p role="status">{result.issue_summary_rows.toLocaleString()} issue summary rows · {result.reported_occurrences.toLocaleString()} reported occurrences</p>
      {!!result.metadata.warnings?.length&&<ul aria-label="Validator limitations">
        {result.metadata.warnings.map(warning=><li key={warning}>{warning}</li>)}
      </ul>}
      {Object.keys(result.rule_status_counts).length>0&&<ul aria-label="Rule outcomes">
        {Object.entries(result.rule_status_counts).map(([status,count])=><li key={status}>{status.toLowerCase().replace(/^./,letter=>letter.toUpperCase())} {count.toLocaleString()}</li>)}
      </ul>}
      {result.issues.length>0&&<div style={{overflowX:'auto'}}><table>
        <caption>Showing {result.issues.length.toLocaleString()} of {result.issue_summary_rows.toLocaleString()} issue summary rows</caption>
        <thead><tr><th scope="col">Dataset</th><th scope="col">Rule</th><th scope="col">Severity</th><th scope="col">Occurrences</th></tr></thead>
        <tbody>{result.issues.map((issue,index)=><tr key={`${issue.dataset}-${issue.rule}-${index}`}>
          <td>{issue.dataset}</td><td>{issue.rule}</td><td>{issue.severity||'—'}</td><td>{issue.count.toLocaleString()}</td>
        </tr>)}</tbody>
      </table></div>}
      <p className="small muted" style={{overflowWrap:'anywhere'}}>Report SHA-256 <code>{result.source_sha256}</code></p>
    </section>}
  </section>;
}
