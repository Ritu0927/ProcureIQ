"use client";
import {useEffect,useRef,useState} from "react";
import {ExternalLink, ShieldCheck} from "lucide-react";
import {Health,label,number,Portfolio,query} from "./data";
import {Exports,Field,Head,Panel,Status,useData} from "./shared";
import {ReliabilityInfo} from "./scoring";
import {useWorkflow} from "./workflows";

const issueLabels:Record<string,string>={
  ambiguous_relationship:"Multiple plausible record links",
  candidate_classification_difference:"Possible classification difference",
  invalid_chronology:"Dates are inconsistent",
  no_verified_relationship:"Record link needs verification",
  orphan_project:"Project reference could not be matched",
  rejected_only:"All candidate links were rejected",
  same_day_notice:"Notice dates need confirmation",
  unknown_freshness:"Update date unavailable",
  unmatched_record:"No matching record found",
  unproven_child_key:"Sub-record identifier needs confirmation",
  unresolved_allocation:"Supplier allocations need reconciliation",
};

type QualityData={next_offset:number|null;historical?:{review_rows:{review_type:string;allocation_rows:number}[];supplier_candidates:number;historical_missing:{missing_reference:number;missing_description:number;missing_global_practice:number};unresolved_geography:{source_key:string;example_raw_label:string;contracts:number}[];source:{source_url:string}};totals:{source_flags:number;grouped_requests:number;bundled_requests:number};
  followups:{entity_type:string;entity_key:string;project_id:string|null;contract_id:string|null;gap:string;
             priority:number;flag_count:number;follow_up:string;affected_capability:string}[];
  flags:{rule_id:string;dimension:string;recommendation:string;count:number}[];
  scores:{entity_type:string;entities:number;mean_information_reliability:number|null}[];
  sources:{dataset:string;retrieval_at:string;source_url:string}[];
  availability:{input:string;availability_state:string;follow_up:string}[];scope:string};
const reviewLabels:Record<number,string>={1:"Check before using",2:"Confirm before comparing",3:"Follow up as needed",4:"Source interpretation"};

type ChecklistTarget={project:string|null;contract:string|null;notice?:boolean};
function Checklist({target,onClose}:{target:ChecklistTarget;onClose:()=>void}) {
  const dialog=useRef<HTMLDialogElement>(null);
  const work=useWorkflow("information-requests");
  useEffect(()=>{
    const element=dialog.current;
    element?.showModal();
    return ()=>element?.close();
  },[]);
  return <dialog className="feedback-dialog" ref={dialog} aria-labelledby="quality-checklist-title"
    onCancel={event=>{event.preventDefault();onClose();}}>
    <div className="feedback-heading"><h2 id="quality-checklist-title">Information request checklist</h2>
      <button className="secondary" type="button" onClick={onClose}>Close checklist</button></div>
    {target.project&&<p>Project {target.project}</p>}
    {target.notice&&<p>This checklist covers the associated project. Use the notice’s publisher source to verify its dates or details.</p>}
    <button type="button" className="primary" disabled={work.loading} onClick={()=>work.run({
      question:"Generate an information request checklist",project_id:target.project??undefined,contract_id:target.contract??undefined,
    })}>Generate checklist</button>
    <Status {...work}/>
    {work.result&&<>
      {work.result.answer.proposed_actions.length?<ul>{work.result.answer.proposed_actions.map(action=><li key={action.claim_id}>
        {typeof action.values.follow_up==="string"?action.values.follow_up:action.text}{action.evidence.source_url&&<> · <a href={action.evidence.source_url} target="_blank" rel="noreferrer">Open source</a></>}
      </li>)}</ul>:<p>No checklist actions are available for this record.</p>}
      {work.result.answer.information_gaps.length>0&&<ul>{work.result.answer.information_gaps.map(gap=><li key={gap}>{gap}</li>)}</ul>}
      {work.request&&<Exports request={work.request} kind="information-requests"/>}
    </>}
  </dialog>;
}

function OriginalFlags({params}:{params:string}) {
  const [open,setOpen]=useState(false),[offset,setOffset]=useState(0);
  const data=useData<{items:{rule_id:string;recommendation:string;source_url:string}[];next_offset:number|null}>(
    open?"quality/originals?"+params+"&offset="+offset:null,
  );
  return <details onToggle={event=>setOpen(event.currentTarget.open)}><summary>Original flags</summary>
    {open&&<><Status {...data}/><ul>{!data.loading&&data.data?.items.map((flag,index)=>
      <li key={index}>{issueLabels[flag.rule_id]??label(flag.rule_id)}. {flag.recommendation}
        {flag.source_url&&<> <a href={flag.source_url} target="_blank" rel="noreferrer">Open publisher source</a></>}
      </li>)}</ul>
      {offset>0&&<button type="button" className="text-button" onClick={()=>setOffset(Math.max(0,offset-20))}>Previous flags</button>}
      {data.data?.next_offset!=null&&<button type="button" className="text-button" onClick={()=>setOffset(data.data!.next_offset!)}>Next flags</button>}
    </>}
  </details>;
}

function QualityTransparency({portfolioScope}:{portfolioScope:string}) {
  const [rule,setRule]=useState("");
  const [diagnostics,setDiagnostics]=useState(false),[diagnosticOffset,setDiagnosticOffset]=useState(0);
  const [checklist,setChecklist]=useState<ChecklistTarget|null>(null);
  const allIssues=useData<QualityData>("quality");
  const selectedIssues=useData<QualityData>(diagnostics&&(rule||diagnosticOffset)?"quality?"+query({rule,offset:diagnosticOffset}):null);
  const data=rule||diagnosticOffset?selectedIssues:allIssues;
  const reliability=useData<Portfolio>("portfolio?"+portfolioScope+"&award_series=current_step");
  return <>
  <p className="meta">Supplier identifiers are source-specific. A combined unique supplier count is unavailable until cross-series identities can be verified.</p>
  <p className="meta">These scores measure how records pass the implemented checks. They do not independently verify the facts reported in the sources.</p>
  <Panel title="Information reliability" className="reliability-panel"
    subtitle={portfolioScope ? "Current STEP awards (FY2020 onward) matching the applied portfolio filters" : "Current STEP awards (FY2020 onward)"}>
    <Status {...reliability}/>
    {reliability.data && <>
      <strong className="large">{reliability.data.summary.reliability==null?"—":`${(reliability.data.summary.reliability*100).toFixed(1)}%`}</strong>
      {reliability.data.reliability_dimensions.length?
        <ReliabilityInfo dimensions={reliability.data.reliability_dimensions} count={reliability.data.summary.contracts}/>:
        <p>Comparable reliability is unavailable for the selected filters. This measure covers Current STEP contracts only.</p>}
    </>}
  </Panel>
    <details className="panel technical-details" onToggle={event=>setDiagnostics(event.currentTarget.open)}>
      <summary>Source diagnostics</summary>
      <p className="meta">Certified snapshot. Includes unverified links, rejected and ambiguous matches, same-day patterns and repeated workbook keys. Automated flags can overlap.</p>
      <Field label="Information issue"><select value={rule} onChange={event=>{setRule(event.target.value);setDiagnosticOffset(0);}}>
        <option value="">All information issues</option>
        {allIssues.data?.flags.map(flag=><option value={flag.rule_id} key={flag.rule_id}>{issueLabels[flag.rule_id]??label(flag.rule_id)}</option>)}
      </select></Field>
      <Status {...data}/>
      {data.data?.totals&&<p><strong>{number(data.data.totals.source_flags)}</strong> source flags across <strong>{number(data.data.totals.grouped_requests)}</strong> grouped requests.</p>}
      <details><summary>Source quality flags</summary><div className="table-scroll"><table><thead><tr><th>Rule</th><th>Dimension</th><th>Count</th><th>Follow-up</th></tr></thead><tbody>
        {data.data?.flags.map(f=><tr key={f.rule_id}><td>{label(f.rule_id)}</td><td>{label(f.dimension)}</td><td>{number(f.count)}</td><td>{f.recommendation}</td></tr>)}
      </tbody></table></div></details>
      {diagnostics&&<div className="table-scroll"><table><thead><tr><th>Review order</th><th>Record</th><th>Information gap</th><th>Suggested action</th><th>Details</th></tr></thead><tbody>
      {data.data?.followups.map(f=><tr key={f.entity_type+f.entity_key+f.gap}>
        <td>{reviewLabels[f.priority]}</td><td>{f.project_id??"Project unknown"}<small>{label(f.entity_type)}</small></td>
        <td>{label(f.gap)}<small>{f.affected_capability}</small></td><td>{f.follow_up}</td>
        <td><OriginalFlags key={rule} params={query({entity_type:f.entity_type,entity_key:f.entity_key,gap:f.gap,rule})}/>
        {(f.project_id||f.contract_id)&&<button className="text-button" type="button"
          onClick={()=>setChecklist({project:f.project_id,contract:f.contract_id,notice:f.entity_type==="notice"})}>Prepare follow-up checklist</button>}</td>
      </tr>)}</tbody></table></div>}
      <div className="actions">
        {diagnosticOffset>0&&<button className="secondary" disabled={data.loading} onClick={()=>setDiagnosticOffset(Math.max(0,diagnosticOffset-10))}>Previous diagnostic records</button>}
        {data.data?.next_offset!=null&&<button className="secondary" disabled={data.loading} onClick={()=>setDiagnosticOffset(data.data!.next_offset!)}>Next diagnostic records</button>}
      </div>
    </details>
  {allIssues.data?.historical&&<details className="technical-details"><summary>Historical source gaps and follow-up</summary>
      <p>{number(allIssues.data.historical.supplier_candidates)} shared raw supplier IDs await cross-series verification.</p>
      <p>{number(allIssues.data.historical.review_rows.find(row=>row.review_type==="Unknown")?.allocation_rows)} allocation rows have an unknown review type.</p>
      {allIssues.data.historical.unresolved_geography.map(row=><p key={row.source_key}>{row.example_raw_label} · {number(row.contracts)} contracts. Confirm the source classification before grouping.</p>)}
      <p>{number(allIssues.data.historical.historical_missing.missing_reference)} rows lack borrower references. {number(allIssues.data.historical.historical_missing.missing_description)} lack descriptions. {number(allIssues.data.historical.historical_missing.missing_global_practice)} lack a reported Global Practice classification.</p>
      <p>Confirm unequal reported allocations with source documentation before using them in benchmarks.</p>
      <a href={allIssues.data.historical.source.source_url} target="_blank" rel="noreferrer">Historical source snapshot</a>
    </details>}
  <Status {...allIssues}/>
  <div className="chart-grid"><Panel title="Reliability by record type" subtitle="Certified current release quality rules">{allIssues.data?.scores.map(s=><p key={s.entity_type}>{label(s.entity_type)} · {number(s.entities)} records · {s.mean_information_reliability==null?"Unknown":`${(s.mean_information_reliability*100).toFixed(1)}%`}</p>)}</Panel>
  <Panel title="Source freshness" subtitle="Retrieval dates for the public datasets">{allIssues.data?.sources.map(s=><p key={s.dataset}><a href={s.source_url} target="_blank" rel="noreferrer">{label(s.dataset)}</a> · {s.retrieval_at.slice(0,10)}</p>)}</Panel></div>
  <Panel title="Public data availability" subtitle="Unresolved coverage for lifecycle and risk analysis">
    {allIssues.data?.availability.map(item=><p key={item.input}><strong>{label(item.input)}</strong> · {item.availability_state}. {item.follow_up}</p>)}
  </Panel>
    {checklist&&<Checklist target={checklist} onClose={()=>setChecklist(null)}/>}
  </>;
}

function ClassificationMethodology() {
  const [open,setOpen]=useState(false);
  const catalog=useData<{classifications:{mapping_provenance:string;native_reference_url?:string}[]}>(
    open?"sectors":null,
  );
  const links=[...new Set(catalog.data?.classifications.flatMap(row=>[row.mapping_provenance,row.native_reference_url])
    .filter((url):url is string=>Boolean(url)))];
  return <details className="panel technical-details" onToggle={event=>setOpen(event.currentTarget.open)}>
    <summary>Sector classification methodology</summary>
    <p>Sector filters use World Bank reference mappings, including matches verified only at the parent sector. Subsector filters require a verified subsector match.</p>
    <p>Unmapped records remain in the portfolio when no sector filter is applied. Original publisher labels and mapping provenance remain in the data.</p>
    <Status {...catalog}/>
    <ul>{links.map((url,index)=><li key={url}><a href={url} target="_blank" rel="noreferrer">World Bank classification reference {links.length>1?index+1:""}</a></li>)}</ul>
  </details>;
}

type Transparency={retrieval:{recall_at_10:number;questions:number;target:number;labels:string;architecture:string;coverage:string};
  citations:number;databricks:{artifact:string;matched:number;failed:number;quality:number};models:string;phase7_tests:number;sources:string[]};
export function TransparencyPage({health,portfolioScope}:{health:Health|null;portfolioScope:string}) {
  const data=useData<Transparency>("transparency");
  const d=data.data;
  return <><Head title="About & Transparency" description="Data lineage, evaluation evidence and deployment status."/><Status {...data}/>
    <div className="chart-grid"><Panel title="Retrieval evaluation"><strong className="large">{d?(d.retrieval.recall_at_10*100).toFixed(0)+"%":"—"}</strong><p>Exact-anchor Recall@10 on {d?.retrieval.questions??"—"} provisional questions. Target {d?d.retrieval.target*100+"%":"—"} remains unmet.</p><p>{d?.retrieval.architecture}</p><p>{d?.retrieval.coverage}</p></Panel>
    <Panel title="Databricks validation"><strong className="large">{d?.databricks.matched??"—"} matched</strong><p>{d?.databricks.failed??"—"} failures · {d?.databricks.quality??"—"} quality checks passed</p><p>{d?.databricks.artifact}</p><p>{health?.analytics}</p></Panel></div>
    <div className="chart-grid"><Panel title="Evidence and sources"><p><ShieldCheck size={16}/> {d?.citations??"—"} automated Phase 7 citation checks. Specialist adjudication remains pending.</p><ul>{d?.sources.map(s=><li key={s}>{s}</li>)}</ul></Panel>
    <Panel title="Model and simulation status"><p>{d?.models}</p><p>The Digital Twin uses seeded assumptions. The Copilot checks publisher citations and warehouse calculations.</p><p>{health?.generation} · {d?.phase7_tests??"—"} Phase 7 tests</p></Panel></div>
    <QualityTransparency portfolioScope={portfolioScope}/>
    <ClassificationMethodology/>
    <Panel title="Service architecture"><p>Next.js UI → FastAPI → bounded LangGraph workflow → read-only DuckDB and versioned evidence. Databricks serves approved queries when configured. Specialist feedback is isolated in application storage.</p><a href="http://127.0.0.1:8000/docs" target="_blank" rel="noreferrer">OpenAPI documentation <ExternalLink size={14}/></a></Panel>
  </>;
}
