"use client";
import {Answer,Finding} from "./data";
import {Evidence} from "./shared";

type Relevance={
  shared_constraint?:string[];
  description_overlap?:number;stage_match?:boolean;sector_match?:boolean;
  category_observed_at_project?:boolean;institution_overlap?:boolean;market_overlap?:boolean;
};

function relevant(item:Finding) {
  const signals=item.values.relevance as Relevance|undefined;
  return Boolean(item.evidence.original_passage&&item.evidence.source_url&&signals&&
    ((item.evidence.page && signals.shared_constraint?.length) || (signals.description_overlap??0)>0&&
    (signals.stage_match||signals.sector_match||signals.institution_overlap||signals.market_overlap)));
}

function relevanceText(item:Finding,country:string) {
  const {stage_match,sector_match,category_observed_at_project,institution_overlap,market_overlap}=item.values.relevance as Relevance;
  const signals=[
    sector_match?"a related sector":null,stage_match?"the same procurement stage":null,
    category_observed_at_project?"the proposed category observed elsewhere on the source project":null,
    institution_overlap?"similar institutional terms":null,market_overlap?"similar market terms":null,
  ].filter(Boolean);
  const location=typeof item.values.source_country==="string"?item.values.source_country:null;
  const origin=location&&item.values.country_match===false
    ? `Cross-country example from ${location}; confirm how it applies in ${country}.`
    : location&&item.values.country_match===true?`Source project in ${location}.`
    : location?`Source geography: ${location}. Confirm local applicability in ${country}.`:"Source geography unavailable.";
  const shared=(item.values.relevance as Relevance).shared_constraint;
  if(shared?.length)return `${origin} Shared constraint terms include ${shared.join(", ")}.`;
  return `${origin} The passage shares package terms and ${signals.join("; ")}.${sector_match?"":" A sector match was not verified."}`;
}

export function PreventiveChecklist({answer,country,onFeedback}:{answer:Answer;country:string;onFeedback:(item:Finding)=>void}) {
  const shortlist=answer.proposed_actions.filter(relevant);
  const remaining=answer.proposed_actions.filter(item=>!shortlist.includes(item));
  return <div className="findings">
    <p className="meta">Use these checks to prepare the package. Confirm local requirements with a procurement specialist.</p>
    {shortlist.length?<ol className="preventive-checks">{shortlist.map(item=><li key={item.claim_id}>
      <h3>{String(item.values.check??item.text)}</h3>
      <p>{String(item.values.why??"")}</p>
      <p className="meta">{relevanceText(item,country)}</p>
      <Evidence item={item} heading="Supporting evidence" compact onFeedback={onFeedback}/>
    </li>)}</ol>:<p className="empty">There was not enough relevant public evidence to recommend a package-specific check. Add more package context or ask a procurement specialist.</p>}
    {remaining.length>0&&<details className="technical-details"><summary>Other retrieved evidence ({remaining.length})</summary>
      <p className="meta">These passages had insufficient context to support a check for this package.</p>
      {remaining.map(item=><Evidence key={item.claim_id} item={item} compact onFeedback={onFeedback}/>)}
    </details>}
    <details className="technical-details"><summary>Evidence coverage and specialist review</summary>
      <p>Evidence links and passages were checked against the source. Check that the local market, approval process and governing rules match your package before acting.</p>
      {answer.information_gaps.length>0&&<ul>{[...new Set(answer.information_gaps)].map(gap=><li key={gap}>{gap}</li>)}</ul>}
    </details>
  </div>;
}
