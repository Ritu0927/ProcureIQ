"use client";
import {useState} from "react";
import {Bar,BarChart,CartesianGrid,ResponsiveContainer,Tooltip,XAxis,YAxis} from "recharts";
import {api,post,save} from "./data";
import {Exports,Field,Head,Panel,Status,useData} from "./shared";
import {Graph} from "./graph";

type Duration=number|{low:number;mode:number;high:number};
type Activity={duration:Duration;buffer?:number;after?:Record<string,number>};
type Case={name:string;activities:Record<string,Activity>;schedule_buffer?:number;resource_assumptions?:string;mitigation_assumptions?:string};
type Scenario={seed:number;trials:number;deadline_days:number;start_date?:string;shock_activity?:string;shock_days?:number;scenarios:Case[]};
type Stats={completion_days:Record<string,number>;completion_dates?:Record<string,string>;probability_exceeding_deadline:number;
  completion_distribution:{start:number;end:number;count:number}[];
  dependency_analysis:{dependencies:{from:string;to:string;lag_days:number}[];critical_path_at_mode:string[];
    shock?:{added_days:number;completion_delta_days:number;downstream_finish_delta_days:Record<string,number>}};
  activity_start_days:Record<string,Record<string,number>>;activity_finish_days:Record<string,Record<string,number>>;
  duration_completion_pearson:Record<string,number|null>};
export function Twin() {
  const demo=useData<{input:Scenario}>("scenarios/demo");
  const [input,setInput]=useState<Scenario|null>(null),[result,setResult]=useState<{results:Record<string,Stats>}|null>(null);
  const [name,setName]=useState(""),[loading,setLoading]=useState(false),[error,setError]=useState("");
  const [draft,setDraft]=useState("");
  const [completedInput,setCompletedInput]=useState<Scenario|null>(null);
  const model=input??demo.data?.input;
  const active=result?.results[name];
  const edges=active?.dependency_analysis.dependencies.map(e=>({from:e.from,to:e.to,kind:`${e.lag_days} days lag · hypothetical`}))??[];
  function update(change:Partial<Scenario>){if(model)setInput({...model,...change})}
  function changeCase(i:number,value:Case){if(model)update({scenarios:model.scenarios.map((s,j)=>i===j?value:s)})}
  async function run(config:Scenario|undefined) {
    if(!config)return;setLoading(true);setError("");
    try {const simulation=await api<{results:Record<string,Stats>}>("simulation",post(config));setResult(simulation);setCompletedInput(config);setName(Object.keys(simulation.results)[0]);}
    catch(e){setError((e as Error).message)}finally{setLoading(false)}
  }
  return <><Head title="Procurement Digital Twin" description="Compare hypothetical schedules, milestone dependencies and interventions."/>
  <Panel title="Scenario settings" subtitle="Inputs are assumptions. Simulated probabilities are conditional on the submitted schedule.">
    <Status loading={demo.loading} error={demo.error}/>
    {model&&<><div className="actions"><button className="secondary" onClick={()=>{setInput(demo.data!.input);setDraft("");setResult(null)}}>Load hypothetical demonstration</button><button className="primary" disabled={loading} onClick={()=>run(model)}>Run simulation</button></div>
      <div className="form-grid">
      <Field label="Start date"><input type="date" value={model.start_date??""} onChange={e=>update({start_date:e.target.value||undefined})}/></Field>
      <Field label="Target duration (days)"><input type="number" value={model.deadline_days} min={0} onChange={e=>update({deadline_days:Number(e.target.value)})}/></Field>
      <Field label="Random seed"><input type="number" value={model.seed} min={0} onChange={e=>update({seed:Number(e.target.value)})}/></Field>
      <Field label="Trials"><input type="number" value={model.trials} min={1} max={20000} onChange={e=>update({trials:Number(e.target.value)})}/></Field>
      <Field label="Delay shock (days)"><input type="number" value={model.shock_days??0} min={0} onChange={e=>update({shock_days:Number(e.target.value)})}/></Field>
      <Field label="Activity receiving shock"><input value={model.shock_activity??""} onChange={e=>update({shock_activity:e.target.value||undefined})}/></Field>
      </div>
      <details><summary>Edit milestones and assumptions</summary>{model.scenarios.map((s,i)=><div key={i} className="twin-edit"><h3>{s.name}</h3>
        <div className="form-grid"><Field label="Contingency (days)"><input type="number" min={0} value={s.schedule_buffer??0} onChange={e=>changeCase(i,{...s,schedule_buffer:Number(e.target.value)})}/></Field>
        <Field label="Staffing assumptions"><input value={s.resource_assumptions??""} onChange={e=>changeCase(i,{...s,resource_assumptions:e.target.value||undefined})}/></Field>
        <Field label="Hypothetical intervention"><input value={s.mitigation_assumptions??""} onChange={e=>changeCase(i,{...s,mitigation_assumptions:e.target.value||undefined})}/></Field></div>
        {Object.entries(s.activities).map(([activity,a])=><div key={activity}><b>{activity}</b><div className="form-grid">
          {typeof a.duration==="number"?<Field label="Duration (days)"><input type="number" min={0} value={a.duration} onChange={e=>changeCase(i,{...s,activities:{...s.activities,[activity]:{...a,duration:Number(e.target.value)}}})}/></Field>:
           (["low","mode","high"] as const).map(k=><Field label={k+" duration"} key={k}><input type="number" min={0} value={(a.duration as Exclude<Duration,number>)[k]} onChange={e=>changeCase(i,{...s,activities:{...s.activities,[activity]:{...a,duration:{...a.duration as Exclude<Duration,number>,[k]:Number(e.target.value)}}}})}/></Field>)}
          <Field label="Review buffer (days)"><input type="number" min={0} value={a.buffer??0} onChange={e=>changeCase(i,{...s,activities:{...s.activities,[activity]:{...a,buffer:Number(e.target.value)}}})}/></Field>
        </div></div>)}</div>)}</details>
      <details><summary>Advanced dependency and scenario editor</summary><p className="meta">Edit the JSON to add or remove milestones and configure each predecessor in its after map.</p>
      <Field label="Scenario JSON"><textarea rows={12} value={draft||JSON.stringify(model,null,2)} onChange={e=>setDraft(e.target.value)}/></Field>
      <button className="secondary" onClick={()=>{try{const config=JSON.parse(draft||JSON.stringify(model));setInput(config);run(config)}catch{setError("Scenario JSON is invalid.")}}}>Run edited scenario</button></details>
    </>}
  </Panel><Status loading={loading} error={error}/>
  {result&&<Panel title="Scenario comparison"><div className="table-scroll"><table><thead><tr><th>Scenario</th><th>P50</th><th>P80</th><th>P90</th><th>Deadline exceeded</th></tr></thead><tbody>{Object.entries(result.results).map(([k,v])=><tr key={k}><td><button className="text-button" onClick={()=>setName(k)}>{k}</button></td>{["p50","p80","p90"].map(p=><td key={p}>{v.completion_days[p]} days {v.completion_dates?.[p]&&<small>{v.completion_dates[p]}</small>}</td>)}<td>{(v.probability_exceeding_deadline*100).toFixed(2)}%</td></tr>)}</tbody></table></div>
  <div className="actions"><button className="secondary" onClick={()=>save(new Blob([JSON.stringify(result,null,2)],{type:"application/json"}),"procureiq-simulation.json")}>Export simulation JSON</button>
  {model&&<a href="#schedule-detail">Inspect scenario details</a>}</div>
  {completedInput&&<Exports kind="twin" request={{question:"Simulate assumptions",simulation:completedInput}}/>}</Panel>}
  {active&&<><div id="schedule-detail" className="chart-grid"><Panel title="Completion distribution" subtitle={name}><div className="chart"><ResponsiveContainer width="100%" height="100%"><BarChart accessibilityLayer data={active.completion_distribution.map(b=>({...b,range:`${b.start}–${b.end}`}))}><CartesianGrid vertical={false} strokeDasharray="3 3"/><XAxis dataKey="range" tick={{fontSize:10}}/><YAxis/><Tooltip/><Bar dataKey="count" fill="#3d79ec" isAnimationActive={false}/></BarChart></ResponsiveContainer></div></Panel>
    <Panel title="Dependency graph" subtitle="User-supplied hypothetical links"><Graph edges={edges}/></Panel></div>
  <Panel title="Milestone timeline" subtitle="P50 starts and finishes"><p>Critical path at modal duration · {active.dependency_analysis.critical_path_at_mode.join(" → ")}</p>
    {Object.entries(active.activity_finish_days).map(([k,v])=>{const end=Math.max(...Object.values(active.activity_finish_days).map(x=>x.p50),1);const start=active.activity_start_days[k].p50;return <div className="gantt" key={k}><span>{k}</span><div className="bar-track"><i style={{marginLeft:start/end*100+"%",width:(v.p50-start)/end*100+"%",background:"#3977ed"}}/></div><small>{start}–{v.p50} days</small></div>})}
    <h3>Downstream delay propagation</h3><ul>{Object.entries(active.dependency_analysis.shock?.downstream_finish_delta_days??{}).map(([k,v])=><li key={k}>{k}: {v} days</li>)}</ul>
    <h3>Duration sensitivity</h3><ul>{Object.entries(active.duration_completion_pearson).map(([k,v])=><li key={k}>{k}: {v??"Fixed or insufficient variation"}</li>)}</ul>
  </Panel></>}
  </>;
}
