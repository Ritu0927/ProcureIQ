"use client";

import {FormEvent,useEffect,useRef,useState} from "react";
import {api,Finding,label,Passport,post,query} from "./data";
import {ComparisonReviewEntries,ComparisonReviewPage,Passage,tableLike,typeName} from "./document-library";
import {CopilotHandoff} from "./context";
import {Field,Head,Panel,Status} from "./shared";

const assessments=[
  "recommendation useful","recommendation partially useful","recommendation not applicable","evidence insufficient","evidence incorrect",
] as const;
const passageLabels:Record<string,string>={
  "recommendation useful":"Correct and relevant",
  "evidence incorrect":"Incorrect information",
  "recommendation not applicable":"Not relevant",
  "evidence insufficient":"Needs further review",
};
const recommendationLabels:Record<string,string>={
  "recommendation useful":"Useful","recommendation partially useful":"Partially useful",
  "recommendation not applicable":"Not relevant","evidence incorrect":"Incorrect",
};
const passageIssue="Feedback on the cited document passage";
const feedbackTypes=[...assessments,"intervention adopted","intervention declined","outcome pending","outcome observed"] as const;
const assessmentActions:Record<string,string>={
  "recommendation partially useful":"Review the useful parts and check remaining assumptions.",
  "recommendation useful":"Consider the recommendation in specialist review.",
  "recommendation not applicable":"Review why the recommendation does not apply.",
  "evidence insufficient":"Request more evidence before relying on the finding.",
  "evidence incorrect":"Recheck the cited passage and the finding before relying on it.",
};
type FeedbackType=typeof feedbackTypes[number];
type RegistryEvent={
  project_id:string;issue:string;proposed_action:string;responsible_role:string;reviewer_role:string;event_date:string;
  feedback:FeedbackType;review_status:string;action_taken?:string;observed_outcome?:string;specialist_feedback?:string;
  subject_reference?:string;package_context?:Record<string,unknown>;package_reference?:string;lesson?:string;evidence:Passport[];
};
type RegistryEntry={project_name?:string;id:string;version:number;recorded_at:string;event:RegistryEvent};
type HistoryPage={items:RegistryEntry[];next_offset:number|null};

function Sources({evidence}:{evidence:Passport[]}) {
  return <>{evidence.map((source,i)=><details className="evidence" key={source.record_reference+i}>
    <summary><span>{["Supporting source",source.page&&`Page ${source.page}`].filter(Boolean).join(" · ")}</span>
      <span className="tag">{source.verification_status==="unreviewed_candidate"?"Not reviewed":label(source.verification_status)}</span></summary>
    <div className="evidence-body">
      <p className="meta">{label(source.attribution_scope)} scope · {source.project_id}</p>
      {source.original_passage&&<blockquote>{source.original_passage}</blockquote>}
      {source.source_url&&<a href={source.source_url} target="_blank" rel="noreferrer">Original source</a>}
    </div>
  </details>)}</>;
}

function PassageSource({source}:{source:Passport}) {
  const [context,setContext]=useState<{project_name:string|null;kind:string|null}|null>(null);
  useEffect(()=>{
    const controller=new AbortController();
    if(source.project_id&&source.document_version)
      api<typeof context>("documents/feedback-context?"+query({project:source.project_id,version:source.document_version}),
        {signal:controller.signal}).then(setContext).catch(()=>{});
    return ()=>controller.abort();
  },[source.project_id,source.document_version]);
  return <>
    <p><strong>{context?.project_name??"Project"}</strong> {source.project_id}</p>
    <p className="meta">{[context?.kind&&typeName(context.kind),source.page&&`Page ${source.page}`].filter(Boolean).join(" · ")}</p>
    {source.source_url&&<a href={source.source_url} target="_blank" rel="noreferrer">Open original document</a>}
    {source.original_passage&&<details className="evidence"><summary>View supporting passage</summary>
      {tableLike(source.original_passage)?<p>Table-based evidence. See the original document{source.page?`, page ${source.page}`:""}.</p>:
        <Passage text={source.original_passage}/>}
    </details>}
    <p className="meta">Feedback records your assessment of this passage. Its source verification status stays the same.</p>
  </>;
}

function FeedbackForm({finding,revision,advisory=false,documentFeedback=false,enabled,localReview,packageContext,authorizedToken,onSaved}:{
  finding?:Finding;revision?:RegistryEntry;advisory?:boolean;documentFeedback?:boolean;enabled:boolean;localReview:boolean;packageContext?:Record<string,unknown>;authorizedToken?:string;
  onSaved?:(version:number,token:string)=>void;
}) {
  const previous=revision?.event;
  const evidence=previous?.evidence??(finding?[finding.evidence]:[]);
  const project=previous?.project_id??finding?.evidence.project_id;
  const [feedback,setFeedback]=useState<FeedbackType>(previous?.feedback??"recommendation useful");
  const [token,setToken]=useState("");
  const [packageKey,setPackageKey]=useState<string>();
  const inFlight=useRef(false);
  useEffect(()=>{
    if(!packageContext)return;
    const serialized=JSON.stringify(Object.fromEntries(Object.entries(packageContext).sort(([a],[b])=>a.localeCompare(b))));
    let active=true;
    crypto.subtle.digest("SHA-256",new TextEncoder().encode(serialized)).then(digest=>{
      if(active)setPackageKey(Array.from(new Uint8Array(digest),byte=>byte.toString(16).padStart(2,"0")).join(""));
    }).catch(()=>{if(active)setError("The package reference could not be prepared.");});
    return ()=>{active=false;};
  },[packageContext]);
  const [status,setStatus]=useState(""),[error,setError]=useState(""),[pending,setPending]=useState(false);
  const reviewToken=authorizedToken??token;
  const [history,setHistory]=useState<HistoryPage|null>(null);
  const [historyError,setHistoryError]=useState("");
  const [historyRequest,setHistoryRequest]=useState<{token:string;offset:number}|null>(null);
  const passage=documentFeedback||!advisory;
  const source=!revision?evidence[0]:undefined;
  const subject=advisory?finding?.claim_id:undefined;
  const anchor=source?.project_id&&source.document_id&&source.document_version&&source.record_reference;
  const ready=enabled&&(localReview||Boolean(reviewToken))&&(!packageContext||Boolean(packageKey));
  const historyPath=source&&anchor&&(!packageContext||packageKey)?
    "registry/history?"+query({project:source.project_id??undefined,document:source.document_id??undefined,version:source.document_version??undefined,
      passage:source.record_reference,page:source.page??undefined,subject,package_reference:packageKey,passage_only:passage?"true":undefined}):"";
  useEffect(()=>{
    if(localReview&&ready&&historyPath)setHistoryRequest({token:"",offset:0});
  },[localReview,ready,historyPath]);
  useEffect(()=>{
    if(!historyPath||!historyRequest)return;
    const controller=new AbortController();
    setHistoryError("");
    api<HistoryPage>(historyPath+"&offset="+historyRequest.offset,{
      headers:historyRequest.token?{"X-Review-Token":historyRequest.token}:undefined,signal:controller.signal,
    }).then(result=>{
      if(!controller.signal.aborted)setHistory(previous=>historyRequest.offset&&previous?
        {...result,items:[...previous.items,...result.items]}:result);
    }).catch(error=>{if(!controller.signal.aborted)setHistoryError(error.message);});
    return ()=>controller.abort();
  },[historyPath,historyRequest]);
  const assessment=feedback in assessmentActions;
  const actionRequired=feedback==="intervention adopted"||feedback==="outcome observed";
  const actionVisible=actionRequired||feedback==="outcome pending";
  const outcomeVisible=feedback==="outcome observed";
  const commentVisible=assessment||feedback==="intervention declined";
  const feedbackChoices=revision?feedbackTypes:assessments.filter(value=>
    value!==(passage?"recommendation partially useful":"evidence insufficient"));
  async function saveFeedback(e:FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if(!ready||!project||!evidence.length||inFlight.current||status) return;
    inFlight.current=true;
    setPending(true);setError("");
    const fields=Object.fromEntries(Array.from(new FormData(e.currentTarget)).filter(([,value])=>String(value).trim()!==""));
    const event={
      project_id:project,evidence,feedback,
      package_reference:previous?.package_reference??packageKey,lesson:previous?.lesson,
      package_context:previous?.package_context??packageContext,subject_reference:previous?.subject_reference??subject,
      proposed_action:assessmentActions[feedback],
      ...(!revision?{
        issue:passage?passageIssue:String(finding?.values.check??finding?.text??"Recommendation feedback").slice(0,240),
        event_date:new Date().toISOString().slice(0,10),
      }:{}),
      ...fields,
    };
    const path=revision?"registry?"+query({registry_id:revision.id,expected_version:revision.version}):"registry";
    try {
      const result=await api<{version:number}>(path,post({event},reviewToken));
      setStatus(revision?`Version ${result.version} recorded.`:"Feedback saved.");
      if(historyPath)setHistoryRequest({token:reviewToken,offset:0});
      onSaved?.(result.version,reviewToken);
    } catch(error) {setError((error as Error).message);}
    finally {inFlight.current=false;setPending(false);}
  }
  return <>
    {source?<PassageSource source={source}/>:<p className="meta">Project {project} · This records specialist feedback. The source’s evidence status remains unchanged.</p>}
    {advisory&&<p className="meta">Feedback applies to the cited historical evidence. This package review does not record an intervention or outcome.</p>}
    {!source&&<Sources evidence={evidence}/>}
    {!enabled?<p role="status">Feedback recording is unavailable in this session.</p>:
    <form onSubmit={saveFeedback}>
      <div className="form-grid">
        <Field label="Feedback classification"><select value={feedback} onChange={e=>setFeedback(e.target.value as FeedbackType)}>
          {feedbackChoices.map(value=><option key={value} value={value}>{revision?label(value):(passage?passageLabels[value]:recommendationLabels[value])}</option>)}
        </select></Field>
        {revision&&<>
        <Field label="Procurement issue"><input name="issue" defaultValue={previous?.issue??finding?.text.slice(0,240)} required maxLength={240}/></Field>
        <Field label="Event date"><input name="event_date" type="date" min={previous?.event_date}
          defaultValue={new Date().toISOString().slice(0,10)} required/></Field>
        <Field label="Responsible role"><input name="responsible_role" defaultValue={previous?.responsible_role} required maxLength={240}/></Field>
        <Field label="Reviewer role"><input name="reviewer_role" defaultValue={previous?.reviewer_role} required maxLength={240}/></Field>
        {!assessment&&<Field label="Proposed action"><input name="proposed_action" defaultValue={previous?.proposed_action} required maxLength={240}/></Field>}
        {actionVisible&&<Field label="Action taken"><input name="action_taken" defaultValue={previous?.action_taken} required={actionRequired} maxLength={240}/></Field>}
        {outcomeVisible&&<Field label="Observed outcome"><textarea name="observed_outcome" defaultValue={previous?.observed_outcome} required maxLength={240}/></Field>}
        </>}
        {(!revision||commentVisible)&&<Field label="Additional comments"><textarea name="specialist_feedback"
          defaultValue={previous?.specialist_feedback} maxLength={240}/></Field>}
        {!localReview&&authorizedToken===undefined&&<details><summary>Authorize review access</summary><Field label="Local review token"><input type="password" autoComplete="off"
          value={token} onChange={e=>{
            setToken(e.target.value);setHistoryRequest(null);setHistory(null);setHistoryError("");
          }} required/></Field></details>}
      </div>
      {revision&&<details className="technical-details"><summary>Review status</summary>
        <Field label="Review status"><select name="review_status" defaultValue={previous?.review_status??"submitted"}>
          {["submitted","specialist reviewed","returned for clarification"].map(value=><option key={value} value={value}>{label(value)}</option>)}
        </select></Field>
      </details>}
      <div className="actions"><button className="primary" disabled={!ready||pending||Boolean(status)}>
        {revision?"Append version":"Save feedback"}</button>
        {!localReview&&historyPath&&<button type="button" className="secondary" disabled={!reviewToken||pending}
          onClick={()=>setHistoryRequest({token:reviewToken,offset:0})}>View saved feedback</button>}
      </div>
    </form>}
    {status&&<p role="status">{status}</p>}<Status error={error||historyError}/>
    {history&&<section aria-label="Saved feedback">
      <h3>Saved feedback</h3>
      {history.items.length===0&&<p>No feedback has been recorded for this item.</p>}
      {history.items.map(entry=><div className="evidence" key={`${entry.id}-${entry.version}`}>
        <strong>{feedbackLabel(entry.event)}</strong>
        <p className="meta">{new Date(entry.recorded_at).toLocaleString()}</p>
        {entry.event.specialist_feedback&&<p>{entry.event.specialist_feedback}</p>}
      </div>)}
      {history.next_offset!==null&&<button className="secondary" type="button"
        onClick={()=>setHistoryRequest({token:reviewToken,offset:history.next_offset!})}>Load earlier feedback</button>}
    </section>}
  </>;
}

export function FeedbackDialog({finding,advisory,documentFeedback,enabled,localReview,packageContext,onClose}:{
  finding:Finding;advisory:boolean;documentFeedback?:boolean;enabled:boolean;localReview:boolean;packageContext?:Record<string,unknown>;onClose:()=>void;
}) {
  const dialog=useRef<HTMLDialogElement>(null);
  useEffect(()=>{const element=dialog.current;element?.showModal();return ()=>element?.close();},[]);
  return <dialog className="feedback-dialog" ref={dialog} aria-labelledby="feedback-title" onCancel={event=>{event.preventDefault();onClose();}}>
    <div className="feedback-heading"><h2 id="feedback-title">Record Feedback</h2>
      <button className="secondary" type="button" onClick={onClose}>Close feedback</button></div>
    <FeedbackForm finding={finding} advisory={advisory} documentFeedback={documentFeedback} enabled={enabled} localReview={localReview} packageContext={packageContext}/>
  </dialog>;
}

function feedbackLabel(event:RegistryEvent) {
  const labels=event.issue===passageIssue?passageLabels:recommendationLabels;
  return labels[event.feedback]??label(event.feedback);
}

async function readReviewPages<T>(path:string, token:string) {
  const items:T[]=[];
  let offset:number|null=0;
  while(offset!==null&&offset<=10000){
    const {items:page,next_offset}: {items:T[];next_offset:number|null}=
      await api(path+"?"+query({offset}),{headers:token?{"X-Review-Token":token}:undefined,cache:"no-store"});
    items.push(...page);
    offset=next_offset;
  }
  return {items,truncated:offset!==null};
}

export function Registry({enabled,localReview,navigate,onAsk}:{enabled:boolean;localReview:boolean;navigate:(view:string)=>void;onAsk:(context:CopilotHandoff)=>void}) {
  const [comparisons,setComparisons]=useState<ComparisonReviewPage["items"]>([]);
  const [history,setHistory]=useState<RegistryEntry[]>([]),[revision,setRevision]=useState<RegistryEntry|null>(null);
  const [token,setToken]=useState(""),[authorizedToken,setAuthorizedToken]=useState("");
  const [status,setStatus]=useState(""),[error,setError]=useState(""),[loading,setLoading]=useState(false);
  const [projectSearch,setProjectSearch]=useState("");
  const [kind,setKind]=useState("");
  const [loaded,setLoaded]=useState(false);
  useEffect(()=>{if(localReview)void loadHistory();},[localReview]);
  async function loadHistory() {
    setError("");setStatus("");setLoading(true);
    try {
      const [result,comparisonPage]=await Promise.all([
        readReviewPages<RegistryEntry>("registry/history",token),
        readReviewPages<ComparisonReviewPage["items"][number]>("comparisons/reviews",token),
      ]);
      setComparisons(comparisonPage.items);
      setHistory(result.items);setAuthorizedToken(token);setLoaded(true);
      setStatus(result.truncated||comparisonPage.truncated?"Search covers the latest 10,020 entries of each record type.":
        !result.items.length&&!comparisonPage.items.length?"No saved feedback or comparison decisions.":"");
    } catch(error) {setError((error as Error).message);}
    finally {setLoading(false);}
  }
  const authorized=enabled&&loaded&&(localReview||Boolean(authorizedToken));
  const matches=(project?:string|null,name?:string|null)=>`${name??""} ${project??""}`.toLowerCase().includes(projectSearch.trim().toLowerCase());
  const comparisonMatches=kind&&kind!=="comparison"?[]:comparisons.filter(item=>matches(item.anchors?.project_id,item.project_name));
  const records=history.filter(({event,project_name})=>matches(event.project_id,project_name)&&(!kind||
    kind===(event.issue===passageIssue?"passage":event.feedback.startsWith("intervention")||event.feedback.startsWith("outcome")?"intervention":"recommendation")));
  return <><Head title="Review History" description="Inspect recorded feedback, actions and earlier versions."/>
    <Panel title="Recorded decisions">
      <button className="secondary" onClick={()=>navigate("documents")}>Find document evidence</button>
      {enabled&&!localReview?<form className="actions" onSubmit={event=>{event.preventDefault();loadHistory();}}>
        <Field label="Local review token"><input type="password" autoComplete="off" value={token} disabled={loading} onChange={e=>{
          setToken(e.target.value);setAuthorizedToken("");setHistory([]);setComparisons([]);setRevision(null);setLoaded(false);setStatus("");setError("");
        }}/></Field><button className="secondary" disabled={!token||loading}>Load audit history</button>
      </form>:!enabled&&<p>Review history is unavailable in this session.</p>}
      {status&&<p role="status">{status}</p>}<Status error={error}/>
      {authorized&&<button type="button" className="secondary" onClick={()=>onAsk({
        label:"Authorized Review History",question:"Show the latest recorded decisions.",workspace:{kind:"history"},
      })}>Ask Copilot about recorded decisions</button>}
      {authorized&&<div className="form-grid">
        <Field label="Search by project"><input value={projectSearch} onChange={event=>setProjectSearch(event.target.value)}/></Field>
        <Field label="Feedback type"><select value={kind} onChange={event=>setKind(event.target.value)}>
          <option value="">All types</option><option value="recommendation">Recommendation feedback</option>
          <option value="passage">Document feedback</option><option value="comparison">Comparison decisions</option>
          <option value="intervention">Intervention and outcome records</option>
        </select></Field>
      </div>}
      {authorized&&comparisonMatches.length>0&&<section aria-label="Document comparison decisions">
        <h3>Document comparison decisions</h3><ComparisonReviewEntries items={comparisonMatches}/>

      </section>}

      {authorized&&records.map(entry=><details className="evidence" key={entry.id+":"+entry.version}>
        <summary><span>{[entry.project_name,entry.event.project_id,feedbackLabel(entry.event)].filter(Boolean).join(" · ")}</span>
          <span className="tag">{new Date(entry.recorded_at).toLocaleDateString()}</span></summary>
        <div className="evidence-body">
          <p><strong>{entry.event.issue}</strong></p>
          {entry.event.specialist_feedback&&<p>{entry.event.specialist_feedback}</p>}
          {entry.event.action_taken&&<p>Recorded action: {entry.event.action_taken}</p>}
          {entry.event.observed_outcome&&<p>Observed outcome: {entry.event.observed_outcome}</p>}
          {entry.event.evidence.map((source,index)=>source.source_url&&
            <p key={index}><a href={source.source_url} target="_blank" rel="noreferrer">Original source{source.page?`, page ${source.page}`:""}</a></p>)}
          {["intervention adopted","intervention declined","outcome pending","outcome observed"].includes(entry.event.feedback)&&
            <button className="text-button" onClick={()=>setRevision(entry)}>Revise intervention record</button>}
        </div>
      </details>)}
      {authorized&&(projectSearch.trim()||kind)&&!records.length&&!comparisonMatches.length&&<p>No saved records match these filters.</p>}
      {loading&&<p role="status">Loading review history…</p>}
    </Panel>
    {authorized&&revision&&<Panel title={`Revise version ${revision.version}`}>
      <button className="secondary" onClick={()=>setRevision(null)}>Close revision</button>
      <FeedbackForm key={revision.id+":"+revision.version} revision={revision} enabled={enabled} localReview={localReview} authorizedToken={authorizedToken}
        onSaved={()=>{loadHistory();}}/>
    </Panel>}
  </>;
}
