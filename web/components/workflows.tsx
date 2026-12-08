"use client";
import {FormEvent,useState} from "react";
import {ArrowUpRight, Bot, Search, Send, SlidersHorizontal} from "lucide-react";
import {api,Bundle,Finding,Health,label,post,query,RequestData,usd} from "./data";
import {Evidence,Exports,Field,Findings,Head,Panel,Status,useData} from "./shared";
import {Edge,Graph} from "./graph";

export function useWorkflow(kind:string) {
  const [result,setResult]=useState<Bundle|null>(null);
  const [request,setRequest]=useState<RequestData|null>(null);
  const [loading,setLoading]=useState(false), [error,setError]=useState("");
  async function run(data:RequestData, generate=false) {
    setLoading(true);setError("");
    try {const result=await api<Bundle>(`workflow/${kind}?generate=${generate}`,post(data));setResult(result);setRequest(data);return result;}
    catch(e){setError((e as Error).message);return null;}
    finally{setLoading(false);}
  }
  return {result,request,loading,error,run};
}
export function Copilot({health,onUse}:{health:Health|null;onUse:(f:Finding)=>void}) {
  const work=useWorkflow("copilot");
  const [question,setQuestion]=useState(""),[project,setProject]=useState(""),[generate,setGenerate]=useState(false);
  const [history,setHistory]=useState<{question:string;answer:Bundle}[]>([]);
  const examples=["How many contracts were signed?","Investigate project P900001","Find works procurement regulations","Show works award benchmarks in 2024"];
  return <><Head title="Procurement Copilot" description="Ask procurement questions and inspect the underlying public evidence."/>
    <Panel title="New question" subtitle="Keep a project ID selected for scoped follow-ups. Each question is independently checked.">
      <form onSubmit={async e=>{e.preventDefault();const result=await work.run({question,...(project?{project_id:project}:{})},generate);if(result){setHistory(prev=>[{question,answer:result},...prev]);setQuestion("");}}}>
        <Field label="Question"><textarea rows={3} value={question} required onChange={e=>setQuestion(e.target.value)} placeholder="Ask about procurement, evidence or a project…"/></Field>
        <div className="actions"><Field label="Project ID"><input placeholder="Optional" value={project} pattern="P[0-9]{6}" onChange={e=>setProject(e.target.value.toUpperCase())}/></Field>
          {health?.generation.endsWith(" configured")&&<label><input type="checkbox" checked={generate} onChange={e=>setGenerate(e.target.checked)}/> Generate evidence synopsis</label>}
          <button className="primary" disabled={work.loading}><Send size={16}/>Ask Copilot</button></div>
      </form>
      {!history.length&&<div className="chips">{examples.map(q=><button className="secondary" key={q} onClick={()=>setQuestion(q)}>{q}</button>)}</div>}
    </Panel>
    <Status loading={work.loading} error={work.error}/>
    {history.map((turn,i)=><Panel key={i} title={turn.question}><Findings bundle={turn.answer} onUse={onUse}/></Panel>)}
  </>;
}

type SearchRow = {project_id:string;project_name?:string;status?:string;country_raw?:string;contract_id?:string;notice_id?:string;
  description_raw?:string;signing_date?:string;source_publication_date?:string;eligible_usd?:string};
export function Detective({initial,onUse}:{initial:string;onUse:(f:Finding)=>void}) {
  const [q,setQ]=useState(initial),[search,setSearch]=useState(initial),[offset,setOffset]=useState(0);
  const [project,setProject]=useState(initial),[contract,setContract]=useState("");
  const found=useData<{items:SearchRow[];next_offset:number|null}>(`search/${contract?"contracts":"projects"}?`+query({q:search,limit:8,offset}));
  const profile=useData<{items:SearchRow[]}>(project?`search/projects?q=${project}&limit=1`:null);
  const contracts=useData<{items:SearchRow[]}>(project?`search/contracts?project=${project}&limit=8`:null);
  const notices=useData<{items:SearchRow[]}>(project?`search/notices?project=${project}&limit=8`:null);
  const work=useWorkflow("investigations");
  const result=work.result?.answer;
  const edges:Edge[]=(result?.supporting_evidence??[]).filter(x=>x.evidence.evidence_type==="graph").map(f=>({
    from:String(f.values.from_id??f.evidence.project_id),to:String(f.values.to_id),
    kind:label(f.values.predicate),candidate:/unreviewed|candidate/i.test(f.evidence.verification_status),
  }));
  return <><Head title="Procurement Detective" description="Reconstruct public project timelines and inspect source-backed relationships."/>
  <Panel title="Find a project or contract"><form className="actions" onSubmit={e=>{e.preventDefault();setOffset(0);setSearch(q)}}>
    <Field label="Record type"><select value={contract?"contracts":"projects"} onChange={e=>{setContract(e.target.value==="contracts"?"search":"");setOffset(0)}}><option value="projects">Projects</option><option value="contracts">Contracts</option></select></Field>
    <Field label="Identifier or description"><input value={q} onChange={e=>setQ(e.target.value)} placeholder="P900001 or project name"/></Field><button className="primary"><Search size={15}/>Search</button></form>
    <Status {...found}/>
    <div className="table-scroll"><table><thead><tr><th>Identifier</th><th>Public record</th><th>Context</th><th>Action</th></tr></thead><tbody>
      {found.data?.items.map(r=><tr key={r.contract_id??r.project_id}><td className="mono">{r.contract_id??r.project_id}</td><td>{r.project_name??r.description_raw}</td><td>{r.country_raw??r.project_id}</td><td><button className="text-button" onClick={()=>{setProject(r.project_id);work.run({question:"Investigate public procurement history",project_id:r.project_id,...(r.contract_id?{contract_id:r.contract_id}:{})})}}>Investigate <ArrowUpRight size={15}/></button></td></tr>)}
    </tbody></table></div>{found.data?.items.length===0&&<p className="empty">No matching public records.</p>}
    <div className="actions">{offset>0&&<button className="secondary" onClick={()=>setOffset(Math.max(offset-8,0))}>Previous</button>}{found.data?.next_offset!=null&&<button className="secondary" onClick={()=>setOffset(found.data!.next_offset!)}>Next</button>}</div>
  </Panel>
  <Status loading={work.loading} error={work.error}/>
  {project&&<Panel title={profile.data?.items[0]?.project_name??project} subtitle={`${project} · ${profile.data?.items[0]?.status??"Public project"}`}>
    <button className="secondary" onClick={()=>work.run({question:"Investigate public procurement history",project_id:project,limit:9})}>Run project investigation</button>
    <div className="split"><div><h3>Public award records</h3><ul>{contracts.data?.items.map(r=><li key={r.contract_id}><button className="text-button" onClick={()=>work.run({question:"Investigate this contract",project_id:project,contract_id:r.contract_id})}>{r.contract_id}</button> {r.signing_date} · {usd(r.eligible_usd)}</li>)}</ul></div>
    <div><h3>Public notices</h3><ul>{notices.data?.items.map(r=><li key={r.notice_id}>{r.source_publication_date} · {r.notice_id}</li>)}</ul></div></div>
  </Panel>}
  {work.result&&<><Panel title="Project relationships"><Graph edges={edges}/></Panel><Panel title="Investigation report">
    {work.request&&<Exports kind="investigations" request={work.request}/>}<Findings bundle={work.result} onUse={onUse}/></Panel></>}
  </>;
}

const packageFields=[["country","Country"],["sector","Sector"],["category","Procurement category"],["method","Procurement method"],
  ["estimated_value","Estimated value"],["currency","Currency"],["planned_duration_days","Planned duration (days)"],
  ["description","Technical characteristics"],["project_characteristics","Implementation context"],["risk_information","Known risks and constraints"]] as const;
const defaults=["Fictional coast","watershed","works","Request for Bids","1000000","USD","150","Utility locations and works procurement schedule","Harborview water infrastructure and site readiness","Tender utility clearance"];
export function Planning({onUse}:{onUse:(f:Finding)=>void}) {
  const work=useWorkflow("prevention");
  const [demo,setDemo]=useState(false);
  function run(e:FormEvent<HTMLFormElement>) {
    e.preventDefault();const form=new FormData(e.currentTarget);
    const pack:Record<string,unknown>=Object.fromEntries(form);
    pack.estimated_value=Number(pack.estimated_value);pack.planned_duration_days=Number(pack.planned_duration_days);
    work.run({question:"Prepare a preventive procurement checklist",package:pack});
  }
  return <><Head title="Planning & prevention" description="Review a proposed package against attributed institutional experience."/>
    <Panel title="Proposed procurement package" subtitle="Historical recommendations are advisory and require specialist review.">
      <button className="secondary" onClick={()=>setDemo(!demo)}>{demo?"Clear form":"Load hypothetical works package"}</button>
      <form key={String(demo)} onSubmit={run}><div className="form-grid">{packageFields.map(([key,title],i)=><Field key={key} label={title}><input name={key} defaultValue={demo?defaults[i]:""} required maxLength={240}
        type={key==="estimated_value"||key==="planned_duration_days"?"number":"text"} min={key==="planned_duration_days"?1:0} pattern={key==="currency"?"[A-Z]{3}":undefined}/></Field>)}
        <Field label="Procurement stage"><select name="stage"><option value="planning">Planning</option><option value="implementation">Implementation</option><option value="competition_evaluation">Competition and evaluation</option></select></Field></div>
        <button className="primary" disabled={work.loading}>Generate checklist</button></form>
    </Panel><Status {...work}/>
    {work.result&&<Panel title="Preventive checklist">{work.request&&<Exports kind="prevention" request={work.request}/>}<Findings bundle={work.result} onUse={onUse}/></Panel>}
  </>;
}

export function Attention() {
  const work=useWorkflow("attention");
  const [previous,setPrevious]=useState<string[]>([]);
  const priorities=(work.result?.answer.proposed_actions??[]).filter(x=>"review_score" in x.values);
  return <><Head title="Management attention" description="Prioritize follow-up using transparent review weights and public evidence."/>
    <Panel title="Prioritization weights" subtitle="Decision-support scores use observed inputs and design assumptions. Use Data quality for grouped information requests.">
      <form className="actions" onSubmit={e=>{e.preventDefault();const form=new FormData(e.currentTarget);setPrevious(priorities.map(x=>x.evidence.project_id!));
        work.run({question:"Review portfolio priority",region:String(form.get("region")||"")||undefined,limit:10,
          weights:Object.fromEntries(["exposure","closing","concern"].map(k=>[k,Number(form.get(k))]))});}}>
        <Field label="Region"><input name="region" defaultValue="europe and central asia"/></Field>
        {["exposure","closing","concern"].map(k=><Field key={k} label={label(k)+" weight"}><input className="short" name={k} type="number" defaultValue={1} min={0} max={10} step={0.1} required/></Field>)}
        <button className="primary" disabled={work.loading}><SlidersHorizontal size={16}/>Rank projects</button>
      </form>
    </Panel><Status {...work}/>
    {work.result&&<Panel title="Review queue"><div className="table-scroll"><table><thead><tr><th>Project</th><th>Score</th><th>Previous rank</th><th>Eligible exposure</th><th>Urgency</th><th>Reliability</th></tr></thead><tbody>
      {priorities.map(f=><tr key={f.claim_id}><td>{String(f.values.project_name)} <small>{f.evidence.project_id}</small></td><td>{String(f.values.review_score??"Unknown")}</td><td>{previous.includes(f.evidence.project_id!)?previous.indexOf(f.evidence.project_id!)+1:"—"}</td><td>{usd(f.values.eligible_reported_amount_usd)}</td><td>{String(f.values.intervention_urgency??"Unknown")}</td><td>{String(f.values.information_reliability??"Unknown")}</td></tr>)}</tbody></table></div>
      <Findings bundle={work.result}/></Panel>}
  </>;
}

export function Reports() {
  const work=useWorkflow("management");
  return <><Head title="Management reports" description="Export verified portfolio briefings and evidence for specialist review."/>
    <Panel title="Create a briefing"><form className="actions" onSubmit={e=>{e.preventDefault();const form=new FormData(e.currentTarget);work.run({question:"Prepare a management briefing",project_id:String(form.get("project")||"")||undefined,group_by:String(form.get("group"))});}}>
      <Field label="Project ID"><input name="project" placeholder="Optional" pattern="P[0-9]{6}"/></Field><Field label="Group by"><select name="group">{["year","region","category","method","total"].map(k=><option key={k} value={k}>{label(k)}</option>)}</select></Field><button className="primary" disabled={work.loading}>Generate briefing</button></form></Panel>
    <Status {...work}/>{work.result&&<Panel title="Management briefing">{work.request&&<Exports kind="management" request={work.request}/>}<Findings bundle={work.result}/></Panel>}
  </>;
}
