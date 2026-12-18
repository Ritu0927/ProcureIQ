"use client";
import {closingWindowLabels} from "./data";
import {useEffect,useRef,useState} from "react";
import {Send} from "lucide-react";
import {briefingScope,CopilotHandoff,OpenRecord,PortfolioScope,ScopeSummary} from "./context";
import {Bundle,Finding,Health,label,RequestData} from "./data";
import {GeographyCatalog,GeographyFields,readGeography} from "./geography";
import {SectorFields,readSector} from "./sectors";
import {Exports,Field,Findings,Head,Status,useData} from "./shared";
import {useWorkflow} from "./workflows";

const examples=["How many contracts were signed in Kenya?","Which projects are closing soon?",
  "Investigate project P172562","Show award benchmarks for Works contracts in 2024"];
const groupOptions=[["total","Portfolio total"],["year","Signing year"],["fiscal_year","Fiscal year"],
  ["region","Region"],["country","Country or geographic entity"],["category","Procurement category"],
  ["method","Procurement method"],["review_type","Review type"]];
const whole=new Intl.NumberFormat("en-US");
const dollar=new Intl.NumberFormat("en-US",{style:"currency",currency:"USD"});
const calendar=new Intl.DateTimeFormat("en-US",{dateStyle:"long",timeZone:"UTC"});
const signingDate=(value:unknown)=>typeof value==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(value)&&
  Number.isFinite(Date.parse(value))?calendar.format(new Date(value)):"";
function money(value:unknown) {
  if(typeof value==="string"&&/^-?\d+(?:\.\d+)?$/.test(value)) return dollar.format(value as unknown as number);
  return typeof value==="number"&&Number.isFinite(value)?dollar.format(value):null;
}
function awardAnswer(bundle:Bundle) {
  const measure=bundle.answer.answer_measure;
  const result=bundle.answer.verified_numerical_findings;
  if(bundle.answer.execution_status==="abstained"){
    return {rows:[],summary:bundle.answer.information_gaps[0]};
  }
  if(measure==="quality"){
    const reliability=result.find(item=>typeof item.values.mean_information_reliability==="number");
    if(reliability){
      const score=new Intl.NumberFormat("en-US",{style:"percent",minimumFractionDigits:1,maximumFractionDigits:1})
        .format(Number(reliability.values.mean_information_reliability));
      return {rows:[],summary:`The certified current STEP information reliability score is ${score} across ${whole.format(Number(reliability.values.contract_coverage))} contracts in this scope.`};
    }
  }
  if(measure==="projects_with_awards"||measure==="projects_approved"){
    const titles=measure==="projects_approved"?"projects had Board approval":"distinct projects had signed STEP awards";
    const key=measure==="projects_approved"?"approved_project_count":"covered_project_count";
    const rows=result.filter(item=>typeof item.values[key]==="number");
    if(rows.length===1&&bundle.answer.effective_scope?.group_by==="total")return {
      rows:[],summary:`${whole.format(Number(rows[0].values[key]))} ${titles} in this scope.`,supporting:<></>,
    };
    if(rows.length)return {rows:[],summary:`Here is the breakdown of ${measure==="projects_approved"?"projects approved by the Board":"projects with signed STEP awards"}.`,
      supporting:<ul>{rows.map(item=><li key={item.claim_id}>{String(item.values.cohort)}: {whole.format(Number(item.values[key]))}</li>)}</ul>};
  }
  const counts=result.filter(item=>typeof item.values.notice_count==="number"||typeof item.values.unique_supplier_count==="number");
  if(counts.length){
    const summary=counts.length===1&&bundle.answer.effective_scope?.group_by==="total"
      ? measure==="notices"
        ? `The public notice snapshot contains ${whole.format(Number(counts[0].values.notice_count))} published procurement notice records in this scope.`
        : `The selected STEP series contains ${whole.format(Number(counts[0].values.unique_supplier_count))} unique suppliers with valid identifiers in this scope.`
      : "Published notice records by selected group.";
    return {rows:[],summary,supporting:counts.length>1?<ul>{counts.map(item=><li key={item.claim_id}>
      {String(item.values.cohort)}: {whole.format(Number(item.values.notice_count))}</li>)}</ul>:<></>};
  }
  const rows=bundle.answer.verified_numerical_findings.filter(item=>
    item.evidence.verification_status==="replayed_scoped_query"&&typeof item.values.signed_contract_count==="number");
  const total=rows.find(item=>item.values.cohort==="All matching records");
  if(!total||rows.length!==1)return {rows};
  const {signed_contract_count:count,first_signature,last_signature,eligible_reported_amount_usd,eligible_amount_count,median_usd}=total.values;
  const first=signingDate(first_signature),last=signingDate(last_signature);
  const period=first&&last?(first===last?` on ${first}`:` between ${first} and ${last}`):"";
  const awards=money(eligible_reported_amount_usd);
  const median=money(median_usd);
  const asksFinancial=measure==="award_value";
  const financial=awards?`${awards} in eligible reported award allocations`:"";
  const subject=total.values.award_series?"available STEP award records":"available award records";
  const countAnswer=`${whole.format(count as number)} ${count===1?"contract was":"contracts were"} signed${period}`;
  if(measure==="median")return {rows,summary:median
    ? `The median eligible reported award value was ${median}${period}.`
    : "No eligible reported award value is available for this scope.",supporting:<><p>{countAnswer}.{typeof eligible_amount_count==="number"?` Eligible values were available for ${whole.format(eligible_amount_count)} contracts.`:""}</p>
      {(["min_eligible_usd","max_eligible_usd","mean_eligible_usd"] as const).map((key,index)=>{
        const amount=money(total.values[key]);
        return amount&&<p key={key}>{["Minimum","Maximum","Mean"][index]} eligible reported award value: <strong>{amount}</strong>.</p>;
      })}</>};
  return {rows,summary:asksFinancial&&financial
    ? `According to the ${subject}, the selected scope had ${financial}${period}.`
    : `According to the ${subject}, ${countAnswer}.`,
    supporting:<>{asksFinancial&&financial?<p>{countAnswer}.</p>:financial&&<p><strong>{awards}</strong> in eligible reported award allocations{typeof eligible_amount_count==="number"?` across ${whole.format(eligible_amount_count)} contracts`:""}.</p>}
      {median&&<p>Median eligible reported award value: <strong>{median}</strong>.</p>}</>};
}

function AwardCohorts({rows}:{rows:Finding[]}) {
  if(!rows.length)return null;
  const statistics=[
    ["min_eligible_usd","Minimum"],["max_eligible_usd","Maximum"],
    ["mean_eligible_usd","Mean"],["median_usd","Median"],
  ].filter(([key])=>rows.some(item=>item.values[key]!=null));
  const allocations=rows.some(item=>item.values.eligible_reported_amount_usd!=null);
  return <div className="table-scroll" role="region" aria-label="Reported award breakdown" tabIndex={0}><table>
    <thead><tr><th scope="col">Group</th><th scope="col">Signed contracts</th>
      {allocations&&<th scope="col">Eligible allocations (USD)</th>}{statistics.map(([key,title])=><th scope="col" key={key}>{title} eligible award (USD)</th>)}</tr></thead>
    <tbody>{rows.map(({claim_id,values})=><tr key={claim_id}><th scope="row">{String(values.cohort??"Unspecified")}</th>
      <td>{whole.format(values.signed_contract_count as number)}</td>
      {allocations&&<td>{money(values.eligible_reported_amount_usd)??"Unavailable"}</td>}
      {statistics.map(([key])=><td key={key}>{money(values[key])??"Unavailable"}</td>)}</tr>)}</tbody>
  </table></div>;
}

const reviewLabels:Record<string,string>={closing_soon:"Closing Soon",high_award_value:"High Award Value",
  confirm_closing_date:"Closing Date Needs Confirmation",combined:"Combined Review"};
const issueLabels:Record<string,string>={financial:"Financial allocation issues",notice_dates:"Notice date inconsistencies",
  outdated:"Outdated project records",missing:"Missing essential information"};

function workspaceAnswer(bundle:Bundle,navigate:OpenRecord) {
  const result=bundle.answer.workspace_result;
  if(result?.kind==="review"){
    const title=reviewLabels[result.objective];
    return {summary:`${title}: showing ${result.rows.length} of ${whole.format(result.total)} projects.`,
      supporting:<>{result.objective==="closing_soon"&&<p>{result.closing_window?closingWindowLabels[result.closing_window]:`Reported closing dates within ${result.horizon} days.`}</p>}
        {result.objective==="combined"&&<p>Balanced review heuristic using FY2020-onward financial exposure. It does not predict risk.</p>}
        {result.objective==="confirm_closing_date"&&<p>Confirm project status and the reported date. A past date does not establish a delay.</p>}
        <ol>{result.rows.map(row=><li key={row.project_id}>
          <button type="button" className="text-button" onClick={()=>navigate("detective",row.project_id)}>{row.project_name??row.project_id}</button>
          {result.objective==="high_award_value"?` · ${money(row.eligible_reported_amount_usd)??"Award value unavailable"} in eligible reported awards`:
            result.objective==="combined"?` · ${row.review_score==null?"Unscored":(row.review_score*100).toFixed(1)+" / 100"}`:
            ` · ${signingDate(row.reported_closing_date)||"Reported date unavailable"}`}
        </li>)}</ol><button type="button" className="text-button" onClick={()=>navigate("attention")}>Open Management Review</button></>};
  }
  if(result?.kind==="quality")return {
    summary:result.issue?issueLabels[result.issue]+": distinct affected records in the selected scope.":"Record checks by record type.",
    supporting:<>{result.cards.length?<ul>{result.cards.map(row=><li key={row.issue+row.entity_type}>
      {issueLabels[row.issue]} · {row.entity_type} records: {whole.format(row.records)}</li>)}</ul>:<p>No issues match the selected scope.</p>}
      {result.financial_sources.length>0&&<p>{result.financial_sources.map(row=>
        `${row.dataset==="DS04691"?"Historical STEP":"Current STEP"}: ${whole.format(row.records)} holdouts`).join(" · ")}</p>}</>,
  };
  if(result?.kind==="comparison")return {
    summary:`${label(result.metric)}: ${result.activity_needs_confirmation?
      "Confirm that both plan rows refer to the same activity before interpreting a change.":result.left.ambiguous||result.right.ambiguous?
      "The source passages have multiple ratings. Confirm the period and column in the original documents.":
      "Review both reported values in their original context."}`,
    supporting:<ul>{(["left","right"] as const).map((key,index)=><li key={key}>{index===0?"Earlier":"Later"} · {signingDate(result[key].date?.slice(0,10))||"Date unavailable"}:
      {" "}{result[key].ambiguous?"Multiple ratings":result[key].value??"See source passage"}</li>)}</ul>,
  };
  if(result?.kind==="history")return {
    summary:bundle.answer.executive_summary,
    supporting:<>{result.rows.length?<ul>{result.rows.map((row,index)=><li key={index}>
      {row.type} · {row.project_id??"Project unavailable"} · {label(row.decision)}
      {row.date&&` · ${signingDate(row.date.slice(0,10))}`}{row.note&&<p>{row.note}</p>}
    </li>)}</ul>:<p>No recorded decisions were returned.</p>}
      <button type="button" className="text-button" onClick={()=>navigate("registry")}>Open Review History</button></>,
  };
  const simulation=bundle.answer.supporting_evidence.find(item=>item.evidence.evidence_type==="simulation");
  if(simulation){
    const scenarios=simulation.values.results as Record<string,{completion_days:Record<string,number>;probability_exceeding_deadline:number;
      dependency_analysis?:{shock?:{added_days:number;completion_delta_days:number;downstream_finish_delta_days:Record<string,number>}}}>;
    const baseline=scenarios?.baseline?.completion_days.p50, proposed=scenarios?.mitigation?.completion_days.p50;
    const difference=baseline!=null&&proposed!=null?(baseline-proposed).toFixed(3):null;
    if(scenarios)return {summary:"These completion estimates use the submitted hypothetical schedule."+(
        difference==null?"":` The current-plan median minus the proposed-mitigation median is ${difference} days.`),
      supporting:<ul>{Object.entries(scenarios).map(([key,value])=><li key={key}>
        <strong>{key==="baseline"?"Current plan":key==="mitigation"?"Proposed mitigation":key}</strong>
        {" · "}Median {value.completion_days.p50} days · P80 {value.completion_days.p80} days · P90 {value.completion_days.p90} days · Simulated deadline exceedance {(value.probability_exceeding_deadline*100).toFixed(2)}%
        {value.dependency_analysis?.shock&&<p>Separate delay experiment: {value.dependency_analysis.shock.added_days} days added.
          {" "}Completion shifted {value.dependency_analysis.shock.completion_delta_days} days.
          {" "}{Object.entries(value.dependency_analysis.shock.downstream_finish_delta_days).map(([name,days])=>`${name}: ${days} days`).join(" · ")}</p>}
      </li>)}</ul>};
  }
  return null;
}

export function Copilot({health,onFeedback,initial,initialContract,navigate,onOpenEvidence,portfolioScope,handoff}:{
  portfolioScope:PortfolioScope;handoff:CopilotHandoff|null;health:Health|null;onFeedback:(finding:Finding)=>void;
  initial:string;initialContract:string;navigate:OpenRecord;onOpenEvidence:(finding:Finding)=>void;
}) {
  const work=useWorkflow("copilot");
  const [question,setQuestion]=useState(handoff?.question??"");
  const [context,setContext]=useState(handoff);
  const [reviewToken,setReviewToken]=useState("");
  const [project,setProject]=useState(initial||portfolioScope.project_id||"");
  const [synopsisChoice,setGenerate]=useState<boolean>();
  const generate=synopsisChoice??(health?.generation==="Ollama configured");
  const [clearedProject,setClearedProject]=useState(false);
  const [usePortfolio,setUsePortfolio]=useState(true);
  const [history,setHistory]=useState<{answer:Bundle;scope:RequestData;requestedSynopsis:boolean}[]>([]);
  const composer=useRef<HTMLTextAreaElement>(null);
  const latest=useRef<HTMLElement>(null);
  const inherited=usePortfolio?portfolioScope:{};
  const geography=useData<GeographyCatalog>("geography");
  const catalog=geography.data;
  const contract=project&&project===initial?initialContract||undefined:undefined;
  const privateHistory=context?.workspace.kind==="history";
  const generationAvailable=health?.generation.endsWith(" configured")??false;
  const portfolioContext={...briefingScope(inherited),project_id:undefined};
  const hasInheritedFilters=Object.entries(inherited).some(([key,value])=>key!=="project_id"&&Boolean(value));
  useEffect(()=>{if(handoff){setContext(handoff);setQuestion(handoff.question);setReviewToken("");}},[handoff]);
  useEffect(()=>setProject(initial||(!clearedProject?portfolioScope.project_id:"")||""),[initial,portfolioScope.project_id,clearedProject]);
  useEffect(()=>{if(history.length)latest.current?.scrollIntoView({block:"start"});},[history.length]);
  return <div className="copilot"><Head title="Procurement Copilot" description="Ask a question about public procurement records or project evidence."/>
    <form className="panel copilot-composer" onSubmit={async event=>{
      event.preventDefault();
      if(work.loading||!question.trim()||!catalog)return;
      const form=new FormData(event.currentTarget);
      const seedScope:RequestData={...briefingScope(inherited),question:question.trim(),project_id:project||undefined,
        contract_id:contract,...readGeography(form),...readSector(form),
        fiscal_year:form.get("fiscal_year")?Number(form.get("fiscal_year")):undefined,
        start:String(form.get("start")||"")||undefined,end:String(form.get("end")||"")||undefined,
        group_by:String(form.get("group_by")||"total")};
      const supportedPrior=["contracts","award_value","median","notices","suppliers","projects_approved","projects_with_awards"];
      const previous=[...history].reverse().find(turn=>turn.answer.answer.execution_status==="answered"&&
        supportedPrior.includes(turn.answer.answer.answer_measure??""))?.answer.answer;
      const prior=previous?.answer_measure&&supportedPrior.includes(previous.answer_measure)&&previous.effective_scope?.group_by==="total"
        ? Object.fromEntries(Object.entries(previous.effective_scope).filter(([key])=>!["metric","group_by","contract_id"].includes(key)))
        : undefined;
      const scope:RequestData=context
        ? {...(context.workspace.kind==="review"?seedScope:{question:question.trim()}),
           project_id:context.project||(context.workspace.kind==="review"?project||undefined:undefined),
           contract_id:context.contract||undefined,as_of:context.asOf,workspace:context.workspace,package:context.package,simulation:context.simulation}
        : {...seedScope,prior_scope:prior?{...prior,measure:previous?.answer_measure}:undefined};
      if(!context&&project!==initial&&(project||initial))navigate("copilot",project);
      const requestedSynopsis=generate&&generationAvailable&&!privateHistory;
      const result=await work.run(scope,requestedSynopsis,privateHistory?reviewToken:undefined);
      if(result){setHistory(previous=>[...previous,{answer:result,scope,requestedSynopsis}]);setQuestion("");}
    }}>
      <Field label="Question"><textarea ref={composer} rows={2} value={question} required maxLength={2000}
        onChange={event=>setQuestion(event.target.value)} placeholder="What would you like to know?"/></Field>
      <div className="copilot-compose-actions">
        <p className="meta">Short follow-ups can reuse the previous verified analytical scope.</p>
        <button className="primary" disabled={work.loading||!catalog||!question.trim()||(privateHistory&&!health?.local_review&&!reviewToken)}><Send size={16}/>Ask Copilot</button>
      </div>
      <div className="copilot-context">
        {context&&<span className="tag">{context.label}</span>}
        {context&&<button type="button" className="text-button" disabled={work.loading} onClick={()=>{setContext(null);setReviewToken("");if(privateHistory)setHistory([]);}}>Clear workspace context</button>}
        {history.length>0&&<button type="button" className="text-button" disabled={work.loading} onClick={()=>{
          setHistory([]);setContext(null);setReviewToken("");setQuestion("");composer.current?.focus();
        }}>New conversation</button>}
        <span className="tag">Project: {project||"All projects"}</span>
        {contract&&<span className="tag">Contract: {contract} · investigation only</span>}
        {project&&<button type="button" className="text-button" onClick={()=>{setClearedProject(true);
          setProject("");
          setContext(null);
          setReviewToken("");
          setHistory([]);
          navigate("copilot","");}}>Clear project context</button>}
      </div>
      {hasInheritedFilters&&usePortfolio&&<ScopeSummary scope={portfolioContext} title="Portfolio context" empty="All STEP awards"/>}
      {!usePortfolio&&<p className="meta">Portfolio filters are cleared for Copilot.</p>}
      <details className="technical-details copilot-filters"><summary>Filters</summary>
        <p className="meta">Award filters apply to analytical questions. Document evidence follows the project scope where applicable.</p>
        <div className="copilot-filter-grid" key={JSON.stringify(inherited)}>
          <Field label="Project ID"><input placeholder="Optional" value={project} pattern="P[0-9]{6}" onChange={event=>setProject(event.target.value.toUpperCase())}/></Field>
          <Field label="Group awards by"><select name="group_by">{groupOptions.map(([key,value])=><option key={key} value={key}>{value}</option>)}</select></Field>
          <GeographyFields catalog={catalog} initialRegion={inherited.region} initialCountry={inherited.country} renderAdvanced={scopePicker=>
            <details className="technical-details copilot-advanced"><summary>Advanced Filters</summary>
              <div className="copilot-filter-grid">
                <Field label="Fiscal year"><select key={Boolean(catalog)?"ready":"loading"} name="fiscal_year" defaultValue={inherited.fiscal_year??""}>
                  <option value="">All fiscal years</option>
                  {catalog?.fiscal_years.map(year=><option key={year} value={year}>FY{year}</option>)}
                </select></Field>
                <Field label="Signing date from"><input type="date" name="start" defaultValue={inherited.start??""}/></Field>
                <Field label="Signing date to"><input type="date" name="end" defaultValue={inherited.end??""}/></Field>
                {scopePicker}
              </div>
            </details>
          }><SectorFields initialSector={inherited.sector} initialSubsector={inherited.subsector}/></GeographyFields>
        </div>
        <div className="actions"><button type="button" className="secondary" onClick={()=>{
          setUsePortfolio(!usePortfolio);
        }}>{usePortfolio?"Clear inherited filters":"Restore portfolio filters"}</button>
          {generationAvailable&&<label><input type="checkbox" checked={generate} onChange={event=>setGenerate(event.target.checked)}/> Generate evidence synopsis</label>}
        </div>
      </details>
      {privateHistory&&!health?.local_review&&<Field label="Local review token">
        <input type="password" autoComplete="off" value={reviewToken} onChange={event=>setReviewToken(event.target.value)}/>
      </Field>}
      <Status error={geography.error||work.error}/>
      {work.loading&&<p role="status" className="meta">Checking public records and evidence…</p>}
      {!history.length&&!context&&<div className="chips">{examples.map(example=><button className="secondary" type="button" key={example}
        onClick={()=>{setQuestion(example);composer.current?.focus();}}>{example}</button>)}</div>}
    </form>
    <div className="copilot-thread" aria-label="Questions and answers">
      {history.map((turn,index)=>{
        const award=awardAnswer(turn.answer);
        const workspace=workspaceAnswer(turn.answer,navigate);
        const grouped=award.rows.length>0&&!award.summary;
        return <article className="copilot-turn" key={index} ref={index===history.length-1?latest:undefined}>
          <h2>{turn.scope.question}</h2>
          <div className="panel copilot-reply">
            <Findings bundle={turn.answer} onFeedback={onFeedback} onOpenEvidence={onOpenEvidence} conversation={{
              summary:workspace?.summary??award.summary??(grouped?"Here is the signed-award breakdown for the selected scope. Groups are limited to those returned by the query.":undefined),
              supporting:workspace?.supporting??(grouped?<AwardCohorts rows={award.rows}/>:award.supporting),
              scope:turn.scope,context:<>
                {turn.answer.answer.execution_status==="abstained"&&/review history|recorded decisions/i.test(turn.scope.question)&&
                  <button type="button" className="text-button" onClick={()=>navigate("registry")}>Open Review History</button>}
                {turn.answer.answer.effective_scope&&<ScopeSummary scope={turn.answer.answer.effective_scope} title="Effective scope"/>}
                {turn.requestedSynopsis&&!turn.answer.generation.paragraphs.length&&turn.answer.answer.execution_status==="answered"&&
                  !turn.answer.generation.status.includes("textual evidence unavailable")&&
                  <p className="meta">A generated synopsis was unavailable. The checked findings are shown below.</p>}
              </>,
            }}/>
            {!["history","review","quality"].includes(turn.answer.answer.workspace_result?.kind??"")&&<details className="technical-details"><summary>Export answer</summary><Exports kind="copilot" request={turn.scope}/></details>}
            {index===history.length-1&&<button type="button" className="text-button" onClick={()=>composer.current?.focus()}>Ask another question</button>}
          </div>
        </article>;
      })}
    </div>
  </div>;
}
