"use client";
import {useEffect,useState} from "react";
import {FilterPicker} from "./filter-picker";
import {CopilotHandoff,OpenRecord,PortfolioScope,rankingScope,ScopeSummary} from "./context";
import {api,Answer,ClosingWindow,closingWindowLabels,Finding,query,save,usd,Values} from "./data";
import {Factors,ReviewBreakdown,ReviewScope} from "./scoring";
import {Evidence,Field,Head,Panel,Status} from "./shared";

const objectives={
  closing_soon:"Closing soon",
  high_award_value:"High award value",
  confirm_closing_date:"Closing date needs confirmation",
  combined:"Combined review",
} as const;
type Objective=keyof typeof objectives;
type ReviewRow=Values&{project_id:string;project_name?:string;country?:string;days_to_close?:number|null;usable_closing_date?:boolean;
  reported_closing_date?:string;record_update_date?:string;update_age_days?:number|null;source_url?:string};
type ReviewResult={summary:{closing_soon:number;confirm_closing_date:number;unusable_dates:number;active_projects:number};
  rows:ReviewRow[];total:number;as_of:string;horizon:number;answer?:Answer;award_sources:{dataset:string;source_url:string}[]};
const calendar=new Intl.DateTimeFormat("en-US",{dateStyle:"medium",timeZone:"UTC"});
const dateLabel=(value:string|undefined)=>value&&Number.isFinite(Date.parse(value))?calendar.format(new Date(value)):"Unavailable";
const descriptions:Record<Objective,string>={
  closing_soon:"Active projects with a usable reported closing date, nearest date first.",
  high_award_value:"Active projects ordered by eligible reported award allocations from combined FY2017-onward STEP. Financial holdouts remain excluded. Published values describe awards, with expenditure and outstanding liabilities outside this view.",
  confirm_closing_date:"Projects reported active after their published closing date. Confirm the status and date. A past date alone establishes neither procurement delay nor failure.",
  combined:"Balanced heuristic using certified FY2020-onward exposure, applicable closing urgency and qualifying historical concerns. It does not predict procurement risk.",
};
const suggestions:Record<Objective,string>={
  closing_soon:"Confirm remaining procurement milestones and responsibilities before closing.",
  high_award_value:"Review package status and confirm which awards need management follow-up.",
  confirm_closing_date:"Confirm the reported closing date and project status with the project team.",
  combined:"Check remaining milestones and open procurement items with the project team.",
};

function combinedReason(row:ReviewRow){
  const factors=row.review_factors as Factors|undefined;
  const names={exposure:"award exposure",closing:"closing urgency",concern:"documented concerns"} as const;
  const available=(Object.keys(names) as (keyof Factors)[]).filter(key=>factors?.[key]?.value!=null);
  const contributing=available.filter(key=>(factors?.[key]?.contribution??0)>0);
  const reason=available.length===1?`One factor only: ${names[available[0]]}.`:
    contributing.length?`Contributing factors: ${contributing.map(key=>names[key]).join(", ")}.`:
    available.length?"Available factors contributed zero points.":"Scoring evidence is unavailable.";
  return `${reason} ${available.length} of 3 factors available.`;
}

export function Attention({scope,navigate,onOpenEvidence,onAsk}:{
  scope:PortfolioScope;onAsk:(context:CopilotHandoff)=>void;navigate:OpenRecord;onOpenEvidence:(finding:Finding)=>void;
}) {
  const effective=rankingScope(scope);
  const [asOf]=useState(()=>new Date().toISOString());
  const [objective,setObjective]=useState<Objective>("closing_soon");
  const [selectedWindow,setWindow]=useState<ClosingWindow>("next_30");
  const closingWindow=objective==="closing_soon"?selectedWindow:undefined;
  const [loaded,setLoaded]=useState<{path:string;data?:ReviewResult;error?:string}>();
  const [exportError,setExportError]=useState("");
  const params=query({...effective,objective,closing_window:closingWindow,as_of:asOf});
  const path="management-review?"+params;
  const current=loaded?.path===path?loaded:undefined;
  const result=current?.data;
  const combined=objective==="combined";
  const showTime=objective==="closing_soon"||objective==="confirm_closing_date";
  const showAwards=objective==="high_award_value"||combined;

  useEffect(()=>{
    const controller=new AbortController();
    api<ReviewResult>(path,{signal:controller.signal}).then(data=>{
      if(!controller.signal.aborted)setLoaded({path,data});
    }).catch((error:Error)=>{
      if(!controller.signal.aborted)setLoaded({path,error:error.message});
    });
    return ()=>controller.abort();
  },[path]);

  async function exportQueue(format:"csv"|"md"){
    setExportError("");
    try {
      const response=await fetch("/api/"+path+"&format="+format);
      if(!response.ok)throw Error("The review export could not be generated.");
      save(await response.blob(),"management-review."+format);
    }catch(error){setExportError((error as Error).message);}
  }

  return <div className="management-review">
    <Head title="Management Review" description="Find projects that need follow-up using reported closing dates, eligible awards and published evidence."/>
    <Panel title="Top 10 Projects for Review">
      <ScopeSummary scope={effective} title="Review scope" empty="Active projects in all reporting regions"/>
      <div className="review-focus">
        <FilterPicker name="review_objective" label="Review Focus" value={objective}
          options={Object.entries(objectives).map(([key,name])=>({key,name,group:"Review objectives"}))}
          allowClear={false} onChange={value=>{setObjective(value as Objective);setExportError("");}}/>
        {objective==="closing_soon"&&<Field label="Closing window"><select aria-label="Closing window" value={selectedWindow} onChange={e=>{setWindow(e.target.value as ClosingWindow);setExportError("");}}>
          {Object.entries(closingWindowLabels).map(([value,name])=><option key={value} value={value}>{name}</option>)}
        </select></Field>}
      </div>
      <p>{descriptions[objective]}</p>
      <p className="meta">Scope uses the portfolio region, country, sector, subsector and project. Category, method, fiscal year, review type and signing dates apply to portfolio awards only.</p>
      {result&&<dl className="review-close-summary">
        <div><dt>{closingWindow?"Closing in selected window":"Closing soon"}</dt><dd>{result.summary.closing_soon.toLocaleString("en-US")}</dd>
          <small>{closingWindow?closingWindowLabels[closingWindow]:`Reported dates from today through ${result.horizon} days`}</small></div>
        <div><dt>Closing date needs confirmation</dt><dd>{result.summary.confirm_closing_date.toLocaleString("en-US")}</dd><small>Reported active with a past closing date</small></div>
        <div><dt>Without usable closing dates</dt><dd>{result.summary.unusable_dates.toLocaleString("en-US")}</dd><small>Missing, unparseable or before loan effectiveness</small></div>
      </dl>}
      {result&&<p className="meta">Active-project summary as of {dateLabel(result.as_of)} · {result.summary.active_projects.toLocaleString("en-US")} projects in scope.</p>}
      {objective==="high_award_value"&&result?.award_sources.map(source=><p className="meta" key={source.dataset}><a href={source.source_url} target="_blank" rel="noreferrer">{source.dataset} award source</a></p>)}
      {combined&&<ReviewScope title="How rankings work"/>}
      {result&&<button type="button" className="secondary" onClick={()=>onAsk({
        label:objectives[objective],asOf:result.as_of,question:"Explain the selected Management Review queue.",
        workspace:{kind:"review",objective,closing_window:closingWindow},
      })}>Ask Copilot about this queue</button>}
      <Status loading={!current} error={current?.error}/>
      {result&&(closingWindow||result.rows.length>0)&&<p className="meta">Showing {result.rows.length} of {result.total.toLocaleString("en-US")} projects.</p>}
      {result&&result.rows.length===0&&<p className="empty">{closingWindow?
        "No active projects have a usable closing date in this window and portfolio scope.":
        "No projects meet this review objective in the selected scope."}</p>}
      {result&&result.rows.length>0&&<>
        <div className="table-scroll review-table-scroll" role="region" aria-label="Ranked projects" tabIndex={0}>
          <table className="review-table" role="table"><thead role="rowgroup"><tr role="row">
            <th scope="col">Project</th><th scope="col">Country / geographic entity</th><th scope="col">Reported closing date</th>
            {showTime&&<th scope="col">{objective==="closing_soon"?"Days remaining":"Days since closing date"}</th>}
            {showAwards&&<th scope="col">Eligible reported award value</th>}{combined&&<th scope="col">Priority / 100</th>}
            <th scope="col">Why review</th><th scope="col">Suggested follow-up</th>
          </tr></thead><tbody role="rowgroup">
            {result.rows.map((row,index)=>{
              const evidence=result.answer?.proposed_actions.filter(item=>item.evidence.project_id===row.project_id)??[];
              const dateFlag=row.days_to_close!=null&&row.days_to_close<0;
              const timeColumn=objective==="closing_soon"?"Days remaining":"Days since closing date";
              return <tr key={row.project_id} role="row">
                <th scope="row" role="rowheader"><strong>{row.project_name??row.project_id}</strong><small>#{index+1} · {row.project_id}</small>
                  <button type="button" className="text-button" aria-label={`Open Project Investigation for ${row.project_id}`}
                    onClick={()=>navigate("detective",row.project_id)}>Open Project Investigation</button></th>
                <td role="cell"><span className="review-mobile-label" aria-hidden="true">Country / geographic entity</span>{row.country??"Unavailable"}</td>
                <td role="cell"><span className="review-mobile-label" aria-hidden="true">Reported closing date</span>
                  {row.usable_closing_date===false?"Unavailable for review":dateLabel(row.reported_closing_date)}
                  {dateFlag&&<small className="score-flag">Confirm status and date</small>}
                  {objective==="confirm_closing_date"&&<small>Last record update: {dateLabel(row.record_update_date)}{typeof row.update_age_days==="number"?` (${row.update_age_days} days ago)`:""}</small>}</td>
                {showTime&&<td role="cell"><span className="review-mobile-label" aria-hidden="true">{timeColumn}</span>{row.days_to_close==null?"Unavailable":Math.abs(row.days_to_close)}</td>}
                {showAwards&&<td role="cell"><span className="review-mobile-label" aria-hidden="true">Eligible reported award value</span>
                  {row.eligible_reported_amount_usd==null?"Unavailable":usd(row.eligible_reported_amount_usd)}</td>}
                {combined&&<td role="cell"><span className="review-mobile-label" aria-hidden="true">Priority / 100</span>
                  <strong>{typeof row.review_score==="number"?(row.review_score*100).toFixed(1):"Unscored"}</strong></td>}
                <td role="cell" className="review-row-context"><span className="review-mobile-label" aria-hidden="true">Why review</span>{combined?combinedReason(row):
                  objective==="closing_soon"?"Reported closing date is in the selected window.":objective==="high_award_value"?"Among the highest eligible reported award values in scope.":"Reported active with a past closing date."}</td>
                <td role="cell" className="review-row-context"><span className="review-mobile-label" aria-hidden="true">Suggested follow-up</span>{dateFlag?suggestions.confirm_closing_date:suggestions[objective]}
                  <details className="score-details"><summary>Project details</summary>
                    {row.source_url&&<a href={row.source_url} target="_blank" rel="noreferrer">Projects &amp; Operations source</a>}
                    {combined&&<><p>Information reliability: {typeof row.information_reliability==="number"?`${(100*row.information_reliability).toFixed(1)}%`:"Unavailable"}</p>
                      <ReviewBreakdown values={row} showCoverage={false} technicalInputs={false}/>
                      <details className="score-details"><summary>Supporting evidence</summary>{evidence.map(item=><Evidence key={item.claim_id} item={item} compact hideRecordDetails onOpenEvidence={onOpenEvidence}/>)}</details></>}
                  </details></td>
              </tr>;
            })}
          </tbody></table>
        </div>
        <details className="score-details"><summary>Export review queue</summary><div className="actions">
          <button type="button" className="secondary" onClick={()=>void exportQueue("csv")}>Export review queue CSV</button>
          <button type="button" className="secondary" onClick={()=>void exportQueue("md")}>Export review queue Markdown</button>
          <button type="button" className="secondary" onClick={()=>window.print()}>Print</button>
        </div></details>
        <Status error={exportError}/>
      </>}
    </Panel>
  </div>;
}
