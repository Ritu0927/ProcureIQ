"use client";

import {useEffect,useRef,useState} from "react";
import {ExternalLink,FileSearch} from "lucide-react";
import {CopilotHandoff,OpenRecord,ScopeSummary} from "./context";
import {api,Finding,Health,label,Passport,post,query} from "./data";
import {Evidence,Field,Head,Panel,Status,useData} from "./shared";

type DocumentRecord={
  version_id:string;title:string;document_id:string;kind:string;publication_date:string|null;
  edition:string|null;download_url:string|null;parse_status:string;project_ids:string[];page_count:number;observations:number;
};
type ComparisonSide={
  title:string|null;kind:string|null;project_name:string|null;value:string|null;
  activity_reference:string|null;activity_description?:string|null;activity_matches?:boolean;rating_mentions:string[]|null;
};
type Pair={id:string;left:Finding;right:Finding};
type ComparisonData={items:Finding[];display?:Record<string,Partial<Record<"left"|"right",ComparisonSide>>>};

const documentTypes:Record<string,string>={
  PAD:"Project Appraisal Document",ISR:"Implementation Status and Results Report",
  ICR:"Implementation Completion and Results Report",ICRR:"Implementation Completion Report Review",
  PLAN:"Procurement Plan",PPSD:"Project Procurement Strategy for Development",POLICY:"Procurement policy",
  PPAR:"Project Performance Assessment Report",SPD:"Standard Procurement Document",GUIDANCE:"Procurement guidance",
};
const metricNames:Record<string,string>={
  pdo_rating:"Project Development Objective (PDO) rating",
  implementation_progress_rating:"Implementation progress rating",
  completion_outcome_rating:"Completion outcome rating",
  procurement_method:"Procurement method",
  activity_status:"Procurement activity status",
};
const decisions=[
  ["needs review","Needs further review"],
  ["explained by reporting scope","Explained by reporting scope"],
  ["insufficient comparable evidence","Sources are insufficient to compare"],
  ["documented revision","Documented revision"],
] as const;
const dateFormat=new Intl.DateTimeFormat("en-US",{dateStyle:"medium",timeZone:"UTC"});
const formatDate=(value:unknown)=>typeof value==="string"&&Number.isFinite(Date.parse(value))?dateFormat.format(new Date(value)):null;
const recordedDate=new Intl.DateTimeFormat("en-US",{dateStyle:"medium",timeStyle:"short",timeZone:"UTC"});
const reviewDate=(value:string)=>{
  const stamp=value.replace(" ","T");
  const parsed=Date.parse(/(?:Z|[+-]\d\d:\d\d)$/.test(stamp)?stamp:stamp+"Z");
  return Number.isFinite(parsed)?recordedDate.format(parsed)+" UTC":"Date unavailable";
};
const reviewLabel=(decision:string)=>decisions.find(([value])=>value===decision)?.[1]??label(decision);
export const typeName=(kind:string)=>documentTypes[kind]?`${documentTypes[kind]} (${kind})`:label(kind);
const metricName=(value:unknown)=>metricNames[String(value)]??label(value);

function SourceLink({url,title="Open original source"}:{url:string|null|undefined;title?:string}) {
  return url?<a className="document-source" href={url} target="_blank" rel="noreferrer">{title} <ExternalLink size={13} aria-hidden="true"/></a>:null;
}

function comparePairs(items:Finding[]):Pair[] {
  const byId=new Map<string,Partial<Pair>>();
  for(const item of items) {
    const id=String(item.values.id);
    const side=item.values.side;
    if(side!=="left"&&side!=="right")continue;
    const pair=byId.get(id)??{id};
    pair[side]=item;
    byId.set(id,pair);
  }
  return [...byId.values()].flatMap(pair=>pair.id&&pair.left&&pair.right?[{id:pair.id,left:pair.left,right:pair.right}]:[]);
}

function reportValue(side:ComparisonSide|undefined,isRating:boolean) {
  const value=side?.value?.replace(/\s+/g," ").trim();
  return isRating&&value?value.replace(/^[a-z]/,letter=>letter.toUpperCase()):value;
}

function ReviewAuthorization({enabled,token,onChange}:{enabled:boolean;token:string;onChange:(value:string)=>void}) {
  const dialog=useRef<HTMLDialogElement>(null);
  return <>
    {enabled&&<div className="actions">
      <button type="button" className="secondary" onClick={()=>dialog.current?.showModal()}>{token?"Change review authorization":"Authorize reviews"}</button>
      {token&&<button type="button" className="text-button" onClick={()=>onChange("")}>Clear authorization</button>}
    </div>}
    <dialog className="feedback-dialog" ref={dialog} aria-labelledby="comparison-auth-title">
      <h3 id="comparison-auth-title">Authorize comparison reviews</h3>
      <p>Use your local review token for this visit to Compare Documents. Authorization is checked before viewing or recording decisions.</p>
      <form onSubmit={event=>{
        event.preventDefault();
        const form=event.currentTarget;
        onChange(String(new FormData(form).get("authorization")));
        form.reset();
        dialog.current?.close();
      }}>
        <Field label="Review authorization token"><input name="authorization" type="password" autoComplete="off" required/></Field>
        <div className="actions"><button type="submit" className="primary">Use token</button>
          <button type="button" className="secondary" onClick={()=>dialog.current?.close()}>Cancel</button></div>
      </form>
    </dialog>
  </>;
}

export type ComparisonReviewPage={
  items:{id:number;decision:string;rationale:string;recorded_at:string;project_name?:string|null;
    anchors:{project_id:string;metric:string;sources:Passport[]}|null}[];
  next_offset:number|null;
};
export function ComparisonReviewEntries({items}:Pick<ComparisonReviewPage,"items">) {
  return <>{items.map(item=><details key={item.id} className="evidence">
    <summary>{[item.project_name?`${item.project_name} (${item.anchors?.project_id})`:item.anchors?.project_id,
      item.anchors&&metricName(item.anchors.metric),reviewLabel(item.decision),reviewDate(item.recorded_at)].filter(Boolean).join(" · ")}</summary>
    <div className="evidence-body"><p>{item.rationale}</p>
      {item.anchors?.sources.map((source,index)=><p key={index}>
        {index===0?"Earlier source":"Later source"}{source.page&&` · Page ${source.page}`} <SourceLink url={source.source_url}/>
      </p>)}
    </div>
  </details>)}</>;
}

function readablePassage(text:string) {
  return text.replace(/\u00ad[ \t]*\r?\n[ \t]*/g,"").replace(/\u00ad/g,"")
    .replace(/-\r?\n(?=[a-z])/g,"-")
    .replace(/^[ \t]*[-_=|+─]{3,}[ \t]*$/gm,"")
    .replace(/[ \t]*\r?\n[ \t]*/g," ").replace(/\s+/g," ").trim();
}
export const tableLike=(text:string)=>/\||\S[ \t]{3,}\S/.test(text);
export function Passage({text}:{text:string}) {
  return tableLike(text)?<><p className="meta">Compare table columns with the original document if the extract is hard to read.</p>
    <blockquote>{text}</blockquote></>:<blockquote>{readablePassage(text)}</blockquote>;
}

function ReviewDecision({pair,enabled,token,localReview}:{pair:Pair;enabled:boolean;token:string;localReview:boolean}) {
  const [saving,setSaving]=useState(false);
  const inFlight=useRef(false);
  const allowed=enabled&&(localReview||Boolean(token));
  const [message,setMessage]=useState("");
  const [failed,setFailed]=useState(false);
  const [history,setHistory]=useState<ComparisonReviewPage["items"]>([]);
  const [historyError,setHistoryError]=useState("");
  const [revision,setRevision]=useState(0);
  useEffect(()=>{
    setHistory([]);setHistoryError("");
    if(!allowed)return;
    const controller=new AbortController();
    api<ComparisonReviewPage>("comparisons/reviews?"+query({pair_id:pair.id}),{
      headers:token?{"X-Review-Token":token}:undefined,signal:controller.signal,
    }).then(result=>{if(!controller.signal.aborted)setHistory(result.items);})
      .catch(()=>{if(!controller.signal.aborted)setHistoryError("Saved decisions could not be loaded. Check your review authorization.");});
    return ()=>controller.abort();
  },[allowed,token,pair.id,revision]);
  return <section className="comparison-review" aria-label="Specialist review">
    <h3>Specialist review</h3>
    {enabled?<form onChange={()=>setMessage("")} onSubmit={async event=>{
      event.preventDefault();
      if(!allowed||inFlight.current||message&&!failed)return;
      inFlight.current=true;
      const currentForm=event.currentTarget;
      const fields=new FormData(currentForm);
      setSaving(true);setMessage("");setFailed(false);
      try {
        await api<{review_id:number}>("comparisons/review",post({
          pair_id:pair.id,decision:fields.get("decision"),rationale:fields.get("rationale"),
        },token));
        currentForm.reset();
        setMessage("Review decision recorded.");setRevision(value=>value+1);
      } catch(error) {
        setFailed(true);setMessage((error as Error).message);
      } finally {inFlight.current=false;setSaving(false);}
    }}>
      <div className="comparison-review-fields">
        <Field label="Review decision"><select name="decision" aria-label="Review decision">{decisions.map(([value,text])=>
          <option key={value} value={value}>{text}</option>)}</select></Field>
        <Field label="Review notes"><textarea name="rationale" rows={2} required maxLength={240} placeholder="Why did you choose this decision?"/></Field>
      </div>
      <div className="actions"><button className="primary" disabled={!allowed||saving||Boolean(message&&!failed)}>{saving?"Recording…":"Record decision"}</button></div>
    </form>:<p className="meta">Read-only session. Review recording is disabled.</p>}
    {enabled&&!allowed&&<p className="meta">Authorize reviews to record a decision.</p>}
    {historyError&&<p className="meta">{historyError}</p>}
    {history[0]&&<section aria-label="Latest recorded decision">
      <h4>Latest recorded decision</h4>
      <p><strong>{reviewLabel(history[0].decision)}</strong> · {reviewDate(history[0].recorded_at)}</p>
      <p>{history[0].rationale}</p>
    </section>}
    {history.length>1&&<details><summary>Earlier comparison decisions</summary><ComparisonReviewEntries items={history.slice(1)}/></details>}
    {message&&<p role={failed?"alert":"status"} className={failed?"error":undefined}>{message}</p>}
  </section>;
}

const isRatingMetric=(pair:Pair)=>String(pair.left.values.metric).endsWith("_rating");
const isPlanComparison=(pair:Pair)=>String(pair.left.values.classification)==="dated_plan_change_or_difference"||
  ["procurement_method","activity_status"].includes(String(pair.left.values.metric));
const hasMultipleRatings=(side:ComparisonSide|undefined)=>new Set(side?.rating_mentions??[]).size>1;

function comparisonOption(pair:Pair,display:ComparisonData["display"]) {
  const {left_date,right_date,metric}=pair.left.values;
  const sides=display?.[pair.id];
  const reference=sides?.left?.activity_reference??sides?.right?.activity_reference;
  return [metricName(metric),`${formatDate(left_date)??"Date unavailable"} → ${formatDate(right_date)??"Date unavailable"}`,
    reference].filter(Boolean).join(" · ");
}

function Comparison({pairs,display,enabled,token,localReview,onTokenChange,onUse,onAsk}:{
  pairs:Pair[];display:ComparisonData["display"];enabled:boolean;token:string;localReview:boolean;onTokenChange:(value:string)=>void;
  onUse:(finding:Finding)=>void;onAsk:(context:CopilotHandoff)=>void;
}) {
  const [selectedPair,setPair]=useState("");
  const [authRevision,setAuthRevision]=useState(0);
  const pair=pairs.find(item=>item.id===selectedPair)??pairs[0];
  const topic=String(pair.left.values.metric);
  const options=pairs.map(item=>comparisonOption(item,display));
  const left=pair?display?.[pair.id]?.left:undefined;
  const right=pair?display?.[pair.id]?.right:undefined;
  const isRating=Boolean(pair&&isRatingMetric(pair));
  const isPlan=Boolean(pair&&isPlanComparison(pair));
  const activityMatches=isPlan&&left?.activity_matches===true;
  const activityDescription=left?.activity_description??right?.activity_description;
  const activityRefs=[...new Set([left?.activity_reference,right?.activity_reference].filter(Boolean))];
  const leftValue=reportValue(left,isRating);
  const rightValue=reportValue(right,isRating);
  return <Panel title="Document changes" subtitle={left?.project_name??right?.project_name??String(pair.left.values.project_id)}>
    {pairs.length>1&&<details>
      <summary>Choose a comparison ({pairs.length})</summary>
      <ul>{pairs.map((item,index)=><li key={item.id}><button type="button" className="text-button"
        aria-pressed={item.id===pair.id} onClick={()=>setPair(item.id)}>
        {options[index]}{options.filter(option=>option===options[index]).length>1?
          ` · Comparison ${options.slice(0,index+1).filter(option=>option===options[index]).length}`:""}
      </button></li>)}</ul>
    </details>}
    <div className="comparison-heading"><h3>{metricName(topic)}</h3>
      {isPlan&&<section aria-label="Procurement activity">
        <p><strong>{activityDescription??"Activity description unavailable"}</strong></p>
        {activityRefs.length>0&&<p>Activity reference: {activityRefs.join(" / ")}</p>}
        <p className="meta">{activityMatches?"The reference and description match in both plan rows.":
          activityDescription?"Activity match needs confirmation. The description shown comes from the available plan excerpt.":
          "Activity match needs confirmation."}</p>
      </section>}
    </div>
    <div className="comparison-grid">{([["Earlier document",pair.left,left,leftValue],["Later document",pair.right,right,rightValue]] as const).map(([caption,finding,metadata,value])=>{
      const {evidence}=finding;
      const reported=formatDate(finding.values[finding.values.side==="left"?"left_date":"right_date"]);
      const published=formatDate(evidence.publication_date);
      return <article className="comparison" key={finding.claim_id}>
        <p className="comparison-kicker">{caption}</p>
        <h3 title={metadata?.title??undefined}>{metadata?.kind?(documentTypes[metadata.kind]??label(metadata.kind)):"Document type unavailable"}</h3>
        <p className="meta">{[reported?`Reported ${reported}`:null,
          published&&published!==reported?`Published ${published}`:!reported?"Date unavailable":null,evidence.page?`Page ${evidence.page}`:null].filter(Boolean).join(" · ")}</p>
        <p className="comparison-value"><span>{isPlan&&!activityMatches?"Extracted value · needs confirmation":"Extracted value"}</span><strong>{isRating&&hasMultipleRatings(metadata)?"Multiple ratings in passage":value??"See supporting passage"}</strong></p>
        <SourceLink url={evidence.source_url}/>
      </article>;
    })}</div>
    <details key={pair.id} className="comparison-passage"><summary>View supporting evidence</summary>
      <div className="comparison-grid">{([["Earlier document",pair.left],["Later document",pair.right]] as const).map(([caption,finding])=>
        <section key={finding.claim_id}>
          <h4>{caption}{finding.evidence.page?` · Page ${finding.evidence.page}`:""}</h4>
          {finding.evidence.original_passage?<Passage text={finding.evidence.original_passage}/>:<p>Passage unavailable.</p>}
          <button className="text-button" type="button" onClick={()=>onUse(finding)}>Record feedback</button>
        </section>)}</div>
    </details>
    <button className="secondary" type="button" onClick={()=>onAsk({
      label:"Selected document comparison",project:pair.left.evidence.project_id??undefined,
      question:"What changed in this document comparison, and what needs confirmation?",
      workspace:{kind:"comparison",pair_id:pair.id},
    })}>Ask Copilot about this comparison</button>
    <div className="comparison-review-layout">
      <ReviewDecision key={pair.id+":"+authRevision} pair={pair} enabled={enabled} token={token} localReview={localReview}/>
      {!localReview&&<ReviewAuthorization enabled={enabled} token={token} onChange={value=>{onTokenChange(value);setAuthRevision(revision=>revision+1);}}/>}
    </div>
  </Panel>;
}

function BrowseExcerpt({item,onUse,onAsk}:{item:Finding;onUse:(finding:Finding)=>void;onAsk:(context:CopilotHandoff)=>void}) {
  const evidence=item.evidence;
  const passage=evidence.original_passage??"";
  const page=evidence.page?`Page ${evidence.page}`:"Page unavailable";
  const table=tableLike(passage)||/^[ \t]*[-_=+─]{3,}[ \t]*$/m.test(passage);
  const text=table?"":readablePassage(passage);
  const excerpt=text.length>360?text.slice(0,360).replace(/\s+\S*$/,"")+"…":text;
  return <div>
    <p className="meta">{page} · {evidence.verification_status==="unreviewed_candidate"?"Not reviewed":label(evidence.verification_status)}</p>
    {table?<p>Table-based evidence — view original document{evidence.page&&`, page ${evidence.page}`}.</p>:
      excerpt?<blockquote>{excerpt}</blockquote>:<p>Excerpt unavailable.</p>}
    <div className="actions">
      <SourceLink url={evidence.source_url} title="Open source document"/>
      {evidence.document_version&&<button className="text-button" type="button" onClick={()=>onAsk({
        label:"Selected source passage",question:"What does this cited passage report?",project:evidence.project_id??undefined,
        workspace:{kind:"document",document_version:evidence.document_version!,passage:evidence.record_reference,page:evidence.page??undefined},
      })}>Ask Copilot about this passage</button>}
      {evidence.project_id&&<button className="text-button" type="button" onClick={()=>onUse(item)}>Record feedback</button>}
    </div>
  </div>;
}

function DocumentCard({document,observations,onUse,onAsk,onChanges,changesOpen}:{
  document:DocumentRecord;observations:Finding[];onUse:(finding:Finding)=>void;onAsk:(context:CopilotHandoff)=>void;
  onChanges?:()=>void;changesOpen:boolean;
}) {
  const unique=[...new Map(observations.map(item=>[JSON.stringify([item.evidence.document_version,item.evidence.record_reference,
    item.evidence.page,item.evidence.project_id]),item])).values()];
  const [first,...additional]=unique;
  const publication=formatDate(document.publication_date);
  return <article className="document-card">
    <h3>{document.title}</h3>
    <p className="meta">{[typeName(document.kind),publication?`Published ${publication}`:"Publication date unavailable",...document.project_ids].join(" · ")}</p>
    <div className="actions"><SourceLink url={document.download_url??first?.evidence.source_url} title="Open original document"/>
      {onChanges&&<button type="button" className="text-button" aria-expanded={changesOpen} onClick={onChanges}>View Changes</button>}</div>
    <details><summary>View relevant evidence</summary>
      <button type="button" className="text-button" onClick={()=>onAsk({
        label:document.title,question:"Find procurement evidence in this document.",
        project:document.project_ids.length===1?document.project_ids[0]:undefined,
        workspace:{kind:"document",document_version:document.version_id},
      })}>Ask Copilot about this document</button>
      {first?<BrowseExcerpt item={first} onUse={onUse} onAsk={onAsk}/>:<p>No preselected excerpts are available.</p>}
      {additional.map((item,index)=><details key={item.claim_id}>
        <summary>Supporting passage {index+1}{item.evidence.page&&` · Page ${item.evidence.page}`}</summary>
        <BrowseExcerpt item={item} onUse={onUse} onAsk={onAsk}/>
      </details>)}
    </details>
  </article>
}

export function Documents({health,onUse,project,contract,refs,selectedEvidence,navigate,onAsk}:{
  health:Health|null;onAsk:(context:CopilotHandoff)=>void;onUse:(finding:Finding)=>void;project:string;contract:string;
  refs:Record<string,string>;selectedEvidence:Finding|null;navigate:OpenRecord;
}) {
  const [filters,setFilters]=useState<Record<string,string>>({project});
  const [offset,setOffset]=useState(0);
  const [resetCount,setResetCount]=useState(0);
  const page=useData<{items:DocumentRecord[];observations:Record<string,Finding[]>;next_offset:number|null;
    total:number;project_has_archived_documents:boolean|null;project_url:string|null}>(
    "documents?"+query({...filters,offset,limit:10}),
  );
  const changes=useData<ComparisonData>("comparisons?include_display=true");
  const pairs=comparePairs(changes.data?.items??[]);
  const [openChanges,setOpenChanges]=useState("");
  const [token,setToken]=useState("");
  const projectPairs=filters.project?pairs.filter(pair=>pair.left.evidence.project_id===filters.project):[];
  function comparison(key:string,matches:Pair[]) {
    return openChanges===key&&matches.length>0&&<Comparison key={key} pairs={matches} display={changes.data?.display}
      enabled={health?.registry_writes===true} localReview={health?.local_review===true} token={token} onTokenChange={setToken} onUse={onUse} onAsk={onAsk}/>;
  }
  function toggleChanges(key:string) {
    setOpenChanges(previous=>previous===key?"":key);
  }
  const result=page.loading||page.error?null:page.data;
  return <div className="document-library"><Head title="Document Library" description="Find project documents and compare what their sources report."/>
    <ScopeSummary scope={{project_id:filters.project}} title="Document search scope"/>
    {(project||filters.project)&&<button className="secondary" onClick={()=>{
      setFilters({});setOffset(0);setOpenChanges("");setResetCount(count=>count+1);
      if(project)navigate("documents","");
    }}>Clear project context</button>}
      {refs.document&&<Panel title="Selected evidence">
        <p className="meta">{refs.page&&`Page ${refs.page}`}{contract&&" · Documents are searched by project"}</p>
        {selectedEvidence?<><Evidence item={selectedEvidence} onFeedback={onUse} compact hideRecordDetails/>
          {selectedEvidence.evidence.document_version&&<button className="secondary" type="button" onClick={()=>onAsk({
            label:"Selected source passage",question:"What does this cited passage report?",project,
            workspace:{kind:"document",document_version:selectedEvidence.evidence.document_version!,passage:selectedEvidence.evidence.record_reference,
              page:selectedEvidence.evidence.page??undefined},
          })}>Ask Copilot about this passage</button>}</>:<>
          <p>The exact passage is unavailable in this browser session.</p>
        </>}
      </Panel>}
      <Panel title="Document search"><form key={resetCount} onSubmit={event=>{
        event.preventDefault();setOffset(0);setOpenChanges("");
        setFilters(Object.fromEntries(Array.from(new FormData(event.currentTarget),([key,value])=>[key,String(value).trim()])));
      }}>
        <div className="form-grid">
          <Field label="Project ID"><input name="project" defaultValue={filters.project} placeholder="Optional" pattern="P[0-9]{6}"/></Field>
          <Field label="Document type"><select name="kind" defaultValue={filters.kind??""}>
            <option value="">Any document type</option>{Object.keys(documentTypes).map(kind=><option value={kind} key={kind}>{typeName(kind)}</option>)}
          </select></Field>
          <Field label="Topic"><input name="topic" defaultValue={filters.topic} placeholder="Subject or observation category"/></Field>
        </div>
        <details className="technical-details"><summary>Additional filters</summary><div className="form-grid">
          <Field label="Verification status"><select name="status" defaultValue={filters.status??""}><option value="">Any status</option>
            <option value="unreviewed_candidate">Not reviewed</option></select></Field>
          <Field label="Published from"><input name="start" type="date" defaultValue={filters.start??""}/></Field>
          <Field label="Published to"><input name="end" type="date" defaultValue={filters.end??""}/></Field>
        </div></details>
        <div className="actions"><button className="primary"><FileSearch size={16}/>Search documents</button></div>
      </form>
      <Status {...page}/>
      <Status error={changes.error}/>
      {result&&<>
        <p role="status">{result.total.toLocaleString("en-US")} matching {result.total===1?"document":"documents"}</p>
        {result.total===0&&(result.project_has_archived_documents===false?
          <div className="empty"><p>No archived documents available for this project.</p>
            <SourceLink url={result.project_url} title="Open World Bank project page"/>
          </div>:<p className="empty">No documents match the selected filters.</p>)}
        {projectPairs.length>0&&<section aria-label="Project changes">
          <button type="button" className="secondary" aria-expanded={openChanges==="project"} onClick={()=>toggleChanges("project")}>View Changes</button>
          {comparison("project",projectPairs)}
        </section>}
        {result.items.map(document=>{
          const matches=pairs.filter(pair=>[pair.left,pair.right].some(side=>side.evidence.document_version===document.version_id));
          return <div key={document.version_id}>
            <DocumentCard document={document} observations={result.observations[document.version_id]??[]}
              changesOpen={openChanges===document.version_id}
              onChanges={matches.length?()=>toggleChanges(document.version_id):undefined} onUse={onUse} onAsk={onAsk}/>
            {comparison(document.version_id,matches)}
          </div>;
        })}
        <div className="actions">{offset>0&&<button className="secondary" onClick={()=>{setOpenChanges("");setOffset(offset-10);}}>Previous</button>}
          {result.next_offset!=null&&<button className="secondary" onClick={()=>{setOpenChanges("");setOffset(result.next_offset!);}}>Next</button>}</div>
      </>}
      </Panel>
  </div>;
}
