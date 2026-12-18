"use client";
import {useEffect,useId,useState} from "react";
import {ArrowDownToLine, ExternalLink, Printer, ShieldCheck} from "lucide-react";
import {api,Answer,Bundle,download,Finding,label,RequestData} from "./data";

export function useData<T>(path:string|null, poll=0) {
  const [data,setData]=useState<T|null>(null);
  const [error,setError]=useState("");
  const [loading,setLoading]=useState(Boolean(path));
  useEffect(()=>{
    if (!path) return;
    const controller=new AbortController();
    setLoading(true);setError("");
    function refresh(){ api<T>(path!,{signal:controller.signal}).then(setData).catch((e:Error)=>{
      if(e.name!=="AbortError")setError(e.message);
    }).finally(()=>{if(!controller.signal.aborted)setLoading(false)}); }
    refresh();
    const timer=poll?window.setInterval(refresh,poll):undefined;
    return ()=>{controller.abort();window.clearInterval(timer)};
  },[path,poll]);
  return {data,error,loading};
}
export function Status({loading,error}:{loading?:boolean;error?:string}) {
  return <>{loading&&<p className="loading" role="status">Loading public data…</p>}{error&&<p className="error" role="alert">{error}</p>}</>;
}
export function Head({title,description,children}:{title:string;description:string;children?:React.ReactNode}) {
  return <header className="page-head"><div><h1>{title}</h1><p>{description}</p></div>{children}</header>;
}
export function Panel({title,subtitle,children,className=""}:{title:string;subtitle?:string;children:React.ReactNode;className?:string}) {
  return <section className={"panel "+className}><div className="panel-head"><h2>{title}</h2>{subtitle&&<p>{subtitle}</p>}</div>{children}</section>;
}
export function Evidence({item,onUse,onOpenEvidence,onFeedback,initiallyOpen,compact,hideRecordDetails=false,heading,statusNote}:{item:Finding;onUse?:(f:Finding)=>void;onOpenEvidence?:(f:Finding)=>void;onFeedback?:(f:Finding)=>void;initiallyOpen?:boolean;compact?:boolean;hideRecordDetails?:boolean;heading?:string;statusNote?:string|null}) {
  const e=item.evidence;
  const sourceRefs=Array.isArray(item.values.source_references)?item.values.source_references as {dataset:string;url:string}[]:[];
  const values=Object.entries(item.values).filter(([k,v])=>!["source_url","sha256"].includes(k)&&v!=null&&typeof v!=="object");
  const title=heading??(compact?item.text.replace(/\b[0-9a-f]{24,}\b:?\s*/gi,""):item.text);
  return <details className="evidence" open={initiallyOpen}><summary><span>{title}</span>{statusNote===undefined?<span className="tag">{label(e.verification_status)}</span>:
        statusNote&&<span className="meta">{statusNote}</span>}</summary>
    <div className="evidence-body"><div className="meta">{[...compact?[]:[e.document_id,e.project_id,e.contract_id],e.page?("Page "+e.page):e.section,e.publication_date,e.attribution_scope].filter(Boolean).join(" · ")}</div>
    {e.original_passage&&<blockquote>{e.original_passage}</blockquote>}
    <div className="actions">{sourceRefs.map(source=><a key={source.dataset} href={source.url} target="_blank" rel="noreferrer">{source.dataset} source <ExternalLink size={13}/></a>)}{!sourceRefs.length&&e.source_url&&<a href={e.source_url} target="_blank" rel="noreferrer">Original source <ExternalLink size={13}/></a>}
    {onOpenEvidence&&e.evidence_type==="document"&&<button className="secondary" onClick={()=>onOpenEvidence(item)}>Open supporting evidence</button>}
    {onUse&&e.evidence_type==="document"&&e.project_id&&<button className="secondary" onClick={()=>onUse(item)} >Use in review</button>}
    {onFeedback&&e.evidence_type==="document"&&e.project_id&&e.document_id&&e.document_version&&e.record_reference&&e.original_passage&&e.source_url&&
      <button type="button" className="secondary" onClick={()=>onFeedback(item)}>Record Feedback</button>}</div>
    {!hideRecordDetails&&<details className="technical-details"><summary>Record details</summary>
      {values.length>0&&<dl className="values">{values.map(([k,v])=><div key={k}><dt>{label(k)}</dt><dd>{String(v)}</dd></div>)}</dl>}
      <p className="meta break">Reference {e.record_reference}{e.document_version&&` · Version ${e.document_version}`}</p>
    </details>}</div>
  </details>;
}
const evidenceSections:[keyof Answer,string][]=[
  ["verified_numerical_findings","Verified analytical findings"],["documented_risks","Documented concerns"],
  ["relevant_historical_precedents","Historical precedents"],["conflicting_evidence","Conflicting evidence"],
  ["supporting_evidence","Supporting evidence"],
];
function investigationHeading(item:Finding) {
  if(item.values.kind==="signature")return "Contract award recorded";
  if(item.values.kind==="notice")return "Procurement notice published";
  if(item.evidence.evidence_type==="graph")return label(item.values.predicate);
  const [heading]=item.text.split("; source reporting classification:");
  return heading.replace(/^Unreviewed evidence candidate for ([^.;]+)\.?$/,"Source observation to review: $1")
    .replace(/\b[0-9a-f]{24,}\b:?\s*/gi,"");
}
const investigationDate=new Intl.DateTimeFormat("en-US",{dateStyle:"medium",timeZone:"UTC"});

export function Findings({bundle,onUse,onOpenEvidence,onFeedback,checklist=false,conversation,investigation=false,hideExecutionStatus=false}:{bundle:Bundle;onUse?:(f:Finding)=>void;onOpenEvidence?:(f:Finding)=>void;onFeedback?:(f:Finding)=>void;checklist?:boolean;investigation?:boolean;hideExecutionStatus?:boolean;conversation?:{summary?:string;supporting?:React.ReactNode;context?:React.ReactNode;scope:RequestData}}) {
  const {answer,generation}=bundle;
  const answerId=useId();
  const byClaim=new Map<string,Finding>();
  const seen=new Map<string,Finding>();
  const groups=[...evidenceSections,["proposed_actions",checklist?"Questions and actions for package review":"Suggested next steps"] as const]
    .map(([key,title])=>({key,title,items:(answer[key] as Finding[]).filter(item=>{
      const evidence=item.evidence;
      const identity=JSON.stringify([investigation&&evidence.evidence_type==="document"?null:item.text,evidence.evidence_type,evidence.record_reference,evidence.document_version,
        evidence.page,evidence.attribution_scope,evidence.verification_status,item.values]);
      const existing=byClaim.get(item.claim_id)??seen.get(identity);
      byClaim.set(item.claim_id,existing??item);
      if(existing)return false;
      seen.set(identity,item);
      return true;
    })}));
  const anchor=(id:string)=>`claim-${answerId}-${byClaim.get(id)?.claim_id??id}`;
  function evidenceLink(id:string,text:string) {
    return <a href={"#"+anchor(id)} onClick={()=>{
      const target=document.getElementById(anchor(id))?.querySelector("details");
      if(target){
        target.open=true;
        let enclosing=target.parentElement?.closest("details");
        while(enclosing){enclosing.open=true;enclosing=enclosing.parentElement?.closest("details");}
      }
    }}>{text}</a>;
  }
  const recordEvent=(item:Finding)=>item.values.kind==="signature"||item.values.kind==="notice";
  const renderedGroups=groups.filter(group=>group.key!=="proposed_actions"&&(!conversation?.supporting||group.key!=="verified_numerical_findings"));
  const sourceLinks=new Map<string,string>();
  if(conversation)for(const item of seen.values()){
    const passport=item.evidence;
    const refs=Array.isArray(item.values.source_references)?item.values.source_references as {dataset:string;url:string}[]:[];
    if(refs.length)for(const ref of refs)sourceLinks.set(ref.url,`World Bank ${ref.dataset}`);
    else if(passport.source_url){
      const url=passport.page&&passport.evidence_type==="document"?passport.source_url.split("#")[0]+`#page=${passport.page}`:passport.source_url;
      if(!sourceLinks.has(url))sourceLinks.set(url,passport.evidence_type==="document"
        ? `Project document${passport.page?` · page ${passport.page}`:""}` : "Publisher record");
    }
  }
  const firstPassage=conversation&&!generation.paragraphs.length&&!conversation.summary&&answer.execution_status==="answered"
    ? answer.supporting_evidence.find(item=>item.evidence.original_passage&&item.evidence.verification_status==="source_checked")
      ?? answer.relevant_historical_precedents.find(item=>item.evidence.original_passage&&item.evidence.verification_status==="source_checked")
    : undefined;
  const preview=firstPassage?.evidence.original_passage;
  const renderGroup=({key,title,items}:typeof groups[number])=>{
    const visible=investigation?items.filter(item=>!recordEvent(item)&&!("review_score" in item.values)):items;
    if(!visible.length)return null;
    const cards=visible.map(item=><div id={anchor(item.claim_id)} key={item.claim_id}>
      <Evidence item={item} onUse={onUse} onOpenEvidence={onOpenEvidence} onFeedback={onFeedback}
        compact={Boolean(conversation)||investigation} hideRecordDetails={investigation||Boolean(conversation)}
        heading={investigation?investigationHeading(item):undefined}
        statusNote={investigation?(/candidate|unreviewed/i.test(item.evidence.verification_status)?
          "Needs review":null):undefined}/>
    </div>);
    return conversation||investigation?<details className="score-details" key={key}><summary>{investigation&&key==="documented_risks"?"Document observations to review":title}</summary>{cards}</details>:
      <section key={key}><h3>{title}</h3>{cards}</section>;
  };
  const observations=groups.find(group=>group.key==="documented_risks")?.items??[];
  const topics=investigation?[...new Set(observations.map(item=>
    investigationHeading(item).replace(/^Source observation to review: /,"").replace(/\.$/,"")
  ))].slice(0,3):[];
  const datedEvents=new Set(answer.chronological_claim_ids).size;
  return <div className="findings"><div className="answer-intro">
    {!conversation&&!investigation&&!hideExecutionStatus&&<span className="tag blue"><ShieldCheck size={14}/>{generation.status}</span>}
    <p className={conversation?"copilot-direct":undefined}>{investigation&&answer.execution_status==="answered"
      ? `This investigation found ${observations.length} document ${observations.length===1?"observation":"observations"} to review and ${datedEvents} dated ${datedEvents===1?"entry":"entries"}.`
      : conversation?.summary??(firstPassage?
      (firstPassage.evidence.project_id?`The public documents for ${firstPassage.evidence.project_id} include this passage.`:"A public source reports the following."):
      answer.executive_summary)}</p></div>
    {topics.length>0&&<p className="meta"><strong>Topics to review</strong> · {topics.join("; ")}</p>}
    {preview&&firstPassage&&<blockquote>{preview.length>360?preview.slice(0,360)+"…":preview} {evidenceLink(firstPassage.claim_id,"Supporting evidence")}</blockquote>}
    {conversation?.context}
    {conversation?.supporting}
    {conversation&&generation.paragraphs.length>0&&<h3>Generated summary from cited passages</h3>}
    {generation.paragraphs.map((p,i)=><blockquote key={p.claim_id+i}>{p.excerpt} {byClaim.has(p.claim_id)&&evidenceLink(p.claim_id,"Supporting evidence")}</blockquote>)}
    {answer.chronological_claim_ids.length>0&&<details className="evidence"><summary>Timeline</summary>
        {investigation&&<p className="meta">Use the dated entries as a chronology. Confirm any relationship between a notice and an award separately.</p>}
      <ol>{[...new Set(answer.chronological_claim_ids)].flatMap(id=>{
        const item=byClaim.get(id);
        if(!item)return [];
        const stamp=String(item.values.event_date??item.values.observation_date??item.values.report_date??item.evidence.publication_date??"");
        if(!investigation)return [<li key={id}>{evidenceLink(id,`${stamp} ${item.text}`.trim())}</li>];
        const date=Number.isFinite(Date.parse(stamp))?investigationDate.format(new Date(stamp)):stamp;
        const title=investigationHeading(item);
        return [<li key={id}>{date} · {recordEvent(item)?
          <>{title}{item.evidence.source_url&&<> · <a href={item.evidence.source_url} target="_blank" rel="noreferrer">Publisher source</a></>}</>:
          evidenceLink(id,title)}</li>];
      })}</ol></details>}
    {renderedGroups.map(renderGroup)}
    {conversation&&sourceLinks.size>0&&<section><h3>Sources</h3>
      <div className="copilot-sources">{[...sourceLinks].slice(0,4).map(([url,text])=><a key={url} href={url} target="_blank" rel="noreferrer">{text} <ExternalLink size={13}/></a>)}</div>
      {sourceLinks.size>4&&<details className="technical-details"><summary>More sources</summary><div className="copilot-sources">
        {[...sourceLinks].slice(4).map(([url,text])=><a key={url} href={url} target="_blank" rel="noreferrer">{text} <ExternalLink size={13}/></a>)}
      </div></details>}
    </section>}
    {!investigation&&([["Information gaps",answer.information_gaps],["Limitations",answer.confidence_limitations],["Specialist review",answer.human_review_requirements]] as const).map(([title,items])=>items.length>0&&<section key={title}><h3>{title}</h3><ul>{[...new Set(items)].map(text=><li key={text}>{text}</li>)}</ul></section>)}
    {!investigation&&groups.filter(group=>group.key==="proposed_actions").map(renderGroup)}

  </div>;
}
export function Exports({kind,request}:{kind:string;request:RequestData}) {
  const [error,setError]=useState("");
  return <><div className="actions print-hide">{["csv","md"].map(format=><button key={format} className="secondary" onClick={()=>{setError("");download(kind,format,request).catch((e:Error)=>setError(e.message))}}><ArrowDownToLine size={15}/>{format==="md"?"Markdown":"CSV"}</button>)}<button className="secondary" onClick={()=>window.print()}><Printer size={15}/>Print</button></div><Status error={error}/></>;
}
export function Field({label,children}:{label:string;children:React.ReactNode}) {return <label className="field"><span>{label}</span>{children}</label>}
