"use client";
import {useEffect,useState} from "react";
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
export function Evidence({item,onUse}:{item:Finding;onUse?:(f:Finding)=>void}) {
  const e=item.evidence;
  const values=Object.entries(item.values).filter(([k,v])=>!["source_url","sha256"].includes(k)&&v!=null&&typeof v!=="object");
  return <details className="evidence"><summary><span>{item.text}</span><span className="tag">{label(e.verification_status)}</span></summary>
    <div className="evidence-body"><div className="meta">{[e.document_id,e.project_id,e.contract_id,e.page?("Page "+e.page):e.section,e.publication_date,e.attribution_scope].filter(Boolean).join(" · ")}</div>
    {e.original_passage&&<blockquote>{e.original_passage}</blockquote>}
    {values.length>0&&<dl className="values">{values.map(([k,v])=><div key={k}><dt>{label(k)}</dt><dd>{String(v)}</dd></div>)}</dl>}
    <p className="meta break">Reference {e.record_reference}{e.document_version&&` · Version ${e.document_version}`}</p>
    <div className="actions">{e.source_url&&<a href={e.source_url} target="_blank" rel="noreferrer">Original source <ExternalLink size={13}/></a>}
    {onUse&&e.evidence_type==="document"&&e.project_id&&<button className="secondary" onClick={()=>onUse(item)}>Use in review</button>}</div></div>
  </details>;
}
const sections:[keyof Answer,string][]=[
  ["verified_numerical_findings","Verified analytical findings"],["documented_risks","Documented concerns"],
  ["relevant_historical_precedents","Historical precedents"],["proposed_actions","Suggested actions"],
  ["supporting_evidence","Supporting evidence"],["conflicting_evidence","Conflicting evidence"],
];
export function Findings({bundle,onUse}:{bundle:Bundle;onUse?:(f:Finding)=>void}) {
  const {answer,generation}=bundle;
  return <div className="findings"><div className="answer-intro"><span className="tag blue"><ShieldCheck size={14}/>{generation.status}</span><p>{answer.executive_summary}</p></div>
    {generation.paragraphs.map(p=><blockquote key={p.claim_id}>{p.excerpt} <a href={"#claim-"+p.claim_id}>Evidence {p.claim_id.slice(0,8)}</a></blockquote>)}
    {answer.chronological_claim_ids.length>0&&<details className="evidence"><summary>Chronological evidence index</summary>
      <ol>{answer.chronological_claim_ids.map(id=>{const item=answer.supporting_evidence.concat(answer.documented_risks).find(f=>f.claim_id===id);return <li key={id}><a href={"#claim-"+id}>{String(item?.values.event_date??item?.values.observation_date??item?.values.report_date??item?.evidence.publication_date??"")} {item?.text}</a></li>})}</ol></details>}
    {sections.map(([key,title])=>{const items=answer[key] as Finding[];return items.length>0&&<section key={key}><h3>{title}</h3>
      {items.map((item,i)=><div id={"claim-"+item.claim_id} key={item.claim_id+i}><Evidence item={item} onUse={onUse}/></div>)}</section>})}
    {([["Information gaps",answer.information_gaps],["Limitations",answer.confidence_limitations],["Specialist review",answer.human_review_requirements]] as const).map(([title,items])=>items.length>0&&<section key={title}><h3>{title}</h3><ul>{items.map(text=><li key={text}>{text}</li>)}</ul></section>)}
  </div>;
}
export function Exports({kind,request}:{kind:string;request:RequestData}) {
  const [error,setError]=useState("");
  return <><div className="actions print-hide">{["csv","md"].map(format=><button key={format} className="secondary" onClick={()=>{setError("");download(kind,format,request).catch((e:Error)=>setError(e.message))}}><ArrowDownToLine size={15}/>{format==="md"?"Markdown":"CSV"}</button>)}<button className="secondary" onClick={()=>window.print()}><Printer size={15}/>Print</button></div><Status error={error}/></>;
}
export function Field({label,children}:{label:string;children:React.ReactNode}) {return <label className="field"><span>{label}</span>{children}</label>}
