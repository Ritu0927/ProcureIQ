"use client";
import {FormEvent,useCallback,useEffect,useState} from "react";
import {ArrowUpRight, Search} from "lucide-react";
import {api,Bundle,Finding,label,number,Portfolio,post,query,RequestData} from "./data";
import {Evidence,Exports,Field,Findings,Head,Panel,Status,useData} from "./shared";
import {briefingScope,CopilotHandoff,OpenRecord,PortfolioScope,rankingScope,ScopeSummary} from "./context";
import {FilterPicker} from "./filter-picker";
import {PreventiveChecklist} from "./preventive-checklist";

export function useWorkflow(kind:string) {
  const [result,setResult]=useState<Bundle|null>(null);
  const [request,setRequest]=useState<RequestData|null>(null);
  const [loading,setLoading]=useState(false), [error,setError]=useState("");
  const run=useCallback(async (data:RequestData, generate=false, token?:string) => {
    setLoading(true);setError("");
    try {const result=await api<Bundle>(`workflow/${kind}?generate=${generate}`,post(data,token));setResult(result);setRequest(data);return result;}
    catch(e){setError((e as Error).message);return null;}
    finally{setLoading(false);}
  },[kind]);
  return {result,request,loading,error,run};
}
type SearchRow = {project_id:string;project_name?:string;status?:string;country_name?:string;region_name?:string;reported_closing_date?:string;contract_id?:string;notice_id?:string;notice_type?:string;notice_url?:string;
  description_raw?:string;signing_date?:string;source_publication_date?:string;eligible_usd?:string;reported_usd?:string;award_series?:string;source_row?:number;source_url?:string;legacy_supplier?:string;suppliers?:{supplier_id:string;supplier:string}[]};
const projectDate=new Intl.DateTimeFormat("en-US",{dateStyle:"medium",timeZone:"UTC"});
const reportedMoney=new Intl.NumberFormat("en-US",{style:"currency",currency:"USD"});
const displayDate=(value?:string)=>value?projectDate.format(new Date(value)):"Unavailable";
const recordSeries:Record<string,string>={DS01004:"Legacy prior-reviewed",DS04691:"Historical STEP",DS00005:"Current STEP"};
const investigationGaps=[
  ["Contract completion",["contract_actual_completion","contract_planned_completion"]],
  ["Contract amendments",["contract_amendment_history"]],
  ["Procurement dependencies",["contract_dependency_graph"]],
  ["Intervention actions and outcomes",["contract_interventions"]],
  ["Changes to records over time",["historical_attribute_availability"]],
  ["Package cancellation and re-tendering",["package_cancellation_and_retender"]],
] as const;

// Use only cited narrative sentences. A topic tag by itself is not evidence of a problem.
const sentences=new Intl.Segmenter("en",{granularity:"sentence"});
function procurementSentence(passage:string) {
  const text=passage.replace(/\s+/g," ").trim();
  if(text.includes("|")||/activity reference no|bank’s approval date of the original procurement plan/i.test(text))return;
  // Long runs of merged PDF columns and fragments stay available in the source.
  return Array.from(sentences.segment(text),part=>part.segment.trim()).find(sentence=>
    sentence.length>=40&&sentence.length<=450&&/[.!?]$/.test(sentence)&&
    /\b(procurement|tender\w*|bids?|bidding|contract\w*|suppliers?|contractors?)\b/i.test(sentence)&&
    /\b(delay\w*|bottleneck\w*|approv\w*|evaluat\w*|sign\w*|award\w*|prepar\w*|train\w*|competition|capacity|performance|supervision|published|completed|cancel\w*|shortage\w*|disput\w*|rejected|agreed|mitigat\w*)\b/i.test(sentence)
  );
}

function findingTitle(sentence:string,expectation:boolean) {
  const problem=/\b(delay\w*|bottleneck\w*|shortage\w*|disput\w*|failure\w*|challenge\w*)\b/i.test(sentence);
  if(expectation||/\b(potential|may|might|could|expected|anticipated|will|risk of)\b/i.test(sentence))
    return problem?"Anticipated risk":"Planning statement";
  if(/\b(encountered|suffered|experienced|was delayed|were delayed|lagging|resulted in)\b/i.test(sentence)&&problem)
    return "Reported problem";
  return "Documented procurement activity";
}

function ProjectReport({result,project,contract,onOpenEvidence,onFeedback}:{
  result:Bundle;project:string;contract:string;onOpenEvidence:(f:Finding)=>void;onFeedback:(f:Finding)=>void;
}) {
  const {answer}=result;
  const inScope=(item:Finding)=>item.evidence.project_id===project&&(!contract||item.evidence.contract_id===contract);
  const documents=new Map<string,{sentence:string;expectation:boolean;sources:Finding[]}>();
  const events=new Map<string,{date:string;title:string;url?:string;finding?:string}>();
  for(const item of [...answer.documented_risks,...answer.supporting_evidence,...answer.relevant_historical_precedents]){
    if(!inScope(item))continue;
    const e=item.evidence;
    const {kind,event_date,id}=item.values;
    if(e.evidence_type==="structured"&&(kind==="signature"||kind==="notice")&&typeof event_date==="string"){
      const reference=String(id??e.contract_id??e.record_reference);
      const title=kind==="signature"?"Contract signed":"Procurement notice published";
      events.set(kind+reference,{date:event_date,title:title+" · "+reference.replace(/^DS[0-9]+:/,""),url:e.source_url??undefined});
    }
    if(!item.values.category&&!answer.documented_risks.includes(item))continue;
    if(e.evidence_type!=="document"||!e.original_passage||!e.source_url||!e.page)continue;
    const sentence=procurementSentence(e.original_passage);
    if(!sentence)continue;
    const key=sentence.toLowerCase();
    const group=documents.get(key)??{sentence,expectation:false,sources:[] as Finding[]};
    group.expectation ||= item.values.claim_class==="reported_expectation"||item.text.includes("reported_expectation");
    if(!group.sources.some(source=>source.evidence.source_url===e.source_url&&source.evidence.page===e.page))
      group.sources.push(item);
    documents.set(key,group);
  }
  for(const {sentence,expectation,sources} of documents.values()){
    const anchor="finding-"+sources[0].claim_id;
    for(const {evidence} of sources){
      if(!evidence.publication_date)continue;
      const date=evidence.publication_date.slice(0,10);
      events.set(anchor+date,{date,title:"Published · "+findingTitle(sentence,expectation)+" · "+
        (sentence.length>115?sentence.slice(0,112)+"…":sentence),finding:anchor});
    }
  }
  const timeline=[...events].sort(([,a],[,b])=>a.date.localeCompare(b.date));
  // Keep timeline anchors and exports tied to the original investigation.
  // ProjectReport is keyed by project and contract, so a switch aborts this read.
  const enhanced=useData<{sentence:string;title:string;source:Finding}[]>(
    !contract&&answer.execution_status==="answered" ? `projects/${project}/findings` : null);
  const findings=[...documents.values()].map(({sentence,expectation,sources})=>({
    sentence,sources,title:findingTitle(sentence,expectation),anchor:"finding-"+sources[0].claim_id,
  }));
  for(const {sentence,title,source} of enhanced.data??[]){
    if(!inScope(source)||contract||!source.evidence.original_passage?.replace(/\s+/g," ").includes(sentence))continue;
    const existing=findings.find(row=>row.sentence.toLowerCase()===sentence.toLowerCase());
    if(existing){
      if(!existing.sources.some(item=>item.evidence.record_reference===source.evidence.record_reference))
        existing.sources.push(source);
    }else{
      findings.push({sentence,title,sources:[source],anchor:"retrieved-"+findings.length});
    }
  }
  const actions=contract?answer.proposed_actions.filter(item=>inScope(item)&&typeof item.values.follow_up==="string"):[];
  return <>
    <details className="panel technical-details"><summary>Project Timeline</summary>
      <p className="meta">Selected records in date order. Publication dates show when a document was published, not when the events it describes occurred.</p>
      {timeline.length?<ol>{timeline.map(([key,event])=><li key={key}>
        <strong>{displayDate(event.date)}</strong> · {event.finding?<a href={"#"+event.finding}>{event.title}</a>:event.title}
        {event.url&&<> · <a href={event.url} target="_blank" rel="noreferrer">Publisher source</a></>}
      </li>)}</ol>:<p>No dated procurement records were returned for this selection.</p>}
    </details>
    <Panel title="Key Documented Findings">
      <div className="findings">
        {answer.execution_status!=="answered"?<p>{answer.executive_summary}</p>:
          !findings.length&&!actions.length&&<p>No relevant cited findings were returned for this {contract?"contract":"project"}.</p>}
        {findings.map(({sentence,title,sources,anchor})=><article key={anchor} id={anchor}>
          <h3>{title}</h3>
          <p>{sentence}</p>
          {sources.map(item=><div key={item.claim_id}>
            <p className="meta"><a href={item.evidence.source_url!} target="_blank" rel="noreferrer">Original source</a>
              {" · Page "}{item.evidence.page} · {item.evidence.publication_date?"Published "+displayDate(item.evidence.publication_date):"Publication date unavailable"}</p>
            <Evidence item={item} compact hideRecordDetails heading="View original passage" statusNote={null}
              onOpenEvidence={onOpenEvidence} onFeedback={onFeedback}/>
          </div>)}
        </article>)}
        {actions.map(item=><p key={item.claim_id}><strong>Contract record check</strong> · {String(item.values.follow_up)}
          {item.evidence.source_url&&<> · <a href={item.evidence.source_url} target="_blank" rel="noreferrer">Publisher source</a></>}</p>)}
      </div>
      <InvestigationNotes result={result} inScope={inScope}/>
    </Panel>
  </>;
}

function InvestigationNotes({result,inScope}:{result:Bundle;inScope:(item:Finding)=>boolean}) {
  const {answer}=result;
  const gaps=investigationGaps.filter(([,fields])=>fields.some(field=>
    answer.information_gaps.some(gap=>gap.startsWith(field+":")),
  ));
  const sources=new Map<string,string>();
  for(const findings of [answer.verified_numerical_findings,answer.documented_risks,answer.relevant_historical_precedents,
                          answer.conflicting_evidence,answer.supporting_evidence,answer.proposed_actions]){
    for(const item of findings){
      if(!inScope(item)||item.evidence.evidence_type==="graph")continue;
      const {source_url,evidence_type,page}=item.evidence;
      if(source_url&&!sources.has(source_url))sources.set(source_url,evidence_type==="document"?
        `Project document${page?` · page ${page}`:""}`:"Publisher record");
    }
  }
  const detailedNotes=[...new Set([...answer.information_gaps,...answer.confidence_limitations,...answer.human_review_requirements])];
  return <>
    <details className="score-details print-hide">
      <summary>Sources and limitations</summary>
      <p>Public records are incomplete. An information gap alone cannot tell you whether a procurement issue occurred.</p>
      {gaps.length>0?<><p>Public records do not establish the following for this contract.</p>
        <ul>{gaps.map(([title])=><li key={title}>{title}</li>)}</ul></>:
        <p>Public awards, notices and project documents provide partial coverage. Check the original sources before drawing conclusions about individual contracts.</p>}
      {sources.size>0&&<ul>{[...sources].map(([url,text])=><li key={url}><a href={url} target="_blank" rel="noreferrer">{text}</a></li>)}</ul>}
    </details>
    {detailedNotes.length>0&&<section className="investigation-print-notes">
      <h3>Detailed limitations</h3><ul>{detailedNotes.map(note=><li key={note}>{note}</li>)}</ul>
    </section>}
  </>;
}

export function Detective({initial,initialContract,onFeedback,navigate,onOpenEvidence,onAsk}:{
  initial:string;initialContract:string;onAsk:(context:CopilotHandoff)=>void;onFeedback:(f:Finding)=>void;navigate:OpenRecord;onOpenEvidence:(f:Finding)=>void;
}) {
  const [q,setQ]=useState(initialContract||initial),[search,setSearch]=useState(initialContract||initial),[offset,setOffset]=useState(0);
  const [contractMode,setContractMode]=useState(Boolean(initialContract));
  const project=initial;
  const [awardOffset,setAwardOffset]=useState(0);
  useEffect(()=>{
    setQ(initialContract||initial);setSearch(initialContract||initial);
    setContractMode(Boolean(initialContract));setOffset(0);setAwardOffset(0);
  },[initial,initialContract]);
  const found=useData<{items:SearchRow[];next_offset:number|null}>(project?null:`search/${contractMode?"contracts":"projects"}?`+query({q:search,limit:8,offset}));
  const profile=useData<{items:SearchRow[]}>(project?`search/projects?q=${project}&limit=1`:null);
  const counts=useData<{project_id:string;awards:Record<string,number>;notices:number}>(project?`projects/${project}/record-counts`:null);
  const contracts=useData<{items:SearchRow[];next_offset:number|null}>(project?`search/contracts?project=${project}&limit=8&offset=${awardOffset}`:null);
  const notices=useData<{items:SearchRow[]}>(project?`search/notices?project=${project}&limit=8`:null);
  const work=useWorkflow("investigations");
  const matching=(work.request?.project_id??"")===project&&(work.request?.contract_id??"")===initialContract;
  const result=matching?work.result:null;
  function investigate(projectId:string,contractId?:string,limit?:number){
    navigate("detective",projectId,contractId);
    work.run({question:contractId?"Investigate this contract":"Investigate public procurement history",project_id:projectId,
      contract_id:contractId,limit});
  }
  const record=profile.data?.items.find(row=>row.project_id===project);
  const totals=counts.data?.project_id===project?counts.data:undefined;
  const totalAwards=totals?Object.values(totals.awards).reduce((sum,count)=>sum+count,0):undefined;
  const awardRows=contracts.data?.items.filter(row=>row.project_id===project)??[];
  const noticeRows=notices.data?.items.filter(row=>row.project_id===project)??[];
  const awardGroups=Object.entries(recordSeries).map(([series,title])=>({
    series,title,rows:awardRows.filter(row=>(row.award_series??"DS00005")===series),
  }));
  return <div className="project-investigation"><Head title="Project Investigation" description="Reconstruct public project timelines and review supporting evidence."/>
  <Status loading={work.loading} error={work.error}/>
  {project&&<Panel title="Project Summary">
    <h3>{record?.project_name??project}</h3>
    {record?.project_name&&<p className="meta">{project}</p>}
    <div className="actions">
      <span><strong>Reported status:</strong> {record?.status?label(record.status):"Unavailable"}</span>
      <span><strong>Geography:</strong> {[record?.country_name,record?.region_name].filter(Boolean).join(" · ")||"Unavailable"}</span>
      <span><strong>Reported closing date:</strong> {displayDate(record?.reported_closing_date)}</span>
    </div>
    {initialContract&&<p className="meta">Selected contract · {awardRows.find(row=>row.contract_id===initialContract)?.description_raw??"Contract investigation"}</p>}
    <Status {...counts}/>
    {totals&&<p className="meta"><strong>{number(totalAwards)} public award records</strong>
      {` (${Object.entries(totals.awards).map(([series,count])=>`${recordSeries[series]}: ${number(count)}`).join(" · ")})`}
      {" · "}<strong>{number(totals.notices)} public notices</strong>
    </p>}
    <div className="actions">
      {!initialContract&&<button className="secondary" disabled={work.loading} onClick={()=>investigate(project,undefined,9)}>{result&&Number(work.request?.limit??0)<9?"Show more findings":"Run project investigation"}</button>}
      {initialContract&&<button className="secondary" disabled={work.loading} onClick={()=>investigate(project,undefined,9)}>Open project investigation</button>}
      {initialContract&&!result&&<button className="secondary" disabled={work.loading} onClick={()=>investigate(project,initialContract)}>Investigate this contract</button>}
      <button className="secondary" disabled={profile.loading||counts.loading} onClick={()=>onAsk({label:project,project,contract:initialContract,
        question:initialContract?"Investigate this contract":"Explain this project’s timeline and findings.",
        workspace:{kind:"project"}})}>Ask about this project</button>
      <button className="secondary" onClick={()=>navigate("documents",project,initialContract)}>Open project documents</button>
      <button className="secondary" onClick={()=>navigate("detective","")}>Change Project</button>
    </div>
    <details className="score-details print-hide"><summary>Export Report</summary>
      {work.request&&result&&<Exports kind="investigations" request={work.request}/>}
      {!result&&<p className="meta">Run the investigation to export its findings.</p>}
    </details>
  </Panel>}
  {result&&<ProjectReport key={project+initialContract} result={result} project={project} contract={initialContract}
    onOpenEvidence={onOpenEvidence} onFeedback={onFeedback}/>}
  {project&&<details className="panel technical-details"><summary>Public Awards and Notices</summary>
    <h3>Public award records</h3>
    <Status {...contracts}/>
    {contracts.data&&<p className="meta">{awardRows.length?`Showing ${awardOffset+1}–${awardOffset+awardRows.length}`:"Showing 0"} of {totalAwards==null?"an unavailable total":number(totalAwards)} public award records. Legacy entries are publisher rows from the prior-reviewed series. Award amounts are reported values.</p>}
    {contracts.data&&!awardRows.length&&<p className="empty">No award records are available in the public sources for this project.</p>}
    {awardGroups.filter(group=>group.rows.length).map(group=><section key={group.series} aria-label={group.title}>
      <h4>{group.title}</h4>
      <div className="table-scroll"><table><thead><tr>{["Signing date","Description","Supplier","Reported amount","Source","Action"].map(column=><th key={column} scope="col">{column}</th>)}</tr></thead>
        <tbody>{group.rows.map(row=><tr key={`${row.contract_id}:${row.source_row}`}>
          <td>{displayDate(row.signing_date)}</td><td>{row.description_raw||"Unavailable"}</td>
          <td>{[...new Set((row.suppliers??[]).map(item=>item.supplier).filter(Boolean))].join("; ")||row.legacy_supplier||"Unavailable"}</td>
          <td>{row.reported_usd==null?"Unavailable":reportedMoney.format(Number(row.reported_usd))}</td>
          <td>{row.source_url?<a href={row.source_url} target="_blank" rel="noreferrer">Publisher source</a>:"Unavailable"}</td>
          <td><button className="text-button" aria-label={`Investigate this contract ${row.contract_id}`} onClick={()=>investigate(project,row.contract_id)}>Investigate contract</button></td>
        </tr>)}</tbody></table></div>
    </section>)}
    <div className="actions">{awardOffset>0&&<button className="secondary" onClick={()=>setAwardOffset(x=>Math.max(x-8,0))}>Previous awards</button>}
      {contracts.data?.next_offset!=null&&<button className="secondary" onClick={()=>setAwardOffset(contracts.data!.next_offset!)}>Next awards</button>}</div>
    <h3>Public notices</h3>
    <Status {...notices}/>
    {notices.data&&<p className="meta">Showing {noticeRows.length} of {totals?number(totals.notices):"an unavailable total"} public notices.</p>}
    {noticeRows.length>0&&<div className="table-scroll"><table><thead><tr>
      <th scope="col">Publication date</th><th scope="col">Notice description</th><th scope="col">Source</th>
    </tr></thead><tbody>{noticeRows.map(row=><tr key={row.notice_id}><td>{displayDate(row.source_publication_date)}</td>
      <td>{row.description_raw||row.notice_type||"Unavailable"}</td>
      <td>{row.notice_url?<a href={row.notice_url} target="_blank" rel="noreferrer">Publisher notice</a>:"Unavailable"}</td></tr>)}</tbody></table></div>}
    {notices.data&&!noticeRows.length&&<p className="empty">No notice records are available in the public sources for this project.</p>}
    <p className="meta">Public coverage is incomplete. Missing records do not establish that procurement did not occur.</p>
  </details>}
  {!project&&<Panel title="Find a project or contract"><form className="actions" onSubmit={e=>{e.preventDefault();setOffset(0);setSearch(q)}}>
    <Field label="Record type"><select value={contractMode?"contracts":"projects"} onChange={e=>{setContractMode(e.target.value==="contracts");setOffset(0)}}><option value="projects">Projects</option><option value="contracts">Contracts</option></select></Field>
    <Field label="Identifier or description"><input value={q} onChange={e=>setQ(e.target.value)} placeholder={contractMode?"Contract number or description":"Project name or ID"}/></Field><button className="primary"><Search size={15}/>Search</button></form>
    <Status {...found}/>
    <div className="table-scroll"><table><thead><tr><th>Identifier</th><th>Public record</th><th>Context</th><th>Action</th></tr></thead><tbody>
      {found.data?.items.map(r=><tr key={`${r.contract_id??r.project_id}:${r.source_row??""}`}><td className="mono">{r.contract_id??r.project_id}</td><td>{r.project_name??r.description_raw}</td><td>{r.country_name??r.project_id}{r.award_series&&<small> · {recordSeries[r.award_series]}</small>}</td><td><button className="text-button" onClick={()=>investigate(r.project_id,r.contract_id)}>{r.contract_id?"Investigate this contract":"Open project"} <ArrowUpRight size={15}/></button></td></tr>)}
    </tbody></table></div>{found.data?.items.length===0&&<p className="empty">No matching public records.</p>}
    <div className="actions">{offset>0&&<button className="secondary" onClick={()=>setOffset(Math.max(offset-8,0))}>Previous</button>}{found.data?.next_offset!=null&&<button className="secondary" onClick={()=>setOffset(found.data!.next_offset!)}>Next</button>}</div>
  </Panel>}
  </div>;
}

const worksExample={
  country:"Romania",sector:"Water, Sanitation and Waste Management",category:"works",method:"request for bids",
  estimated_value:1000000,planned_duration_days:150,
  context:"Municipal wastewater specifications and works supervision\nMunicipal treatment infrastructure and permits",
  risk:"Permit and internal approval lead times",
};
export function Planning({onFeedback,onAsk,onPackage}:{onPackage:(pack:Record<string,unknown>)=>void;onFeedback:(f:Finding,packageContext?:Record<string,unknown>)=>void;onAsk:(context:CopilotHandoff)=>void}) {
  const work=useWorkflow("prevention");
  const catalog=useData<Portfolio>("portfolio");
  const classifications=useData<{classifications:{sector:string;sector_name:string}[]}>("sectors");
  const [demo,setDemo]=useState(false);
  const [country,setCountry]=useState("");
  const synthetic=catalog.data?.synthetic;
  const demoPackage=synthetic?{...worksExample,country:"Fictional coast",sector:"watershed",
    context:"Harborview water renewal works\nField survey and site readiness",
    risk:"Utility locations and tender delay"}:worksExample;
  const countries=(catalog.data?.geography_options??[]).filter(item=>synthetic||item.kind==="country")
    .map(item=>({key:item.label,name:item.label,group:"Countries and economies"})).sort((a,b)=>a.name.localeCompare(b.name));
  const sectors=catalog.data?.synthetic?catalog.data.filter_options.sector:[...new Set(classifications.data?.classifications.filter(row=>!row.sector.startsWith("source:"))
    .map(row=>row.sector_name))].sort();
  const choices={sector:sectors,category:catalog.data?.filter_options.category??[],method:catalog.data?.filter_options.method??[]};
  function run(e:FormEvent<HTMLFormElement>) {
    e.preventDefault();const form=new FormData(e.currentTarget);
    const pack:Record<string,unknown>=Object.fromEntries(form);
    const details=e.currentTarget.elements.namedItem("package_context") as HTMLTextAreaElement;
    const [description,...context]=details.value.trim().split(/\r?\n/);
    const implementation=context.join("\n").trim()||description.trim();
    if(!description.trim()||description.trim().length>240||implementation.length>240){
      details.setCustomValidity("Use up to 240 characters for the package description and up to 240 for the implementation context on a new line.");
      details.reportValidity();
      return;
    }
    delete pack.package_context;
    pack.currency="USD";
    pack.description=description.trim();
    pack.project_characteristics=implementation;
    pack.estimated_value=Number(pack.estimated_value);pack.planned_duration_days=Number(pack.planned_duration_days);
    onPackage(pack);
    work.run({question:"Prepare a preventive procurement checklist",package:pack},true);
  }
  return <><Head title="Planning & prevention" description="Review a proposed package against attributed institutional experience."/>
    <Panel title="Proposed procurement package" subtitle="Historical recommendations are advisory and require specialist review.">
      <button className="secondary" disabled={!catalog.data||!classifications.data} onClick={()=>{setCountry(demo?"":demoPackage.country);setDemo(!demo);}}>{demo?"Clear form":"Load hypothetical works package"}</button>
      <form key={String(demo)} onSubmit={run}>
        <fieldset className="workflow-fieldset"><legend>Package Basics</legend><div className="form-grid">
          <FilterPicker name="country" label="Country" searchName="countries" allLabel="Select country"
            options={countries} value={country} onChange={setCountry} allowClear={false}/>
          {([["sector","Sector"],["category","Procurement category"],["method","Procurement method"]] as const)
            .map(([key,title])=><Field key={key} label={title}>
              <select key={choices[key].length} name={key} required defaultValue={demo?demoPackage[key]:""}>
                <option value="">Select {title.toLowerCase()}</option>
                {choices[key].map(value=><option key={value} value={value}>{label(value)}</option>)}
              </select>
            </Field>)}
          <Field label="Estimated value (USD)"><input name="estimated_value" type="number" min={0} step="0.01"
            required defaultValue={demo?demoPackage.estimated_value:""}/></Field>
          <Field label="Planned duration (days)"><input name="planned_duration_days" type="number" min={1} max={10000}
            required defaultValue={demo?demoPackage.planned_duration_days:""}/></Field>
          <Field label="Procurement stage"><select name="stage" defaultValue="planning">
            <option value="planning">Planning</option><option value="implementation">Implementation</option>
            <option value="competition_evaluation">Competition and evaluation</option></select></Field>
        </div></fieldset>
        <Field label="Package and implementation context"><textarea name="package_context" rows={3} required maxLength={481}
          defaultValue={demo?demoPackage.context:""} aria-describedby="package-context-hint"
          onChange={event=>event.target.setCustomValidity("")}/></Field>
        <p className="meta" id="package-context-hint">Describe the work. Add implementation details on a new line if you have them.</p>
        <Field label="Known risks and constraints"><textarea name="risk_information" rows={2} defaultValue={demo?demoPackage.risk:""} required maxLength={240}/></Field>
        <button className="primary" disabled={work.loading||!countries.some(item=>item.key===country)}>Generate checklist</button></form>
    </Panel><Status {...work}/>
    {work.result&&<Panel title="Preventive checklist">{work.request&&<>
      <button className="secondary" type="button" onClick={()=>onAsk({label:"Selected procurement package",
        question:"What historical evidence supports this preventive checklist?",workspace:{kind:"package"},package:work.request?.package})}>Ask Copilot about this checklist</button>
      <Exports kind="prevention" request={work.request}/></>}<PreventiveChecklist answer={work.result.answer}
        country={String((work.request?.package as {country?:string}|undefined)?.country??"the package country")} onFeedback={finding=>onFeedback(finding,work.request?.package as Record<string,unknown>|undefined)}/></Panel>}
  </>;
}

export function BriefingExport({scope,project}:{scope:PortfolioScope;project?:string}) {
  const work=useWorkflow("management");
  const effectiveScope=project?{...scope,project_id:project}:scope;
  return <div className="portfolio-briefing">
    <div className="print-hide">
      <button className="secondary" disabled={work.loading} onClick={()=>work.run({
        ...briefingScope(effectiveScope),question:"Prepare a management briefing",group_by:"total",as_of:new Date().toISOString(),
      })}>Export briefing</button>
      {project&&<p className="meta">Project briefing: {project}. Other applied portfolio filters still apply.</p>}
    </div>
    <Status {...work}/>
    {work.result&&work.request&&<Panel title="Management briefing" className="portfolio-briefing-report">
      <ScopeSummary scope={work.request} title="Award figures scope"/>
      <ScopeSummary scope={rankingScope(effectiveScope)} title="Review priorities scope" empty="Active projects in all reporting regions"/>
      <p className="meta">Review priorities use certified FY2020-onward financial exposure. Fiscal year, signing dates, category, method and review type scope award figures only.</p>
      <Exports kind="management" request={work.request}/>
      <Findings bundle={work.result}/>
    </Panel>}
  </div>;
}
