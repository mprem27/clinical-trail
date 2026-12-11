type Citation = {page:number;line:number;quote:string};
type Section = Citation & {kind:string;label:string;excerpts:Citation[]};
type Visit = Citation & {label:string};
export type Outline = {sections:Section[];visits:Visit[];undetected_headings:string[]};

function SourceQuote({source}:{source:Citation}){
  return <blockquote>
    <small>Page {source.page} · extracted line {source.line}</small>
    <p>{source.quote}</p>
  </blockquote>;
}

export function ProtocolOutline({outline}:{outline?:Outline}){
  return <section className="protocol-outline" aria-label="Structured protocol evidence">
    <h3>Structured protocol evidence</h3>
    {!outline?<p>This extraction predates the structured evidence view. Re-extract the stored document to check its sections.</p>:<>
      <p>Review these candidates against the source pages. Section excerpts are previews and visit markers are quoted references.</p>
      {outline.sections.map(section=><details key={section.kind+'-'+section.page}>
        <summary>{section.label} · page {section.page}</summary>
        <SourceQuote source={section}/>
        {section.excerpts.filter(excerpt=>!(excerpt.page===section.page&&excerpt.line===section.line))
          .map(excerpt=><SourceQuote key={excerpt.page+'-'+excerpt.line} source={excerpt}/>)}
      </details>)}
      <details>
        <summary>Visit references ({outline.visits.length})</summary>
        {outline.visits.length?outline.visits.map(visit=><div key={visit.label+'-'+visit.page}>
          <strong>{visit.label}</strong><SourceQuote source={visit}/>
        </div>):<p>No visit markers were detected in a recognized schedule.</p>}
      </details>
      {outline.undetected_headings.length>0&&<p className="small muted">Headings undetected by these rules. {outline.undetected_headings.join(', ')}.</p>}
    </>}
  </section>;
}
