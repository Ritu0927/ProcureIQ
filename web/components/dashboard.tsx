"use client";
import {FormEvent,useState} from "react";
import {ArrowDownToLine, ArrowRight, BriefcaseBusiness, CalendarDays, ChevronDown, Database, FileCheck2, FolderOpen, Layers3, SlidersHorizontal} from "lucide-react";
import {CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis} from "recharts";
import {Finding, label, number, Portfolio, query, Row, usd} from "./data";
import {Evidence,Field,Head,Panel,Status,useData} from "./shared";

const filters=[["region","Region"],["country","Country"],["sector","Sector"],["category","Category"],["method","Method"]] as const;
const colors=["#3977ed","#50a0f4","#77baf3","#a5d2fa","#c7e1fa"];
export function Dashboard({navigate}:{navigate:(view:string,project?:string)=>void}) {
  const [active,setActive]=useState("");
  const [extended,setExtended]=useState(false);
  const [breakdown,setBreakdown]=useState("categories");
  const [metric,setMetric]=useState("count");
  const {data,error,loading}=useData<Portfolio>("portfolio?"+active);
  function apply(e:FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setActive(query(Object.fromEntries(Array.from(new FormData(e.currentTarget),([k,v])=>[k,String(v)]))));
  }
  const current=new URLSearchParams(active);
  const insights=useData<{priorities:Finding[];concerns:Finding[]}>("portfolio/insights?"+query({
    region:current.get("region")??undefined,project_id:current.get("project_id")??undefined,
  }));
  const s=data?.summary;
  const cards=[
    {title:"Projects",value:number(s?.projects),meta:active?"Projects with matching signatures":"Projects in snapshot",icon:FolderOpen,tone:"blue"},
    {title:"Signed contracts",value:number(s?.contracts),meta:"Current award records",icon:BriefcaseBusiness,tone:"violet"},
    {title:"Eligible award value",value:usd(s?.eligible_usd),meta:s?`${number(s.contracts-s.eligible_contracts)} held from aggregation`:"USD · published allocations",icon:Layers3,tone:"green"},
    {title:"Information reliability",value:s?.reliability!=null?`${(s.reliability*100).toFixed(1)}%`:"—",meta:"Mean across included contracts",icon:FileCheck2,tone:"orange"},
  ];
  const rows=(data?.[breakdown as "categories"|"methods"|"regions"|"countries"]??[]) as Row[];
  return <>
    <Head title="Executive command center" description="Monitor public procurement activity, portfolio evidence and review priorities.">
      <button className="secondary" onClick={()=>navigate("reports")}><ArrowDownToLine size={16}/>Reports & exports</button>
    </Head>
    <div className="snapshot"><span><Database size={15}/>Source snapshot</span><span>{s?.snapshot??"Checking source coverage"}</span>
      <span className="dot"/><span>{s?.first_date&&s?.last_date?`Signing coverage ${s.first_date.slice(0,4)}–${s.last_date.slice(0,4)}`:"Historical reporting"}</span></div>
    <form className="filterbar panel" onSubmit={apply}>
      <div className="filter-title"><SlidersHorizontal size={17}/><span>Portfolio filters</span></div>
      <div className="filter-fields">
      {filters.slice(0,extended?5:3).map(([key,title])=><Field key={key} label={title}><div className="select-wrap"><select name={key} aria-label={title}><option value="">{key==="country"?"All countries":key==="category"?"All categories":"All "+title.toLowerCase()+"s"}</option>
        {data?.filter_options[key]?.map(x=><option key={x} value={x}>{label(x)}</option>)}</select><ChevronDown size={14}/></div></Field>)}
      {extended&&<><Field label="Project ID"><input name="project_id" placeholder="P170178" pattern="P[0-9]{6}"/></Field>
      <Field label="From"><input type="date" name="start"/></Field><Field label="To"><input type="date" name="end"/></Field></>}
      <div className="filter-actions"><button type="button" className="secondary compact" onClick={()=>setExtended(x=>!x)}>{extended?"Fewer filters":"More filters"}</button><button className="primary compact">Apply filters</button></div>
      </div>
    </form>
    <Status loading={loading} error={error}/>
    <div className="card-grid">
      {cards.map(({title,value,meta,icon:Icon,tone})=><section className="panel kpi" key={title}><span className={"kpi-icon "+tone}><Icon size={19}/></span><p>{title}</p><strong>{value}</strong><small>{meta}</small></section>)}
    </div>
    <div className="chart-grid">
      <Panel title="Procurement activity" subtitle="Signed contracts by calendar year · boundary years may be partial">
        <div className="chart-select"><select aria-label="Activity metric" value={metric} onChange={e=>setMetric(e.target.value)}><option value="count">Contract count</option><option value="value">Eligible USD</option></select></div>
        {data&&data.years.length>0 ? <div className="chart"><ResponsiveContainer width="100%" height="100%"><LineChart accessibilityLayer data={data.years.map(r=>({...r,value:Number(r.usd)}))} margin={{top:12,right:21,bottom:3,left:4}}>
          <CartesianGrid vertical={false} stroke="#e6ebf4" strokeDasharray="4 4"/>
          <XAxis dataKey="name" axisLine={false} tickLine={false} tick={{fontSize:11,fill:"#65728a"}}/>
          <YAxis axisLine={false} tickLine={false} tick={{fontSize:11,fill:"#65728a"}} tickFormatter={n=>metric==="count"?number(n):usd(n)}/>
          <Tooltip formatter={v=>metric==="count"?number(v):usd(v)} labelFormatter={v=>`Year ${v}`}/>
          <Line dataKey={metric} name={metric==="count"?"Contracts":"Eligible USD"} stroke="#3477ed" fill="none" dot={{r:3,fill:"#3477ed",strokeWidth:0}} strokeWidth={2.6} isAnimationActive={false}/>
        </LineChart></ResponsiveContainer></div>:<p className="empty">No signed records for these filters.</p>}
      </Panel>
      <Panel title="Portfolio composition" subtitle="Share of signed contracts">
        <div className="chart-select"><select aria-label="Portfolio breakdown" value={breakdown} onChange={e=>setBreakdown(e.target.value)}><option value="categories">Category</option><option value="methods">Method</option><option value="regions">Region</option><option value="countries">Country</option></select></div>
        <div className="bars">{rows.slice(0,5).map((r,i)=>{const pct=s?.contracts?r.count/s.contracts*100:0;return <div className="bar-row" key={r.name??i}><div><span>{label(r.name)}</span><strong>{pct.toFixed(1)}%</strong></div><div className="bar-track"><i style={{width:pct+"%",background:colors[i]}}/></div></div>})}{!rows.length&&<p className="empty">No composition data.</p>}</div>
      </Panel>
    </div>
    <div className="chart-grid bottom-grid">
      <Panel title="Management attention" subtitle="Review priorities">
        <Status loading={insights.loading} error={insights.error}/>
        {insights.data?.priorities.map(item=><div className="priority-mini" key={item.claim_id}>
          <button className="text-button" onClick={()=>navigate("detective",item.evidence.project_id??"")}>{item.evidence.project_id}</button>
          <span>{String(item.values.project_name)}</span><b>{String(item.values.review_score??"Unknown")}</b>
        </div>)}
        {insights.data?.priorities.length===0&&<p className="empty">No public-data priorities for this region or project.</p>}
        <button className="text-button" onClick={()=>navigate("attention")}>Open attention queue <ArrowRight size={16}/></button>
      </Panel>
      <Panel title="Evidence coverage" subtitle="Project-linked documents">
        <div className="coverage"><strong>{number(data?.evidence_coverage.documents)}</strong> versions across <strong>{number(data?.evidence_coverage.projects)}</strong> projects</div>
        {insights.data?.concerns.length ? <details><summary>Documented historical context</summary>{insights.data.concerns.map(item=><Evidence key={item.claim_id} item={item}/>)}</details>:null}
        <div className="actions"><button className="text-button" onClick={()=>navigate("documents")}>Explore evidence <ArrowRight size={16}/></button></div>
      </Panel>
    </div>
    {data&&<footer className="page-foot"><CalendarDays size={15}/>{data.scope}</footer>}
  </>;
}
