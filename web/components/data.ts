export const closingWindowLabels={
  next_30:"Next 30 days",days_31_60:"31–60 days",days_61_90:"61–90 days",
  days_91_180:"91–180 days",all_upcoming:"All upcoming closing dates",
} as const;
export type ClosingWindow=keyof typeof closingWindowLabels;
export type Values = Record<string, unknown>;
export type Passport = {
  claim_id:string; evidence_type:string; project_id:string|null; contract_id:string|null;
  document_id:string|null; document_version:string|null; original_passage:string|null;
  page:number|null; section:string|null; source_url:string|null; verification_status:string;
  record_reference:string; attribution_scope:string; publication_date:string|null;
};
export type Finding = {claim_id:string; text:string; evidence:Passport; values:Values};
export type WorkspaceResult =
  {kind:"review";objective:string;horizon:number;closing_window?:ClosingWindow;total:number;rows:{project_id:string;project_name?:string;
    reported_closing_date?:string;days_to_close?:number|null;eligible_reported_amount_usd?:string;review_score?:number|null}[]} |
  {kind:"quality";issue?:string;cards:{issue:string;entity_type:string;records:number}[];
    financial_sources:{dataset:string;records:number}[]} |
  {kind:"comparison";metric:string;classification:string;activity_needs_confirmation?:boolean;
    left:{date?:string;value?:string;ambiguous:boolean};right:{date?:string;value?:string;ambiguous:boolean}} |
  {kind:"history";rows:{type:string;project_id?:string;date:string;decision:string;note?:string}[]};
export type Answer = {
  effective_scope?:RequestData|null; answer_measure?:string|null; workspace_result?:WorkspaceResult|null;
  executive_summary:string; execution_status:string; verified_numerical_findings:Finding[];
  relevant_historical_precedents:Finding[]; documented_risks:Finding[]; proposed_actions:Finding[];
  supporting_evidence:Finding[]; conflicting_evidence:Finding[]; information_gaps:string[];
  confidence_limitations:string[]; human_review_requirements:string[]; chronological_claim_ids:string[];
};
export type Bundle = {answer:Answer; generation:{status:string; paragraphs:{claim_id:string;excerpt:string}[]}};
export type Health = {dataset?:string;status:string; analytics:string; generation:string; registry_writes:boolean; local_review?:boolean};
export type RequestData = {question:string; [key:string]:unknown};
export type Row = {name:string|number|null; count:number; usd:string|null};
export type ReliabilityDimension = {
  dimension:"completeness"|"consistency"|"linkage"|"freshness";
  weight:number; available:number; passed:number; mean:number|null; applicable:boolean;
};
export type Portfolio = import("./geography").GeographyCatalog & {
  synthetic?:boolean;
  summary:{contracts:number; unique_suppliers:number|null; countries_economies:number; allocation_rows:number; projects:number; eligible_contracts:number; eligible_usd:string|null;
  reliability:number|null; first_date:string|null; last_date:string|null; snapshot:string|null};
  reliability_dimensions:ReliabilityDimension[];
  years:Row[]; categories:Row[]; methods:Row[]; regions:Row[]; countries:Row[]; review_types:Row[]; sector_groups:Row[]; subsector_groups:Row[]; award_series:string; signing_coverage?:Record<string,{first_date:string;last_date:string}>;
  sources:{dataset:string; source_url:string; retrieval_at:string}[]; filter_options:Record<string,string[]>;
  evidence_coverage:{projects:number;documents:number}; scope:string;
};
export const number = (v:unknown) => typeof v==="number" ? v.toLocaleString("en-US") : "—";
export const usd = (v:unknown) => v!=null ? new Intl.NumberFormat("en-US",{style:"currency",currency:"USD",notation:"compact",maximumFractionDigits:2}).format(Number(v)):"—";
export const label = (v:unknown) => typeof v==="string" ? v.replaceAll("_"," ").replace(/^./,x=>x.toUpperCase()):String(v??"Unknown");
export function query(values:Record<string,string|number|undefined>) {
  return new URLSearchParams(Object.entries(values).filter(([,v])=>v!==""&&v!==undefined).map(([k,v])=>[k,String(v)])).toString();
}
export async function api<T>(path:string, options?:RequestInit):Promise<T> {
  const result=await fetch("/api/"+path,options);
  if (!result.ok) {
    const error=await result.json().catch(()=>null);
    const detail=error?.detail;
    throw Error(typeof detail==="string"?detail:Array.isArray(detail)?detail.map((d:{msg:string})=>d.msg).join(", "):"The backend is unavailable. Check the local API service.");
  }
  return result.json();
}
export const post = (data:unknown, token?:string):RequestInit => ({
  method:"POST",headers:{"Content-Type":"application/json",...(token?{"X-Review-Token":token}:{})},body:JSON.stringify(data),
});
export async function download(kind:string, format:string, data:RequestData) {
  const response=await fetch(`/api/export/${kind}/${format}`,post(data));
  if (!response.ok) throw Error("The export could not be generated.");
  save(await response.blob(),`procureiq-${kind}.${format}`);
}
export function save(blob:Blob, filename:string) {
  const href=URL.createObjectURL(blob), link=document.createElement("a");
  link.href=href;link.download=filename;link.click();setTimeout(()=>URL.revokeObjectURL(href),1000);
}
