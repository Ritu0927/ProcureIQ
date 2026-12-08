export type Values = Record<string, unknown>;
export type Passport = {
  claim_id:string; evidence_type:string; project_id:string|null; contract_id:string|null;
  document_id:string|null; document_version:string|null; original_passage:string|null;
  page:number|null; section:string|null; source_url:string|null; verification_status:string;
  record_reference:string; attribution_scope:string; publication_date:string|null;
};
export type Finding = {claim_id:string; text:string; evidence:Passport; values:Values};
export type Answer = {
  executive_summary:string; execution_status:string; verified_numerical_findings:Finding[];
  relevant_historical_precedents:Finding[]; documented_risks:Finding[]; proposed_actions:Finding[];
  supporting_evidence:Finding[]; conflicting_evidence:Finding[]; information_gaps:string[];
  confidence_limitations:string[]; human_review_requirements:string[]; chronological_claim_ids:string[];
};
export type Bundle = {answer:Answer; generation:{status:string; paragraphs:{claim_id:string;excerpt:string}[]}};
export type Health = {status:string; analytics:string; generation:string; registry_writes:boolean};
export type RequestData = {question:string; [key:string]:unknown};
export type Row = {name:string|number|null; count:number; usd:string|null};
export type Portfolio = {
  summary:{contracts:number; projects:number; eligible_contracts:number; eligible_usd:string|null;
  reliability:number|null; first_date:string|null; last_date:string|null; snapshot:string|null};
  years:Row[]; categories:Row[]; methods:Row[]; regions:Row[]; countries:Row[];
  sources:{dataset:string; source_url:string; retrieval_at:string}[]; filter_options:Record<string,string[]>;
  evidence_coverage:{projects:number;documents:number}; scope:string;
};
export const number = (v:unknown) => typeof v==="number" ? v.toLocaleString("en-US") : "—";
export const usd = (v:unknown) => v!=null ? new Intl.NumberFormat("en-US",{style:"currency",currency:"USD",notation:"compact",maximumFractionDigits:2}).format(Number(v)):"—";
export const label = (v:unknown) => typeof v==="string" ? v.replace(/^wbg-code:|^reported-label:/,"").replaceAll("_"," ").replace(/^./,x=>x.toUpperCase()):String(v??"Unknown");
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
