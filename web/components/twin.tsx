"use client";
import {useEffect,useMemo,useRef,useState} from "react";
import {Plus,Trash2} from "lucide-react";
import {CartesianGrid,ComposedChart,ReferenceArea,ReferenceLine,ResponsiveContainer,XAxis,YAxis} from "recharts";
import {api,download,post,save} from "./data";
import {Field,Head,Panel,Status} from "./shared";
import {CopilotHandoff} from "./context";

type Range={low:number;mode:number;high:number};
type Activity={duration:number|Range;buffer:number;after:Record<string,number>};
type Plan={name:string;activities:Record<string,Activity>;schedule_buffer?:number;mitigation_assumptions?:string};
type Row={id:number;name:string;range:Range;buffer:number;links:Record<number,number>};
type Schedule={plan:Plan;category:string;days:number};
type Preview={plan:Plan;changed:string[];basis:string};
type Stats={completion_days:{p50:number};completion_dates:{p50:string};probability_exceeding_deadline:number;
  completion_distribution:{start:number;end:number;count:number}[];dependency_analysis:{critical_path_at_mode:string[]}};
type Impact={scenario:{scenarios:Plan[];deadline_days:number;start_date:string;trials:number;seed:number};
  result:{results:Record<string,Stats>};recovered:number;slip:number;
  affected:Record<string,{median_finish_delta_days:number;probability_finishes_later:number}>};
const days=(n:number)=>n.toLocaleString("en-US",{maximumFractionDigits:2});
const share=(n:number)=>(100*n).toFixed(2)+"%";
const numeric=(n:number)=>Number.isFinite(n)?n:"";
const valid=(n:number)=>Number.isFinite(n)&&n>=0&&n<=10000;
const today=()=>{const d=new Date();d.setMinutes(d.getMinutes()-d.getTimezoneOffset());return d.toISOString().slice(0,10);};
const dateAfter=(date:string,n:number)=>new Date(Date.parse(date)+Math.ceil(n)*86400000).toISOString().slice(0,10);
const fixed=(n:number)=>({low:n,mode:n,high:n});
const keyName=(name:string)=>name.trim().toLowerCase();

function rowsFrom(plan:Plan){
  const names=Object.keys(plan.activities);
  return names.map((name,id)=>{
    const a=plan.activities[name];
    return {name,id,range:typeof a.duration==="number"?fixed(a.duration):a.duration,buffer:a.buffer,
      links:Object.fromEntries(Object.entries(a.after).map(([parent,lag])=>[names.indexOf(parent),lag]))};
  });
}
function toPlan(rows:Row[],buffer:number):Plan{
  const names=new Map(rows.map(r=>[r.id,r.name.trim()]));
  return {name:"Original Plan",schedule_buffer:buffer,activities:Object.fromEntries(rows.map(r=>[names.get(r.id)!,{
    duration:r.range.low===r.range.high?r.range.mode:r.range,buffer:r.buffer,
    after:Object.fromEntries(Object.entries(r.links).map(([id,lag])=>[names.get(+id)!,lag])),
  }]))};
}
function describe(a:Activity){
  const d=a.duration, parents=Object.entries(a.after).map(([name,lag])=>name+(lag?` + ${lag} days`:""));
  return `${typeof d==="number"?d:d.mode} days, buffer ${a.buffer} days, ${parents.length?"after "+parents.join(", "):"project start"}`;
}
function Distribution({data,name,deadline,domain,maxCount}:{
  data:Stats["completion_distribution"];name:string;deadline:number;domain:[number,number];maxCount:number;
}) {
  return <div><h3>{name}</h3>
    <div className="chart twin-distribution" role="group" aria-label={`${name} histogram · deadline ${deadline} days`}>
      <ResponsiveContainer width="100%" height="100%"><ComposedChart data={data} accessibilityLayer margin={{left:10,right:14,top:12,bottom:24}}>
        <CartesianGrid vertical={false} strokeDasharray="3 3"/>
        <XAxis type="number" dataKey="start" domain={domain} allowDataOverflow tickCount={5} tickFormatter={days} tick={{fontSize:10}}
          label={{value:"Completion duration (days)",position:"bottom"}}/>
        <YAxis type="number" dataKey="count" domain={[0,maxCount]} allowDecimals={false} tick={{fontSize:10}}
          label={{value:"Simulation trials",angle:-90,position:"insideLeft"}}/>
        {data.map(bin=><ReferenceArea key={bin.start} x1={bin.start} x2={bin.end} y1={0} y2={bin.count}
          shape={({x,y,width,height}:{x:number;y:number;width:number;height:number})=>
            <rect className="twin-histogram-bin" x={x} y={y} width={width} height={height} fill="#3d79ec" stroke="white" strokeWidth={1}>
              <title>{bin.start}–{bin.end} days: {bin.count} trials</title>
            </rect>}/>)}
        <ReferenceLine x={deadline} stroke="#a34b20" strokeWidth={2} strokeDasharray="5 4"/>
      </ComposedChart></ResponsiveContainer>
    </div>
    <p className="twin-deadline-key"><span aria-hidden="true"/> Target deadline · {days(deadline)} days</p>
  </div>;
}

const completionDate = new Intl.DateTimeFormat("en-US",{dateStyle:"medium",timeZone:"UTC"});

function Results({impact,activity,delay,onAsk}:{impact:Impact;activity:string;delay:number;onAsk:(c:CopilotHandoff)=>void}){
  const {result,scenario,slip,recovered,affected}=impact;
  const [error,setError]=useState("");
  const entries=Object.entries(result.results);
  const bins=entries.flatMap(([,s])=>s.completion_distribution);
  const deadline=scenario.deadline_days;
  const domain:[number,number]=[Math.max(0,Math.floor(Math.min(...bins.map(b=>b.start),deadline))-1),
    Math.ceil(Math.max(...bins.map(b=>b.end),deadline))+1];
  const peak=Math.max(...bins.map(b=>b.count));
  const path=entries[0][1].dependency_analysis.critical_path_at_mode;
  const comparison=slip-recovered;
  const late=entries[1][1].probability_exceeding_deadline,after=entries[2][1].probability_exceeding_deadline;
  return <Panel title="Simulation Results" className="twin-results-anchor">
    <div className="twin-outcomes">{entries.map(([name,s])=><div key={name}>
      <b>{name}</b><strong>{completionDate.format(new Date(s.completion_dates.p50))}</strong>
      <span>{days(s.completion_days.p50)} days · median</span>
      <span>{share(s.probability_exceeding_deadline)} chance of missing target</span>
    </div>)}</div>
    <div className="twin-reading"><strong>{days(Math.abs(recovered))} days {recovered<0?"added":"recovered"}</strong>
      <p>A {days(delay)}-day delay to {activity} {slip>0?`moves median completion back ${days(slip)} days`:"leaves median completion unchanged"}.
        {" "}With the selected response, the median finish is {Math.abs(comparison)<.001?"back on schedule":`${days(Math.abs(comparison))} days ${comparison>0?"later":"earlier"} than planned`}.
        {late!==after&&` The chance of missing the target changes from ${share(late)} to ${share(after)}.`}</p>
    </div>
    <h3>Downstream activities affected by the delay</h3>
    <div className="actions">{Object.keys(scenario.scenarios[0].activities).filter(name=>Object.hasOwn(affected,name)).map(name=><span className="twin-affected" key={name}>
      {name} · {affected[name].median_finish_delta_days>0?`+${days(affected[name].median_finish_delta_days)} days at median`:`later in ${share(affected[name].probability_finishes_later)} of trials`}
    </span>)}{!Object.keys(affected).length&&<span>No later activities were affected.</span>}</div>
    <p className="meta">Activities driving the planned finish: {path.join(" → ")}.</p>
    <details className="technical-details"><summary>Compare Plan Distributions</summary>
      <p className="meta">{scenario.trials.toLocaleString("en-US")} paired simulations with the same random draws for each plan. Dates round up to a whole day.</p>
      <div className="twin-chart-grid">{entries.map(([name,s])=><Distribution key={name} name={name} data={s.completion_distribution} deadline={deadline} domain={domain} maxCount={peak}/>)}</div>
    </details>
    <div className="actions print-hide">
      <button type="button" className="secondary" onClick={()=>onAsk({label:"Submitted hypothetical simulation",
        question:"Explain the simulated completion estimates, mitigation and downstream delay.",workspace:{kind:"simulation"},simulation:scenario})}>Ask Copilot about this simulation</button>
      <details><summary>Export</summary><div className="actions">
        <button type="button" className="secondary" onClick={()=>save(new Blob([JSON.stringify({...result,scenario},null,2)],{type:"application/json"}),"procureiq-simulation.json")}>Simulation JSON</button>
        {["csv","md"].map(format=><button type="button" key={format} className="secondary" onClick={()=>
          download("twin",format,{question:"Simulate assumptions",simulation:scenario}).catch(e=>setError(e.message))}>{format==="csv"?"CSV":"Markdown"}</button>)}
        <button type="button" className="secondary" onClick={()=>window.print()}>Print</button>
      </div></details>
    </div><Status error={error}/>
  </Panel>;
}

export function Twin({onAsk,reviewPackage}:{reviewPackage:Record<string,unknown>|null;onAsk:(c:CopilotHandoff)=>void}){
  const [rows,setRows]=useState<Row[]>([]);
  const [category,setCategory]=useState("Example"),[pack,setPack]=useState<Record<string,unknown>|null>(null);
  const [start,setStart]=useState(today),[target,setTarget]=useState("");
  const [buffer,setBuffer]=useState(0),[selected,setSelected]=useState(0),[delay,setDelay]=useState(14);
  const [strategy,setStrategy]=useState("none"),[recovery,setRecovery]=useState(7),[notes,setNotes]=useState("");
  const [preview,setPreview]=useState<Preview|null>(null),[impact,setImpact]=useState<Impact|null>(null);
  const [busy,setBusy]=useState(""),[error,setError]=useState(""),[issue,setIssue]=useState("");
  const [timeline,setTimeline]=useState<{starts:Record<string,number>;total:number}|null>(null);
  const [editing,setEditing]=useState(false),[ai,setAI]=useState(false);
  const results=useRef<HTMLDivElement>(null);
  // Preserve the original range while the user types a multi-digit duration.
  const initialRange=useRef<Range|null>(null);
  const plan=useMemo(()=>toPlan(rows,buffer),[rows,buffer]);
  const activity=rows.find(r=>r.id===selected)?.name.trim()??"";
  function clear(){setImpact(null);setError("");setPreview(null);}
  function edit(next:Row[]){clear();setRows(next);}
  function change(id:number,patch:Partial<Row>){edit(rows.map(r=>r.id===id?{...r,...patch}:r));}
  function remove(id:number){
    const next=rows.filter(r=>r.id!==id).map(r=>{const links={...r.links};delete links[id];return {...r,links};});
    if(id===selected)setSelected(next[0].id);
    edit(next);
  }
  function install(data:Schedule,source:Record<string,unknown>|null){
    const date=today();
    edit(rowsFrom(data.plan));setPack(source);setCategory(data.category);setBuffer(data.plan.schedule_buffer??0);
    setStart(date);setTarget(dateAfter(date,data.days));setSelected(0);setDelay(14);setStrategy("none");
    setRecovery(7);setNotes("");setAI(false);setEditing(false);
  }
  async function load(name:string,source:Record<string,unknown>|null=null){
    setBusy("Loading schedule…");setError("");
    try{install(await api<Schedule>("scenarios/template?category="+encodeURIComponent(name),post(source)),source);}
    catch(e){setError((e as Error).message);}finally{setBusy("");}
  }
  useEffect(()=>{void load("Example");},[]);
  useEffect(()=>{
    setTimeline(null);setIssue("");
    if(!rows.length)return;
    const names=rows.map(r=>keyName(r.name));
    if(names.some(n=>!n||["__proto__","constructor","prototype"].includes(n))||new Set(names).size!==names.length){
      setIssue("Give every activity a different name.");return;
    }
    if(!valid(buffer)||rows.some(r=>![r.range.low,r.range.mode,r.range.high,r.buffer,...Object.values(r.links)].every(valid)
      ||r.range.low>r.range.mode||r.range.mode>r.range.high)){
      setIssue("Use 0–10,000 days and check the minimum and maximum in Advanced Settings.");return;
    }
    const controller=new AbortController();
    const timer=setTimeout(()=>{
      api<NonNullable<typeof timeline>>("scenarios/timeline",{...post(plan),signal:controller.signal})
        .then(data=>{if(!controller.signal.aborted)setTimeline(data);})
        .catch(e=>{if(!controller.signal.aborted)setIssue(e.message);});
    },120);
    return ()=>{clearTimeout(timer);controller.abort();};
  },[plan]);
  async function draft(source:Record<string,unknown>){
    setBusy("Preparing an editable Qwen schedule…");setError("");
    try{
      const data=await api<{activities:Plan["activities"];notes:string}>("scenarios/draft",post(source));
      install({plan:{name:"Original Plan",activities:data.activities},category:"AI draft",days:Number(source.planned_duration_days)},source);
      setAI(true);setNotes(data.notes);setStrategy("custom");
    }catch(e){setError((e as Error).message);}finally{setBusy("");}
  }
  async function review(){
    setBusy("Checking proposed changes…");setError("");
    try{setPreview(await api<Preview>("scenarios/preview",post({plan:{...plan,name:"mitigation"},notes,package:pack})));}
    catch(e){setError((e as Error).message);}finally{setBusy("");}
  }
  async function run(){
    setBusy("Simulating impact…");setError("");
    try{
      const data=await api<Impact>("scenarios/impact",post({plan,start,target,activity,delay,strategy,
        recovery:strategy==="accelerate"?recovery:0,confirmed:strategy==="custom"?preview?.plan:undefined}));
      setImpact(data);
      requestAnimationFrame(()=>results.current?.scrollIntoView({block:"nearest"}));
    }catch(e){setError((e as Error).message);}finally{setBusy("");}
  }
  return <div className="twin"><Head title="Procurement Digital Twin" description="Explore how procurement decisions could affect your schedule."/>
    <fieldset className="twin-inputs" disabled={!!busy}>
      <Panel title="Procurement Schedule">
        <div className="actions twin-run">
          <Field label="Template"><select value={category} onChange={e=>void load(e.target.value)}>
            {(ai||category==="Manual")&&<option disabled>{category}</option>}
            {["Example","Works","Goods","Consulting Services"].map(c=><option key={c}>{c}</option>)}
          </select></Field>
          <button type="button" className="secondary" onClick={()=>void load("Example")}>Load example</button>
          <button type="button" className="secondary" disabled={!reviewPackage} title="Use the latest submitted checklist package"
            onClick={()=>void load("Example",reviewPackage)}>Import from Preventive Review</button>
          <button className="text-button" type="button" onClick={()=>setEditing(!editing)}>{editing?"Cancel":"New scenario"}</button>
        </div>
        {editing&&<form className="actions" onSubmit={e=>{
          e.preventDefault();const values=new FormData(e.currentTarget);
          const name=String(values.get("description")).trim(),duration=Number(values.get("duration"));
          if(!name){setError("Enter a package description.");return;}
          const source={description:name,risk_information:values.get("risk")||undefined,planned_duration_days:duration};
          if((e.nativeEvent as SubmitEvent).submitter?.getAttribute("value")==="manual"){
            install({category:"Manual",days:duration,plan:{name:"Original Plan",activities:{[name]:{duration,buffer:0,after:{}}}}},source);
          }else void draft(source);
        }}>
          <Field label="Package description"><input name="description" required maxLength={240}/></Field>
          <Field label="Known risks"><input name="risk" maxLength={240}/></Field>
          <Field label="Planned duration (days)"><input name="duration" type="number" min={1} max={10000} required/></Field>
          <button className="secondary">Suggest schedule</button>
          <button className="secondary" value="manual">Start manually</button>
        </form>}
        {pack&&<div className="actions"><strong>{String(pack.description)}</strong>
          {!ai&&<button type="button" className="text-button" onClick={()=>void draft(pack)}>Suggest schedule with Qwen</button>}</div>}
        <p className="meta">{ai?"AI-suggested schedule":category==="Manual"?"User-entered schedule":pack?"Template scaled to the imported package duration":"Illustrative demo"} · Editable planning assumptions, not official requirements or historical estimates.</p>
        {rows.length>0&&<>
          <div className="twin-plan">
            <div className="twin-scroll"><table className="twin-table"><thead><tr><th>Activity Name</th><th>Expected Duration (days)</th><th>Starts After</th><th aria-label="Remove"/></tr></thead>
              <tbody>{rows.map((r,i)=>{
                const parents=Object.keys(r.links);
                return <tr key={r.id}>
                  <td><input aria-label={`Activity name ${i+1}`} value={r.name} maxLength={240} onChange={e=>change(r.id,{name:e.target.value})}/></td>
                  <td><input type="number" min={0} max={10000} step="any" aria-label={`Expected duration for ${r.name}`} value={numeric(r.range.mode)}
                    onFocus={()=>{initialRange.current=r.range;}} onBlur={()=>{initialRange.current=null;}}
                    onChange={e=>{
                      const mode=e.target.valueAsNumber;
                      const range=initialRange.current??r.range;
                      change(r.id,{range:range.low===range.high?fixed(mode):{low:Math.min(range.low,Number.isFinite(mode)?mode:range.low),mode,high:Math.max(range.high,Number.isFinite(mode)?mode:range.high)}});
                    }}/></td>
                  <td><select aria-label={`Starts after for ${r.name}`} value={parents.length>1?"multiple":parents[0]??""}
                    onChange={e=>change(r.id,{links:e.target.value===""?{}:{[e.target.value]:r.links[+e.target.value]??0}})}>
                    <option value="">Project start</option>
                    {parents.length>1&&<option disabled value="multiple">{parents.map(id=>rows.find(p=>p.id===+id)?.name).join(" + ")}</option>}
                    {rows.filter(p=>p.id!==r.id).map(p=><option value={p.id} key={p.id}>{p.name}</option>)}
                  </select></td>
                  <td><button type="button" className="text-button" aria-label={`Remove ${r.name}`} disabled={rows.length===1} onClick={()=>remove(r.id)}><Trash2 size={15}/></button></td>
                </tr>;
              })}</tbody></table></div>
            <div className="twin-timeline"><h3>Planned timeline</h3>
              {timeline&&<><div className="twin-scroll">{rows.map(r=>{
                const name=r.name.trim(),total=timeline.total||1;
                return <div key={r.id} className="twin-line" title={`${name} · starts on day ${days(timeline.starts[name]??0)}`}>
                  <span>{name}</span><div><i style={{left:(timeline.starts[name]??0)/total*100+"%",width:(r.range.mode+r.buffer)/total*100+"%"}}/></div>
                  <b>{days(r.range.mode+r.buffer)}d</b></div>;
              })}</div><strong>Total planned duration: {days(timeline.total)} days</strong></>}
              <Status error={issue}/>
            </div>
          </div>
          <button type="button" className="text-button" disabled={rows.length>=24} onClick={()=>{
            const id=Math.max(...rows.map(r=>r.id))+1;
            edit([...rows,{id,name:`Activity ${id+1}`,range:fixed(1),buffer:0,links:{[rows[rows.length-1].id]:0}}]);
            requestAnimationFrame(()=>document.querySelector<HTMLInputElement>(`[aria-label="Activity name ${rows.length+1}"]`)?.select());
          }}><Plus size={15}/>Add activity</button>
          <details className="technical-details"><summary>Advanced Settings</summary>
            <p className="meta">Expected duration sets the most likely value. Minimum and maximum define a triangular range. Set all three equal for a fixed duration. Templates and AI drafts start at ±20% except the example and Works design consultancy (12–32 days before scaling). New activities start at one fixed day. Buffers and waiting days add time.</p>
            <Field label="Schedule buffer (days)"><input type="number" min={0} step="any" value={numeric(buffer)} onChange={e=>{clear();setBuffer(e.target.valueAsNumber);}}/></Field>
            {rows.map(r=><div className="twin-settings" key={r.id}><strong>{r.name}</strong>
              {(["low","high","buffer"] as const).map((key,i)=><Field key={key} label={["Minimum","Maximum","Buffer"][i]}>
                <input aria-label={`${r.name} ${key}`} type="number" min={0} step="any" value={numeric(key==="buffer"?r.buffer:r.range[key])}
                  onChange={e=>change(r.id,key==="buffer"?{buffer:e.target.valueAsNumber}:{range:{...r.range,[key]:e.target.valueAsNumber}})}/>
              </Field>)}
              <div><Field label="Also starts after"><select aria-label={`Also starts after for ${r.name}`} value="" onChange={e=>change(r.id,{links:{...r.links,[e.target.value]:0}})}>
                <option value="" disabled>Add activity link</option>{rows.filter(p=>p.id!==r.id&&!(p.id in r.links)).map(p=><option key={p.id} value={p.id}>{p.name}</option>)}
              </select></Field>
              {Object.entries(r.links).map(([id,lag])=>{
                const parent=rows.find(p=>p.id===+id)?.name;
                return <div key={id} className="actions"><Field label={`Wait after ${parent} (days)`}><input aria-label={`${r.name} wait after ${parent}`} type="number" min={0} step="any" value={numeric(lag)}
                  onChange={e=>change(r.id,{links:{...r.links,[id]:e.target.valueAsNumber}})}/></Field>
                  <button type="button" className="text-button" onClick={()=>{const links={...r.links};delete links[+id];change(r.id,{links});}}>Remove link</button></div>;
              })}</div>
            </div>)}
          </details>
        </>}
      </Panel>
      {rows.length>0&&<Panel title="Test a Scenario">
        <div className="twin-fields">
          <Field label="Activity affected"><select value={selected} onChange={e=>{clear();setSelected(+e.target.value);}}>
            {rows.map(r=><option key={r.id} value={r.id}>{r.name}</option>)}</select></Field>
          <Field label="Potential delay (days)"><input type="number" min={0} step="any" value={numeric(delay)} onChange={e=>{clear();setDelay(e.target.valueAsNumber);}}/></Field>
          <Field label="Mitigation strategy"><select value={strategy} onChange={e=>{clear();setStrategy(e.target.value);}}>
            <option value="none">Take no corrective action</option><option value="accelerate">Accelerate the delayed activity</option>
            <option value="custom">Describe a mitigation</option>
          </select></Field>
          {strategy==="accelerate"&&<Field label="Recover up to (days)"><input type="number" min={0} step="any" value={numeric(recovery)} onChange={e=>{clear();setRecovery(e.target.valueAsNumber);}}/></Field>}
        </div>
        {strategy==="custom"&&<><div className="actions twin-custom">
          <Field label="Proposed mitigation"><input value={notes} maxLength={240} placeholder={`Reduce ${activity} by 3 days`} onChange={e=>{clear();setNotes(e.target.value);}}/></Field>
          <button className="secondary" disabled={!notes.trim()||!timeline} onClick={review}>Preview changes</button>
        </div>{preview&&<div className="twin-reading"><b>{preview.basis}</b>
          {preview.changed.map(name=><p key={name}>{name} · {describe(plan.activities[name])} → {describe(preview.plan.activities[name])}</p>)}
          <p>Simulate Impact confirms these changes for this run only.</p></div>}</>}
        <div className="actions twin-submit">
          <Field label="Start date"><input type="date" value={start} onChange={e=>{setImpact(null);setStart(e.target.value);}}/></Field>
          <Field label="Target completion date"><input type="date" min={start} value={target} onChange={e=>{setImpact(null);setTarget(e.target.value);}}/></Field>
          <button className="primary" disabled={!timeline||!start||!target||target<start||!valid(delay)||strategy==="custom"&&!preview||strategy==="accelerate"&&(!valid(recovery)||!recovery||!delay)}
            onClick={run}>Simulate Impact</button>
        </div>
        {target&&start&&target<start&&<p role="alert">Choose a target on or after the start date.</p>}
      </Panel>}
    </fieldset>
    {busy&&<p role="status">{busy}</p>}<Status error={error}/>
    <div ref={results}>{impact&&<Results impact={impact} activity={activity} delay={delay} onAsk={onAsk}/>}</div>
  </div>;
}
