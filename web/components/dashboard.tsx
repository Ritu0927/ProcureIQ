"use client";
import {FormEvent,useState} from "react";
import {BriefcaseBusiness, CalendarDays, Database, FolderOpen, Layers3, SlidersHorizontal, UsersRound} from "lucide-react";
import {CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis} from "recharts";
import {label, number, Portfolio, query, Row, usd} from "./data";
import {Field,Head,Panel,Status,useData} from "./shared";

import {GeographyFields, readGeography} from "./geography";
import {FilterPicker} from "./filter-picker";

import {PortfolioScope,portfolioQuery,ScopeSummary} from "./context";
import {BriefingExport} from "./workflows";
import {SectorFields} from "./sectors";

const filters=[["category","Category"],["method","Method"]] as const;
const colors=["#3977ed","#50a0f4","#77baf3","#a5d2fa","#c7e1fa"];
export function Dashboard({onScopeChange,scope,briefingProject,onAsk}:{onAsk:()=>void;onScopeChange:(scope:string)=>void;scope:PortfolioScope;briefingProject?:string}) {
  const active=portfolioQuery(scope);
  const [revision,setRevision]=useState(0);
  const [dates,setDates]=useState({start:scope.start??"",end:scope.end??""});
  const [classification,setClassification]=useState({category:scope.category??"",method:scope.method??""});
  const [fiscalYear,setFiscalYear]=useState(scope.fiscal_year??"");
  const [reviewType,setReviewType]=useState(scope.review_type??"");
  const [extended,setExtended]=useState(false);
  const [breakdown,setBreakdown]=useState("categories");
  const [metric,setMetric]=useState("count");
  const {data,error,loading}=useData<Portfolio>("portfolio?"+active);
  const coverage=data?.signing_coverage?.all_step;
  const start=dates.start||coverage?.first_date||"";
  const end=dates.end||coverage?.last_date||"";
  const validDates=(!start||!end||start<=end)&&(!coverage||
    (!start||start>=coverage.first_date)&&(!end||end<=coverage.last_date));
  function apply(e:FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if(!validDates) return;
    const form = new FormData(e.currentTarget);
    form.set("start", dates.start);
    form.set("end", dates.end);
    form.set("country", readGeography(form).country_key ?? "");
    form.delete("geographic_scope");
    const scope=query(Object.fromEntries(Array.from(form, ([key, value]) => [key, String(value)])));
    onScopeChange(scope);
  }
  const s=data?.summary;
  const advancedGeography=data?.geography_options.find(option=>option.key===scope.country);
  const activeAdvanced=[scope.subsector,scope.category,scope.method,scope.review_type,scope.fiscal_year,
    advancedGeography&&advancedGeography.kind!=="country"].filter(Boolean).length;
  const cards=[
    {title:"Projects",value:number(s?.projects),meta:"Projects with matching signatures",icon:FolderOpen,tone:"blue"},
    {title:"Signed contracts",value:number(s?.contracts),meta:"Source-scoped award records",icon:BriefcaseBusiness,tone:"violet"},
    {title:"Eligible award value",value:usd(s?.eligible_usd),meta:s?`${number(s.contracts-s.eligible_contracts)} held from aggregation`:"USD · published allocations",icon:Layers3,tone:"green"},
    {title:"Countries & Economies Covered",value:number(s?.countries_economies),meta:"Individual geographic entities",icon:UsersRound,tone:"orange"},
  ];
  const partialYears=[...new Set([
    s?.first_date&&!s.first_date.endsWith("-01-01")?s.first_date.slice(0,4):null,
    s?.last_date&&!s.last_date.endsWith("-12-31")?s.last_date.slice(0,4):null,
  ].filter(Boolean))];
  const activityCoverage=partialYears.length?`Signed contracts by calendar year · observed boundary years: ${partialYears.join(", ")} (partial)`:"Signed contracts by calendar year";
  const rows=(data?.[breakdown as "categories"|"methods"|"regions"|"countries"|"review_types"|"sector_groups"|"subsector_groups"]??[]) as Row[];
  return <div className="portfolio-summary">
    <Head title="Portfolio Overview" description="Explore public procurement activity and portfolio composition.">
      <button className="secondary print-hide" type="button" onClick={onAsk}>Ask Copilot about this portfolio</button>
    </Head>
    <BriefingExport key={briefingProject??""} scope={scope} project={briefingProject}/>
    <div className="snapshot"><span><Database size={15}/>Public data snapshot</span><span>{s?.snapshot??"Checking source coverage"}</span>
      <span className="dot"/><span>{s?.first_date&&s?.last_date?`Signing dates ${s.first_date} to ${s.last_date}`:"Historical reporting"}</span></div>
    <form key={revision} className="filterbar panel" onSubmit={apply} onReset={event=>{
      event.preventDefault();onScopeChange("");setDates({start:"",end:""});setClassification({category:"",method:""});setReviewType("");setFiscalYear("");setExtended(false);setRevision(value=>value+1);
    }}>
      <div className="filter-title"><SlidersHorizontal size={17}/><span>Portfolio filters</span></div>
      <div className="filter-fields">
      <GeographyFields catalog={data} advanced={extended} initialRegion={scope.region} initialCountry={scope.country}>
        <SectorFields advanced={extended} initialSector={scope.sector} initialSubsector={scope.subsector} primaryFields={<>
          <Field label="Signing date from"><input type="date" name="start" value={start}
            min={coverage?.first_date} max={coverage?.last_date} onChange={event=>setDates({...dates,start:event.target.value})}/></Field>
          <Field label="Signing date to"><input type="date" name="end" value={end}
            min={coverage?.first_date} max={coverage?.last_date} onChange={event=>setDates({...dates,end:event.target.value})}/></Field>
          <Field label="Project ID"><input name="project_id" defaultValue={scope.project_id} placeholder="P170178" pattern="P[0-9]{6}"/></Field>
        </>}/>
        <div id="portfolio-advanced" className="advanced-dashboard-fields" hidden={!extended}>
          {filters.map(([key,title])=><FilterPicker key={key} name={key} label={`Procurement ${title.toLowerCase()}`}
            value={classification[key]} searchName={key==="category"?"categories":"methods"}
            options={(data?.filter_options[key]??[]).map(value=>({key:value,name:label(value),group:""}))}
            onChange={value=>setClassification(previous=>({...previous,[key]:value}))}/>)}
          <FilterPicker name="review_type" label="Review type" searchName="review types" value={reviewType}
            options={["Prior","Post","Unknown"].map(name=>({key:name,name,group:""}))} onChange={setReviewType}/>
          <Field label="Fiscal year"><select name="fiscal_year" value={fiscalYear} onChange={event=>setFiscalYear(event.target.value)}>
            <option value="">All fiscal years</option>
            {data?.fiscal_years.map(year=><option key={year} value={year}>FY{year}</option>)}
          </select></Field>
        </div>
      </GeographyFields>
      <div className="filter-actions"><button type="reset" className="secondary compact">Reset</button><button type="button" className="secondary compact" aria-expanded={extended} onClick={()=>setExtended(x=>!x)}>{extended?"Fewer filters":"Advanced filters"}</button>
        {!extended&&activeAdvanced>0&&<span className="filter-active-count">{activeAdvanced} advanced {activeAdvanced===1?"filter":"filters"} active</span>}<button className="primary compact" disabled={!validDates}>Apply filters</button></div>
      </div>
      {!validDates&&<p role="alert" className="error">Choose a signing-date range within available signing dates.</p>}
    </form>
    <ScopeSummary scope={{...scope,country_key:scope.country}} title="Applied portfolio filters" empty="All STEP awards from FY2017 onward"/>
    <Status loading={loading} error={error}/>
    <div className="card-grid">
      {cards.map(({title,value,meta,icon:Icon,tone})=><section className="panel kpi" key={title}><span className={"kpi-icon "+tone}><Icon size={19}/></span><p>{title}</p><strong>{value}</strong><small>{meta}</small></section>)}
    </div>
    <div className="chart-grid">
      <Panel title="Procurement activity" subtitle={activityCoverage}>
        <div className="chart-select"><select aria-label="Activity metric" value={metric} onChange={e=>setMetric(e.target.value)}><option value="count">Contract count</option><option value="value">Eligible USD</option></select></div>
        {data&&data.years.length>0 ? <div className="chart"><ResponsiveContainer width="100%" height="100%"><LineChart accessibilityLayer data={data.years.map(r=>({...r,value:r.usd==null?null:Number(r.usd)}))} margin={{top:12,right:21,bottom:3,left:4}}>
          <CartesianGrid vertical={false} stroke="#e6ebf4" strokeDasharray="4 4"/>
          <XAxis dataKey="name" axisLine={false} tickLine={false} tick={{fontSize:11,fill:"#65728a"}}/>
          <YAxis axisLine={false} tickLine={false} tick={{fontSize:11,fill:"#65728a"}} tickFormatter={n=>metric==="count"?`${n/1000}k`:`$${(n/1e9).toFixed(0)}B`}/>
          <Tooltip formatter={v=>metric==="count"?number(v):usd(v)} labelFormatter={v=>`Year ${v}`}/>
          <Line dataKey={metric} name={metric==="count"?"Contracts":"Eligible USD"} stroke="#3477ed" fill="none" dot={{r:3,fill:"#3477ed",strokeWidth:0}} strokeWidth={2.6} isAnimationActive={false}/>
        </LineChart></ResponsiveContainer></div>:<p className="empty">No signed records for these filters.</p>}
      </Panel>
      <Panel title="Portfolio composition" subtitle="Share of signed contracts · project sector memberships can overlap">
        <div className="chart-select"><select aria-label="Portfolio breakdown" value={breakdown} onChange={e=>setBreakdown(e.target.value)}><option value="categories">Category</option><option value="methods">Method</option><option value="regions">Region</option><option value="countries">Geography</option><option value="review_types">Review type</option><option value="sector_groups">Sector</option><option value="subsector_groups">Subsector</option></select></div>
        <div className="bars">{rows.slice(0,5).map((r,i)=>{const pct=s?.contracts?r.count/s.contracts*100:0;return <div className="bar-row" key={r.name??i}><div><span>{label(r.name)}</span><strong>{pct.toFixed(1)}%</strong></div><div className="bar-track"><i style={{width:pct+"%",background:colors[i]}}/></div></div>})}{!rows.length&&<p className="empty">No composition data.</p>}</div>
      </Panel>
    </div>
    {data&&<footer className="page-foot"><CalendarDays size={15}/>{data.scope}</footer>}
  </div>;
}
