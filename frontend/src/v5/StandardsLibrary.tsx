import {useState} from 'react';
import {DEMO} from '../api';
import {platformRequest} from './client';

type Metadata = {source:string; retrieved_at:string; source_sha256:string; metadata:Record<string,unknown>};
const domains = {
  'sdtm-domain': {label:'SDTMIG version',version:'3.4',field:'domain',code:'DM',codeLabel:'Domain code'},
  'cdash-domain': {label:'CDASHIG version',version:'2.1',field:'domain',code:'VS',codeLabel:'Domain code'},
  'adam-structure': {label:'ADaMIG version',version:'1.2',field:'structure',code:'ADSL',codeLabel:'Data structure code'},
} as const;
type Kind = 'catalog'|keyof typeof domains|'terminology-codelist';
const library = 'https://library.cdisc.org/browser';

export function StandardsLibrary({canRetrieve}:{canRetrieve:boolean}) {
  const [kind,setKind] = useState<Kind>('catalog');
  const [standardVersion,setStandardVersion] = useState('3.4');
  const [code,setCode] = useState('DM');
  const [terminology,setTerminology] = useState('sdtm');
  const [release,setRelease] = useState('2026-03-27');
  const [result,setResult] = useState<Metadata|null>(null);
  const [error,setError] = useState('');
  const [loading,setLoading] = useState(false);
  const available = canRetrieve && !DEMO;
  const domain = kind==='catalog'||kind==='terminology-codelist'?null:domains[kind];

  function selectKind(value:Kind) {
    setKind(value);
    setResult(null);
    setError('');
    if(value==='terminology-codelist')setCode('C66731');
    else if(value!=='catalog'){
      setStandardVersion(domains[value].version);
      setCode(domains[value].code);
    }
  }

  async function retrieve(event:React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!available || loading) return;
    setLoading(true);
    setResult(null);
    setError('');
    try {
      const resultCode = code.trim();
      const params = kind==='terminology-codelist'
        ? new URLSearchParams({standard:terminology,release,code:resultCode})
        : domain ? new URLSearchParams({version:standardVersion.trim(),[domain.field]:resultCode}) : null;
      const path = `/standards/${kind}${params?`?${params}`:''}`;
      setResult(await platformRequest<Metadata>(path,{},25000));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Standards metadata is unavailable.');
    } finally {
      setLoading(false);
    }
  }

  return <section className="panel panel-padding" aria-label="CDISC standards metadata">
    <p>Browse the product catalog and retrieve versioned CDASH, SDTM, ADaM or terminology metadata. <a href={library} target="_blank" rel="noreferrer">Open the CDISC Data Standards Browser</a>.</p>
    {!available && <p role="status">Metadata retrieval requires a project owner in the installed workbench.</p>}
    <form onSubmit={retrieve}>
      <fieldset disabled={!available || loading}>
        <legend>Library request</legend>
        <label>Metadata type<select value={kind} onChange={event=>selectKind(event.target.value as Kind)}>
          <option value="catalog">Product catalog</option>
          <option value="sdtm-domain">SDTM domain</option>
          <option value="cdash-domain">CDASH domain</option>
          <option value="adam-structure">ADaM structure</option>
          <option value="terminology-codelist">Controlled terminology codelist</option>
        </select></label>
        {domain && <>
          <label>{domain.label}<input value={standardVersion} onChange={event=>setStandardVersion(event.target.value)} required pattern={String.raw`[0-9]{1,2}[.\-][0-9]{1,2}([.\-][0-9]{1,2})?`} /></label>
          <label>{domain.codeLabel}<input value={code} onChange={event=>setCode(event.target.value.toUpperCase())} required pattern="[A-Z][A-Z0-9]{1,7}" /></label>
        </>}
        {kind==='terminology-codelist'&&<>
          <label htmlFor="cdisc-ct-standard">Standard</label>
          <select id="cdisc-ct-standard" value={terminology} onChange={event=>setTerminology(event.target.value)}>
            <option value="sdtm">SDTM</option><option value="cdash">CDASH</option><option value="adam">ADaM</option>
          </select>
          <label>Terminology publication date<input type="date" value={release} onChange={event=>setRelease(event.target.value)} required /></label>
          <label>Codelist code<input value={code} onChange={event=>setCode(event.target.value.toUpperCase())} required pattern="C[0-9]{3,12}" /></label>
        </>}
        <button type="submit" className="btn primary">{loading?'Retrieving…':'Retrieve metadata'}</button>
      </fieldset>
    </form>
    {loading && <p role="status">Waiting for CDISC Library…</p>}
    {error && <p role="alert">{error}</p>}
    {result && <section aria-label="Retrieved metadata">
      <h2>Metadata response</h2>
      <p>Retrieved {new Date(result.retrieved_at).toLocaleString()} · <a href={result.source} target="_blank" rel="noreferrer">CDISC Library source</a></p>
      <details><summary>Source checksum and JSON</summary>
        <p><code style={{overflowWrap:'anywhere'}}>{result.source_sha256}</code></p>
        <pre style={{overflow:'auto',maxHeight:'28rem'}}>{JSON.stringify(result.metadata,null,2)}</pre>
      </details>
    </section>}
  </section>;
}
