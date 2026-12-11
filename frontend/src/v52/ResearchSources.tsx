import {useEffect,useRef,useState} from 'react';
import {Bookmark as BookmarkIcon,Check,Download,ExternalLink,Search,Trash2} from 'lucide-react';
import {DEMO,downloadText,safeCell} from '../api';
import {usePlatform,PlatformNotice} from '../v5/PlatformGate';
import {v52Request} from './client';
import type {Evidence,Bookmark,RegistryDetails} from './client';
const sources=[['clinicaltrials','ClinicalTrials.gov','Registered trial records'],['pubmed','PubMed','Biomedical publications'],['europepmc','Europe PMC','Life sciences literature'],['openfda','openFDA','Public drug labels']] as const;
type SearchPage={query:string;nextCursor:string|null};
type SearchResponse={items:Evidence[];total:number|null;next_cursor?:string|null};
export function ResearchSources({saved=false}:{saved?:boolean}){
 const {project}=usePlatform(),canWrite=['owner','researcher'].includes(project.role);
 const [source,setSource]=useState('clinicaltrials'),[query,setQuery]=useState(''),[items,setItems]=useState<Evidence[]>([]),[bookmarks,setBookmarks]=useState<Bookmark[]>([]),[busy,setBusy]=useState(false),[error,setError]=useState(''),[notice,setNotice]=useState(''),[searched,setSearched]=useState(false),[saving,setSaving]=useState('');
 const [page,setPage]=useState<SearchPage|null>(null);
 const requestId=useRef(0);
 useEffect(()=>{if(DEMO)return;let alive=true;v52Request<{items:Bookmark[]}>('/bookmarks').then(r=>{if(alive)setBookmarks(r.items)}).catch(e=>{if(alive)setError(e.message)});return()=>{alive=false;requestId.current++}},[project.id]);
 async function loadResults(searchQuery:string,cursor?:string){
  if(!searchQuery||busy)return;
  if(DEMO){setNotice('Start the installed Workbench to search live public sources.');return}
  const id=++requestId.current;
  const params=new URLSearchParams({source,q:searchQuery,limit:'10'});
  if(cursor)params.set('cursor',cursor);
  setBusy(true);setError('');setNotice('');
  try{
   const result=await v52Request<SearchResponse>(`/research/search?${params}`);
   if(id!==requestId.current)return;
   const unique=new Map((cursor?items:[]).map(item=>[item.id,item]));
   for(const item of result.items){if(!unique.has(item.id))unique.set(item.id,item)}
   setItems([...unique.values()]);setSearched(true);
   setPage({query:searchQuery,nextCursor:result.next_cursor??null});
   setNotice(`Retrieved ${unique.size} source records${result.total!==null?` of ${result.total.toLocaleString()} matches`:''}.`);
  }catch(cause){if(id===requestId.current)setError((cause as Error).message)}
  finally{if(id===requestId.current)setBusy(false)}
 }
 async function save(item:Evidence){setSaving(item.source+item.id);setError('');try{const bookmark=await v52Request<Bookmark>('/bookmarks',{method:'POST',body:JSON.stringify(item)});setBookmarks(all=>[bookmark,...all.filter(b=>b.id!==bookmark.id)]);setNotice('Evidence saved to this project library.')}catch(e){setError((e as Error).message)}finally{setSaving('')}}
 async function remove(id:string){setSaving(id);setError('');try{await v52Request(`/bookmarks/${encodeURIComponent(id)}`,{method:'DELETE'});setBookmarks(all=>all.filter(b=>b.id!==id))}catch(e){setError((e as Error).message)}finally{setSaving('')}}
 const displayed=saved?bookmarks.map(b=>b.evidence):items;
 function exportItems(){const columns=['source','id','title','url','citation','published_at','retrieved_at'] as const;const csv=[columns.join(','),...displayed.map(r=>columns.map(c=>safeCell(r[c]??'')).join(','))].join('\n');downloadText(csv,'cti-source-evidence.csv','text/csv')}
 return <div className="v52-sources">{!saved&&<><div className="v52-source-tabs" role="group" aria-label="Research source">{sources.map(([id,title,description])=><button key={id} className={source===id?'selected':''} aria-pressed={source===id} onClick={()=>{setSource(id);setItems([]);setPage(null);setSearched(false);setNotice('');setError('');requestId.current++;setBusy(false)}}><strong>{title}</strong><small>{description}</small></button>)}</div><form className="v52-search" onSubmit={event=>{event.preventDefault();void loadResults(query.trim())}}><Search size={21}/><input aria-label="Research search query" value={query} onChange={e=>setQuery(e.target.value)} placeholder={source==='clinicaltrials'?'Search a condition, intervention or trial identifier…':source==='openfda'?'Search a medicine or active ingredient…':'Search a topic, author or clinical research question…'} required maxLength={300}/><button className="btn primary" disabled={busy||!query.trim()}>{busy?'Searching…':'Search source'}</button></form><p className="v52-caption">Results come from the selected public source. Review publications and drug labels in their original research context.</p></>}
 {error&&<PlatformNotice error>{error}</PlatformNotice>}{notice&&<PlatformNotice>{notice}</PlatformNotice>}
 <section className="v52-surface v52-evidence-list" aria-labelledby="research-results-heading"><header><div><h2 id="research-results-heading">{saved?'Your saved evidence':'Source results'}</h2><p>{saved?'Preserved citations for the active research project.':'Review the original source before using a result.'}</p></div><button className="btn secondary" disabled={!displayed.length} onClick={exportItems}><Download size={15}/>Export CSV</button></header>
 {!displayed.length?<div className="v52-empty"><BookMarkEmpty/><h3>{busy?'Searching the source…':saved?'Build an evidence trail':searched?'No matching records':'Start with a research question'}</h3><p>{saved?'Save results from Research sources to collect citations here.':searched?'Try a broader term or another source.':'Search registered trials, published literature or drug labels. Results retain their source and retrieval date.'}</p>{DEMO&&<small>Offline preview · no live search or saved server records.</small>}</div>:displayed.map(item=>{const bookmark=bookmarks.find(b=>b.evidence.source===item.source&&b.evidence.id===item.id);return <article key={item.source+item.id}><div className="v52-evidence-meta"><span>{sources.find(s=>s[0]===item.source)?.[1]}</span><code>{item.id}</code>{item.published_at&&<span>{item.published_at}</span>}</div><h3><a href={safeSource(item.url)} target="_blank" rel="noopener noreferrer">{item.title}<ExternalLink size={15}/></a></h3><p>{item.summary||'Open the source record for full details.'}</p>{item.trial&&<RegistryEvidence trial={item.trial}/>}<small>{item.citation}</small><footer><span>Retrieved {new Date(item.retrieved_at).toLocaleString()}</span>{saved?<button className="text-btn" disabled={!canWrite||!!saving} onClick={()=>bookmark&&remove(bookmark.id)}><Trash2 size={15}/>Remove</button>:<button className="btn secondary" disabled={!canWrite||!!bookmark||!!saving} onClick={()=>save(item)}>{bookmark?<Check size={15}/>:<BookmarkIcon size={15}/>} {bookmark?'Saved':'Save evidence'}</button>}</footer></article>})}
 {!saved&&page?.nextCursor&&query.trim()===page.query&&<button type="button" className="btn secondary v52-load-more" disabled={busy}
  onClick={()=>void loadResults(page.query,page.nextCursor??undefined)}>{busy?'Loading records…':'Load more results'}</button>}
 </section></div>;
}
function BookMarkEmpty(){return <BookmarkIcon size={32}/>}
function safeSource(url:string){try{const parsed=new URL(url);return parsed.protocol==='https:'&&!parsed.username&&!parsed.password?parsed.href:undefined}catch{return undefined}}
function RegistryEvidence({trial}:{trial:RegistryDetails}){
 const enrollment=trial.enrollment===null?'Not reported':trial.enrollment.toLocaleString()+' participants'+(trial.enrollment_type?' ('+trial.enrollment_type.toLowerCase()+')':'');
 return <details className="v52-registry-details"><summary>Registry details</summary><dl>
  <div><dt>Phases</dt><dd>{trial.phases.join(', ')||'Not reported'}</dd></div>
  <div><dt>Recruitment status</dt><dd>{trial.status?.replaceAll('_',' ')||'Not reported'}</dd></div>
  <div><dt>Enrollment</dt><dd>{enrollment}</dd></div>
  <div><dt>Lead sponsor</dt><dd>{trial.sponsor||'Not reported'}</dd></div>
  <div><dt>Conditions</dt><dd>{trial.conditions.join(', ')||'Not reported'}</dd></div>
  <div><dt>Interventions</dt><dd>{trial.interventions.join(', ')||'Not reported'}</dd></div>
  <div><dt>Registry results</dt><dd>{trial.has_results===null?'Not reported':trial.has_results?'Available at source':'Not posted'}</dd></div>
  <div><dt>Linked documents</dt><dd>{trial.documents_reported??'Not reported'}</dd></div>
  {trial.study_start&&<div><dt>Study start</dt><dd>{trial.study_start}</dd></div>}
  {trial.primary_completion&&<div><dt>Primary completion</dt><dd>{trial.primary_completion}</dd></div>}
  {trial.study_completion&&<div><dt>Study completion</dt><dd>{trial.study_completion}</dd></div>}
  {trial.locations_reported!=null&&<div><dt>Reported locations</dt><dd>{trial.locations_reported.toLocaleString()}{!!trial.countries?.length&&` · ${trial.countries.join(', ')}`}</dd></div>}
 </dl>
 {trial.eligibility_excerpt&&<details><summary>Eligibility excerpt</summary><p>{trial.eligibility_excerpt}</p></details>}
 {!!trial.primary_outcomes?.length&&<details><summary>Primary outcome measures</summary><ul>{trial.primary_outcomes.map((outcome,index)=><li key={index}>{outcome}</li>)}</ul></details>}
 {!!trial.secondary_outcomes?.length&&<details><summary>Secondary outcome measures</summary><ul>{trial.secondary_outcomes.map((outcome,index)=><li key={index}>{outcome}</li>)}</ul></details>}
 </details>;
}
