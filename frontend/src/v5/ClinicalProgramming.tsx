import {useEffect,useRef,useState} from 'react';
import {DEMO,downloadText} from '../api';
import {errorText,platformDownload,platformRequest} from './client';
import {ClinicalValidation} from './ClinicalValidation';

type Status = {rscript_available:boolean;columns:string[]};

export function ClinicalProgramming({canRun}:{canRun:boolean}){
  const [status,setStatus]=useState<Status>();
  const [file,setFile]=useState<File|null>(null);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const [message,setMessage]=useState('');
  const mounted=useRef(false);
  const available=canRun&&!DEMO;

  useEffect(()=>{
    mounted.current=true;
    if(available){
      platformRequest<Status>('/clinical-programming/status',{},10000)
        .then(value=>{if(mounted.current)setStatus(value)})
        .catch(cause=>{if(mounted.current)setError(errorText(cause))});
    }
    return ()=>{mounted.current=false};
  },[available]);

  async function run(event:React.FormEvent<HTMLFormElement>){
    event.preventDefault();
    if(!file||!status?.rscript_available||busy)return;
    setBusy(true);
    setError('');
    setMessage('');
    const form=new FormData();
    form.append('file',file);
    try{
      const archive=await platformDownload('/clinical-programming/subject-mapping',form);
      if(!mounted.current)return;
      const url=URL.createObjectURL(archive);
      const link=document.createElement('a');
      link.href=url;
      link.download='clinical-subject-mapping.zip';
      link.click();
      setTimeout(()=>URL.revokeObjectURL(url),1000);
      setMessage('Downloaded both mapping drafts and the verification manifest.');
    }catch(cause){
      if(mounted.current)setError(errorText(cause));
    }finally{
      if(mounted.current)setBusy(false);
    }
  }

  return <><section className="panel panel-padding">
    <h2>Participant demographics and ADSL mapping</h2>
    <p>Upload a de-identified CSV with one participant per row and one study per file. The local R workflow returns DM and ADSL drafts, Define-XML metadata, a participant summary, a missing-input listing and a verification manifest.</p>
    {status&&<button type="button" className="btn secondary" onClick={()=>downloadText(status.columns.join(',')+'\n','clinical-subject-template.csv','text/csv')}>
      Download participant template
    </button>}
    {!available&&<p role="status">A project owner or researcher can run this workflow in the installed workbench.</p>}
    {available&&!status&&!error&&<p role="status">Checking the local R configuration…</p>}
    {status&&!status.rscript_available&&<p role="status">Set CLINICAL_RSCRIPT in the server configuration to enable local mapping.</p>}
    <form onSubmit={run}>
      <label>De-identified participant CSV<input type="file" accept=".csv,text/csv" disabled={!status?.rscript_available||busy}
        onChange={event=>{setFile(event.target.files?.[0]||null);setError('');setMessage('')}} /></label>
      <button className="btn primary" type="submit" disabled={!file||!status?.rscript_available||busy}>
        {busy?'Running local R checks…':'Generate DM and ADSL drafts'}
      </button>
    </form>
    {error&&<p role="alert">{error}</p>}
    {message&&<p role="status">{message}</p>}
  </section><ClinicalValidation available={available}/></>;
}
