import {useEffect,useRef,useState} from 'react';
import {api} from '../api';
import type {Dataset} from '../types';

type Props={dataset:Dataset;phase:string;status:string;onEvidence:()=>void};
export function DatasetAnswers({dataset,phase,status,onEvidence}:Props){
 const [question,setQuestion]=useState('count'),[study,setStudy]=useState(''),[answer,setAnswer]=useState(''),[busy,setBusy]=useState(false);
 const generation=useRef(0);
 useEffect(()=>{generation.current++;setAnswer('');setBusy(false);return()=>{generation.current++}},[dataset.id,phase,status,question,study]);
 async function ask(){
  const current=++generation.current;setBusy(true);setAnswer('');
  try{
   let message='';
   if(question==='study'){
    const {study:record,pci,prediction}=await api.detail(dataset.id,study.trim().toUpperCase());
    message=record.nct_id+' · '+record.title+'. Fixed-reference PCI '+pci.score+'. Component coverage '+(pci.completeness?.observed_components??'unknown')+'/6. '+(prediction.status==='available'?'Duration estimate '+prediction.duration_days+' days from '+prediction.model_name+'.':prediction.reason||'Estimate unavailable.');
   }else{
    const data=await api.clinicalTables(dataset.id,{phase,status}) as {cohort_rows:number;source_rows:number;completeness:{field:string;missing_rows:number}[]};
    const missing=[...data.completeness].sort((a,b)=>b.missing_rows-a.missing_rows).slice(0,3);
    message=question==='count'?data.cohort_rows.toLocaleString()+' trials match the filters out of '+data.source_rows.toLocaleString()+' source records.':missing.map(f=>f.field+' missing in '+f.missing_rows.toLocaleString()+' of '+data.cohort_rows.toLocaleString()+' trials').join('. ')+'.';
   }
   if(current===generation.current)setAnswer(message);
  }catch(e){if(current===generation.current)setAnswer(e instanceof Error?e.message:'Evidence unavailable.')}
  finally{if(current===generation.current)setBusy(false)}
 }
 return <section className="panel panel-padding"><h2>Ask about this dataset</h2><p>{dataset.name} · Local data lookup</p>
 <label>Question<select value={question} onChange={e=>setQuestion(e.target.value)}><option value="count">How many trials match my filters?</option><option value="missing">Which fields have the most missing values?</option><option value="study">What does the workbench report for this study?</option></select></label>
 {question==='study'&&<label>Trial ID<input value={study} placeholder="NCT00000000" onChange={e=>setStudy(e.target.value)}/></label>}
 <button className="btn primary" disabled={busy||(question==='study'&&!/^NCT[0-9]{8}$/i.test(study.trim()))} onClick={ask}>{busy?'Reading evidence…':'Look up answer'}</button>
 {answer&&<div role="status"><p>{answer}</p><small>Dataset {dataset.id} · {question==='study'?study.trim().toUpperCase():'Phase '+(phase||'all')+' · Status '+(status||'all')}</small> <button className="text-btn" onClick={onEvidence}>Open Overview</button></div>}</section>;
}

