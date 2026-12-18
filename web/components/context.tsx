"use client";
import {ClosingWindow,Finding,label,query} from "./data";
import type {GeographyCatalog} from "./geography";
import {useData} from "./shared";

export const awardSeriesLabels:Record<string,string>={all_step:"All STEP awards (FY2017 onward)",current_step:"Current STEP awards (FY2020 onward)",historical_step:"Historical STEP awards (FY2017–FY2019)"};
const portfolioKeys=["fiscal_year","review_type","region","country","sector","subsector","category","method","project_id","start","end"] as const;
type PortfolioKey=typeof portfolioKeys[number];
export type PortfolioScope=Partial<Record<PortfolioKey,string>>;
export type OpenRecord=(view:string,project?:string,contract?:string)=>void;

export type CopilotHandoff = {
  label:string; question:string; project?:string; contract?:string; asOf?:string;
  workspace: {kind:"project"|"package"|"simulation"|"history"} |
    {kind:"review";objective:string;horizon?:number;closing_window?:ClosingWindow} |
    {kind:"document";document_version:string;passage?:string;page?:number} |
    {kind:"comparison";pair_id:string};
  package?:unknown; simulation?:unknown;
};

export function portfolioScope(params:URLSearchParams):PortfolioScope {
  const scope=Object.fromEntries(portfolioKeys.flatMap(key=>{
    const value=params.get("pf_"+key);
    return value&&!((key==="sector"||key==="subsector")&&/^(original|source|reported):/.test(value)) ? [[key,value]] : [];
  })) as PortfolioScope;
  if(!scope.sector)delete scope.subsector;
  return scope;
}
export function writePortfolioScope(params:URLSearchParams, scope:string) {
  params.delete("pf_award_series");
  params.delete("pf_classification_view");
  const applied=new URLSearchParams(scope);
  for(const key of portfolioKeys){
    const value=applied.get(key);
    if(value&&!((key==="sector"||key==="subsector")&&/^(original|source|reported):/.test(value))) params.set("pf_"+key,value);
    else params.delete("pf_"+key);
  }
}
export function rankingScope(scope:PortfolioScope) {
  return {region:scope.region,country_key:scope.country,sector:scope.sector,subsector:scope.subsector,project_id:scope.project_id};
}
export function briefingScope(scope:PortfolioScope) {
  return {...rankingScope(scope),category:scope.category,method:scope.method,fiscal_year:scope.fiscal_year?Number(scope.fiscal_year):undefined,review_type:scope.review_type,start:scope.start,end:scope.end};
}
export const portfolioQuery=(scope:PortfolioScope)=>query(scope);

const labels:Record<string,string>={award_series:"Award series",review_type:"Review type",region:"Region",country_key:"Geography",sector:"Sector",subsector:"Subsector",
  year:"Calendar year",fiscal_year:"Fiscal year",group_by:"Grouped by",project_id:"Project",contract_id:"Contract",category:"Category",method:"Method",start:"Signed from",end:"Signed through"};
export function ScopeSummary({scope,title="Scope",empty="All available records"}:{
  scope:Record<string,unknown>;title?:string;empty?:string;
}) {
  const geography=useData<GeographyCatalog>(scope.region||scope.country_key?"geography":null);
  const sectors=useData<{classifications:{
    sector:string;sector_name:string;subsector:string;subsector_name:string;
    original_sector:string;original_subsector:string;major_sector_raw:string|null;sector_raw:string|null;
  }[]}>(scope.sector?"sectors":null);
  const values=Object.entries(labels).flatMap(([key,name])=>{
    const raw=scope[key];
    const value=typeof raw==="number"?String(raw):raw;
    if(typeof value!=="string"||!value||(key==="group_by"&&value==="total")) return [];
    const geo=geography.data;
    const rows=sectors.data?.classifications??[];
    const display=key==="award_series"?awardSeriesLabels[value]:key==="region"?geo?.region_labels[value]:key==="country_key"?geo?.geography_options.find(row=>row.key===value)?.label:
      key==="sector"?rows.find(row=>row.sector===value)?.sector_name??rows.find(row=>row.original_sector===value)?.major_sector_raw:
      key==="subsector"?rows.find(row=>row.subsector===value)?.subsector_name??rows.find(row=>row.original_subsector===value)?.sector_raw:undefined;
    return [`${name}: ${display??(key==="category"||key==="method"||key==="group_by"?label(value):value)}`];
  });
  return <p className="meta context-scope"><strong>{title}</strong> · {values.length?values.join(" · "):empty}</p>;
}

export const evidenceKeys=["document","version","passage","page"] as const;
export function evidenceReferences(finding:Finding) {
  const e=finding.evidence;
  return {document:e.document_id??"",version:e.document_version??"",passage:e.record_reference,page:e.page?.toString()??""};
}
export function rememberEvidence(finding:Finding) {
  const refs=evidenceReferences(finding);
  try {sessionStorage.setItem("piq-evidence:"+query(refs),JSON.stringify(finding));} catch { /* The URL still preserves the references. */ }
  return refs;
}
export function recalledEvidence(params:URLSearchParams, project:string) {
  if(typeof window==="undefined"||!params.get("passage")) return null;
  const refs=Object.fromEntries(evidenceKeys.map(key=>[key,params.get(key)??""]));
  try {
    const finding=JSON.parse(sessionStorage.getItem("piq-evidence:"+query(refs))??"null") as Finding|null;
    return finding?.evidence.evidence_type==="document" && (finding.evidence.project_id??"")===project &&
      query(evidenceReferences(finding))===query(refs) ? finding : null;
  } catch {return null;}
}
