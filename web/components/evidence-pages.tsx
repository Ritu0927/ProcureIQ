"use client";
import {useState} from "react";
import {ExternalLink, FileSearch, ShieldCheck} from "lucide-react";
import {api,Finding,Health,label,number,Passport,post,query} from "./data";
import {Evidence,Exports,Field,Findings,Head,Panel,Status,useData} from "./shared";
import {useWorkflow} from "./workflows";

type Doc={version_id:string; title:string; document_id:string; kind:string; publication_date:string|null;
  edition:string|null; download_url:string|null; parse_status:string; project_ids:string[]; page_count:number; observations:number};
export function Documents({health,onUse}:{health:Health|null;onUse:(f:Finding)=>void}) {
  const [filters,setFilters]=useState<Record<string,string>>({}),[offset,setOffset]=useState(0);
  const [selected,setSelected]=useState(""),[write,setWrite]=useState(""),[writeError,setWriteError]=useState(false);
  const page=useData<{items:Doc[];observations:Record<string,Finding[]>;next_offset:number|null}>("documents?"+query({...filters,offset,limit:10}));
  const differences=useData<{items:Finding[]}>("comparisons?"+query({project:filters.project}));
  const pairs=[...new Map(differences.data?.items.map(f=>[String(f.values.id),f])).values()];
  const pair=differences.data?.items.filter(f=>f.values.id===(selected||pairs[0]?.values.id))??[];
  return <><Head title="Document intelligence" description="Search archived documents and compare sourced procurement observations."/>
  <Panel title="Document search"><form className="form-grid" onSubmit={e=>{e.preventDefault();setOffset(0);setSelected("");setFilters(Object.fromEntries(Array.from(new FormData(e.currentTarget),([k,v])=>[k,String(v)])));}}>
    <Field label="Project ID"><input name="project" placeholder="Optional" pattern="P[0-9]{6}"/></Field>
    <Field label="Document type"><select name="kind"><option value="">Any document type</option>{["PAD","ISR","ICR","ICRR","PLAN","PPSD","POLICY","PPAR","SPD","GUIDANCE"].map(x=><option key={x}>{x}</option>)}</select></Field>
    <Field label="Topic"><input name="topic" placeholder="Subject or observation category"/></Field>
    <Field label="Verification status"><select name="status"><option value="">Any status</option><option value="unreviewed_candidate">Unreviewed candidate</option></select></Field>
    <Field label="Published from"><input name="start" type="date"/></Field><Field label="Published to"><input name="end" type="date"/></Field>
    <div><button className="primary"><FileSearch size={16}/>Search documents</button></div></form>
  <Status {...page}/>{page.data?.items.length===0&&<p className="empty">No archived documents match those filters.</p>}
  {page.data?.items.map(d=><details className="evidence" key={d.version_id}><summary><span>{d.title}</span><span className="tag">{d.kind}</span></summary>
    <div className="evidence-body"><p className="meta">{[d.document_id,d.publication_date,d.edition,d.parse_status,...d.project_ids].filter(Boolean).join(" · ")}</p>
    <p className="mono break">{d.version_id}</p>{d.download_url&&<a href={d.download_url} target="_blank" rel="noreferrer">Publisher copy <ExternalLink size={13}/></a>}
    <p>{d.observations} matching archived observations</p>
    {(page.data?.observations[d.version_id]??[]).map(x=><Evidence key={x.claim_id} item={x} onUse={onUse}/>)}</div></details>)}
  <div className="actions">{offset>0&&<button className="secondary" onClick={()=>setOffset(offset-10)}>Previous</button>}{page.data?.next_offset!=null&&<button className="secondary" onClick={()=>setOffset(page.data!.next_offset!)}>Next</button>}</div></Panel>
  <Panel title="Side-by-side comparison" subtitle="Candidate differences require specialist adjudication."><Status {...differences}/>
    {pairs.length>0?<><Field label="Comparison pair"><select value={selected||String(pairs[0].values.id)} onChange={e=>{setSelected(e.target.value);setWrite("")}}>{pairs.map(f=><option key={String(f.values.id)} value={String(f.values.id)}>{f.evidence.project_id} · {label(f.values.metric)} · {String(f.values.id).slice(0,8)}</option>)}</select></Field>
    <div className="split">{pair.map(f=><article className="comparison" key={f.claim_id}><div className="meta">{f.evidence.document_id} · Page {f.evidence.page}</div><blockquote>{f.evidence.original_passage}</blockquote><Evidence item={f} onUse={onUse}/></article>)}</div>
    <form className="form-grid" onSubmit={async e=>{e.preventDefault();const form=new FormData(e.currentTarget);setWriteError(false);setWrite("Saving review…");try{const r=await api<{review_id:number}>("comparisons/review",post({pair_id:pair[0].values.id,decision:form.get("decision"),rationale:form.get("rationale")},String(form.get("token"))));setWrite(`Review ${r.review_id} recorded.`)}catch(error){setWriteError(true);setWrite((error as Error).message)}}}>
      <Field label="Review decision"><select name="decision">{["needs review","explained by reporting scope","insufficient comparable evidence","documented revision"].map(x=><option key={x}>{x}</option>)}</select></Field>
      <Field label="Rationale"><input name="rationale" required maxLength={240}/></Field>
      <Field label="Local review token"><input name="token" type="password" required autoComplete="off"/></Field>
      <div><button className="primary" disabled={!health?.registry_writes}>Record decision</button></div>
    </form>{!health?.registry_writes&&<p className="meta">Recording is disabled until a local review token is configured.</p>}
    {write&&<p role={writeError?"alert":"status"}>{write}</p>}</>:<p className="empty">No comparable pairs for this project filter.</p>}</Panel>
  </>;
}

type QualityData={totals:{source_flags:number;grouped_requests:number;bundled_requests:number};
  followups:{entity_type:string;entity_key:string;project_id:string|null;contract_id:string|null;gap:string;
             priority:number;flag_count:number;follow_up:string;affected_capability:string}[];
  flags:{rule_id:string;dimension:string;recommendation:string;count:number}[];
  scores:{entity_type:string;entities:number;mean_information_reliability:number|null}[];
  sources:{dataset:string;retrieval_at:string;source_url:string}[];
  availability:{input:string;availability_state:string;follow_up:string}[];scope:string};
export function Quality() {
  const [rule,setRule]=useState("");
  const data=useData<QualityData>("quality?"+query({rule}));
  const work=useWorkflow("information-requests");
  return <><Head title="Data quality center" description="Triage source gaps, linkage uncertainty and publication freshness."/>
  <Panel title="Consolidated follow-up requests" subtitle="Priority orders information review. Grouped rows retain the original source flags.">
    {data.data?.totals&&<p><strong>{number(data.data.totals.source_flags)}</strong> source flags across <strong>{number(data.data.totals.grouped_requests)}</strong> grouped requests.</p>}
    {data.data?.followups.length===0&&<p className="empty">No grouped requests match this rule.</p>}
    <div className="table-scroll"><table><thead><tr><th>Priority</th><th>Record</th><th>Gap and capability</th><th>Suggested action</th><th>Source flags</th></tr></thead><tbody>
    {data.data?.followups.map(f=><tr key={f.entity_type+f.entity_key+f.gap}>
      <td>{f.priority}</td><td>{f.project_id??"Project unknown"}<small>{f.contract_id??f.entity_key}</small></td>
      <td>{label(f.gap)}<small>{f.affected_capability}</small></td><td>{f.follow_up}</td>
      <td><a target="_blank" rel="noreferrer" href={"/api/quality/originals?"+query({entity_type:f.entity_type,entity_key:f.entity_key,gap:f.gap,rule})}>{number(f.flag_count)} source flags (JSON)</a></td>
    </tr>)}</tbody></table></div>
  </Panel>
  <Panel title="Source quality flags" subtitle="Flags can overlap. Reliability measures information quality.">
    <Field label="Quality rule"><input value={rule} onChange={e=>setRule(e.target.value)} placeholder="e.g. unresolved_allocation"/></Field>
    <Status {...data}/><div className="table-scroll"><table><thead><tr><th>Issue</th><th>Dimension</th><th>Count</th><th>Follow-up</th></tr></thead><tbody>
      {data.data?.flags.map(f=><tr key={f.rule_id}><td>{label(f.rule_id)}</td><td>{label(f.dimension)}</td><td>{number(f.count)}</td><td>{f.recommendation}</td></tr>)}</tbody></table></div>
      {data.data?.flags.length===0&&<p className="empty">No flags match that rule.</p>}</Panel>
  <div className="chart-grid"><Panel title="Information reliability">{data.data?.scores.map(s=><p key={s.entity_type}>{label(s.entity_type)} · {number(s.entities)} records · {s.mean_information_reliability==null?"Unknown":`${(s.mean_information_reliability*100).toFixed(1)}%`}</p>)}</Panel>
  <Panel title="Source freshness">{data.data?.sources.map(s=><p key={s.dataset}><a href={s.source_url} target="_blank" rel="noreferrer">{label(s.dataset)}</a> · {s.retrieval_at.slice(0,10)}</p>)}</Panel></div>
  <Panel title="Information request checklist"><form className="actions" onSubmit={e=>{e.preventDefault();const form=new FormData(e.currentTarget);work.run({question:"Generate an information request checklist",project_id:String(form.get("project")||"")||undefined,contract_id:String(form.get("contract")||"")||undefined})}}>
    <Field label="Project ID"><input name="project" pattern="P[0-9]{6}" placeholder="P900001"/></Field>
    <Field label="Contract ID"><input name="contract" pattern="DS00005:[0-9]+" placeholder="Optional"/></Field><button className="primary" disabled={work.loading}>Generate checklist</button></form>
    <Status {...work}/>{work.result&&<>{work.request&&<Exports request={work.request} kind="information-requests"/>}<Findings bundle={work.result}/></>}</Panel>
  </>;
}

type RegistryEntry={id:string;version:number;recorded_at:string;event:{project_id:string;feedback:string;issue:string;evidence:Passport[]}};
export function Registry({health,selected,navigate}:{health:Health|null;selected:Finding|null;navigate:(view:string)=>void}) {
  const [status,setStatus]=useState(""),[error,setError]=useState(""),[refresh,setRefresh]=useState(0);
  const [history,setHistory]=useState<RegistryEntry[]>([]),[revision,setRevision]=useState<RegistryEntry|null>(null);
  const stats=useData<{registered_events:number;latest_feedback:Record<string,number>}>(`registry?refresh=${refresh}`);
  const [token,setToken]=useState("");
  const feedback=["recommendation useful","recommendation not applicable","evidence insufficient","evidence incorrect","intervention adopted","intervention declined","outcome pending","outcome observed"];
  async function loadHistory(){try{setError("");const result=await api<{items:RegistryEntry[]}>("registry/history",{headers:{"X-Review-Token":token}});setHistory(result.items);setStatus(result.items.length?"Audit history loaded.":"No registry entries yet.")}catch(e){setError((e as Error).message)}}
  return <><Head title="Institutional learning" description="Record specialist feedback in the separate, versioned intervention registry."/>
  <div className="card-grid registry-kpi"><Panel title="Recorded events"><strong>{number(stats.data?.registered_events)}</strong></Panel>
  <Panel title="Latest intervention states"><strong>{number(Object.values(stats.data?.latest_feedback??{}).reduce((a,b)=>a+b,0))}</strong></Panel></div>
  <Panel title="Record specialist feedback" subtitle="Supporting evidence is validated against the original archived passage.">
    {selected?<Evidence item={selected}/>:<p className="empty">Select “Use in review” on a document Evidence Passport, or choose an existing audit record below.</p>}
    {!selected&&!revision&&<button className="secondary" onClick={()=>navigate("documents")}>Find document evidence</button>}
    <form className="form-grid" key={revision?.id??selected?.claim_id??"new"} onSubmit={async e=>{e.preventDefault();setError("");setStatus("");const form=new FormData(e.currentTarget);const fields=Object.fromEntries([...form].filter(([,v])=>String(v)!==""));
      const evidence=revision?.event.evidence??(selected?[selected.evidence]:[]);
      try{const result=await api<{version:number}>("registry",post({event:{...fields,project_id:evidence[0]?.project_id,evidence},registry_id:revision?.id,expected_version:revision?.version??0},token));setStatus(`Version ${result.version} recorded.`);setRefresh(v=>v+1);setRevision(null)}catch(error){setError((error as Error).message)}}}>
      <Field label="Procurement issue"><input name="issue" defaultValue={revision?.event.issue} required maxLength={240}/></Field>
      <Field label="Proposed action"><input name="proposed_action" required maxLength={240}/></Field>
      <Field label="Responsible role"><input name="responsible_role" required maxLength={240}/></Field>
      <Field label="Reviewer role"><input name="reviewer_role" required maxLength={240}/></Field>
      <Field label="Event date"><input name="event_date" type="date" required/></Field>
      <Field label="Feedback classification"><select name="feedback">{feedback.map(x=><option key={x}>{x}</option>)}</select></Field>
      <Field label="Review status"><select name="review_status"><option>submitted</option><option>specialist reviewed</option><option>returned for clarification</option></select></Field>
      <Field label="Action taken"><input name="action_taken" maxLength={240}/></Field>
      <Field label="Observed outcome"><input name="observed_outcome" maxLength={240}/></Field>
      <Field label="Specialist feedback"><input name="specialist_feedback" maxLength={240}/></Field>
      <div><button className="primary" disabled={(!selected&&!revision)||!health?.registry_writes||!token}>{revision?"Append version":"Record feedback"}</button></div>
    </form>
    <div className="actions"><Field label="Local review token"><input type="password" autoComplete="off" value={token} onChange={e=>setToken(e.target.value)}/></Field>
    <button className="secondary" disabled={!health?.registry_writes||!token} onClick={loadHistory}>Load audit history</button></div>
    {!health?.registry_writes&&<p className="meta">Recording is disabled until a local review token is configured.</p>}
    {status&&<p role="status">{status}</p>}<Status error={error}/>
    {history.map(entry=><p key={entry.id+entry.version}>{entry.event.project_id} · Version {entry.version} · {entry.event.feedback} · {entry.recorded_at} <button className="text-button" onClick={()=>setRevision(entry)}>Append review</button></p>)}
  </Panel></>;
}

type Transparency={retrieval:{recall_at_10:number|null;questions:number|null;target:number|null;labels:string;architecture:string;coverage:string};
  citations:number;databricks:{artifact:string;matched:number;failed:number;quality:number};models:string;phase7_tests:number;sources:string[]};
export function TransparencyPage({health}:{health:Health|null}) {
  const data=useData<Transparency>("transparency");
  const d=data.data;
  return <><Head title="System transparency" description="Data lineage, evaluation evidence and local runtime status."/><Status {...data}/>
    <div className="chart-grid"><Panel title="Retrieval evaluation"><strong className="large">{d?.retrieval.recall_at_10==null?"Not evaluated":(d.retrieval.recall_at_10*100).toFixed(0)+"%"}</strong>{d?.retrieval.questions!=null&&<p>Exact-anchor Recall@10 on {d.retrieval.questions} provisional questions.</p>}<p>{d?.retrieval.architecture}</p><p>{d?.retrieval.coverage}</p></Panel>
    <Panel title="Databricks validation"><strong className="large">{d?.databricks.matched??"—"} matched</strong><p>{d?.databricks.failed??"—"} failures · {d?.databricks.quality??"—"} quality checks passed</p><p>{d?.databricks.artifact}</p><p>{health?.analytics}</p></Panel></div>
    <div className="chart-grid"><Panel title="Evidence and sources"><p><ShieldCheck size={16}/> {d?.citations??"—"} automated Phase 7 citation checks. Specialist adjudication remains pending.</p><ul>{d?.sources.map(s=><li key={s}>{s}</li>)}</ul></Panel>
    <Panel title="Model and simulation status"><p>{d?.models}</p><p>The Digital Twin uses seeded assumptions. The Copilot checks publisher citations and warehouse calculations.</p><p>{health?.generation} · {d?.phase7_tests??"—"} Phase 7 tests</p></Panel></div>
    <Panel title="Service architecture"><p>Next.js UI → FastAPI → bounded LangGraph workflow → read-only DuckDB and versioned evidence. Databricks serves approved queries when configured. Specialist feedback is isolated in application storage.</p><a href="http://127.0.0.1:8000/docs" target="_blank" rel="noreferrer">OpenAPI documentation <ExternalLink size={14}/></a></Panel>
  </>;
}
