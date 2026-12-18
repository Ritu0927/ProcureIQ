"use client";
import {Info} from "lucide-react";
import {number, ReliabilityDimension, usd, Values} from "./data";

const titles = {completeness:"Completeness", consistency:"Consistency", linkage:"Entity linkage", freshness:"Freshness"};
const ratio = (value:number, denominator:number) => denominator ? `${(100*value/denominator).toFixed(1)}%` : "—";
export const priorityPoints = (value:unknown) => typeof value === "number" ? (100*value).toFixed(2) : "Unscored";

export function ReliabilityInfo({dimensions, count}: {dimensions:ReliabilityDimension[]; count:number}) {
  return <>
    <details className="score-info">
      <summary aria-label="How information reliability is calculated"><Info size={15}/></summary>
      <div className="score-popover">
        <p><b>Contract score</b> = sum of (dimension score × weight) ÷ sum of weights for available dimensions. Scores are rounded to six decimals.</p>
        <p>{dimensions.map(item=>`${titles[item.dimension]} ${Math.round(100*item.weight)}%`).join(" · ")}.</p>
        <p>Observed zeros count. Unavailable dimensions contribute neither points nor weight. Freshness is measured at project level and is inapplicable to signed contracts. The portfolio value is the unweighted mean of included contract scores.</p>
      </div>
    </details>
    <details className="score-details">
      <summary>Dimension breakdown</summary>
      <div className="table-scroll"><table>
        <thead><tr><th>Dimension</th><th>Coverage</th><th>Pass rate</th><th>Unavailable</th></tr></thead>
        <tbody>{dimensions.map(item=><tr key={item.dimension}><th scope="row">{titles[item.dimension]}</th>
          <td>{number(item.available)} of {number(count)} ({ratio(item.available,count)})</td>
          <td>{item.available ? `${number(item.passed)} of ${number(item.available)} (${ratio(item.passed,item.available)})` : "No applicable checks"}</td>
          <td>{number(count-item.available)}{!item.applicable ? " · not applicable" : ""}</td>
        </tr>)}</tbody>
      </table></div>
      <p>Coverage counts evaluated contracts. Pass rates use only those contracts. Completeness passes when all six required fields or checks are satisfied. Its mean share of completed checks is {ratio(dimensions[0]?.mean ?? 0,dimensions[0]?.available ? 1 : 0)}. Consistency passes when no designated consistency flag is raised.</p>
      {dimensions.some(item=>item.dimension==="linkage" && item.available>0 && item.passed===0)
        ? <p>No included contract has an independently verified notice link. This observed zero in the linkage measure accounts for most of the gap to a perfect score. It does not establish that the contracts lack real-world links.</p>
        : <p>The linkage pass rate counts independently verified notice links. An unverified or missing link counts as zero in this dimension.</p>}
    </details>
  </>;
}

export const factorTitles = {exposure:"Financial exposure",closing:"Closing urgency",concern:"Historical concern"};
type Factor = {value:number|null; weight:number; contribution:number|null};
export type Factors = Record<keyof typeof factorTitles,Factor>;

export function ReviewScope({title="How priorities and filters work"}:{title?:string}={}) {
  return <details className="score-details"><summary>{title}</summary>
    <p>A configurable review heuristic, not a probability of procurement risk. Scores average the available positive-weight inputs. A zero remains an observation. Missing inputs and zero-weight inputs do not enter the average.</p>
    <p>Exposure compares eligible published allocations among active projects in the selected cohort, or within the explicitly selected project. Dashboard region, geography, sector, subsector and project selections scope that cohort. Procurement category, method and signing dates affect the portfolio metrics only.</p>
  </details>;
}

export function ReviewBreakdown({values,showCoverage=true,technicalInputs=true}: {values:Values;showCoverage?:boolean;technicalInputs?:boolean}) {
  const factors = values.review_factors as Factors | undefined;
  if (!factors) return null;
  const available = Object.values(factors).filter(factor=>factor.value!==null).length;
  const used = Object.values(factors).filter(factor=>factor.contribution!==null).length;
  return <div className="review-breakdown">
    {showCoverage&&<small>{available} of 3 factors available{available<3 ? " · Limited evidence" : ""}</small>}
    {showCoverage&&values.closing_date_follow_up===true && <small className="score-flag">Confirm reported closing date</small>}
    <details className="score-details"><summary>Scoring breakdown</summary>
      {values.closing_date_follow_up===true && <p>The snapshot reports the project as active with a closing date of {String(values.reported_closing_date)} in the past. Confirm its status and date. This flag does not establish a delay or failure and adds no points.</p>}
      <div className="table-scroll"><table><thead><tr><th>Factor</th><th>{technicalInputs?"Normalized input":"Evidence"}</th>{technicalInputs&&<th>Weight</th>}<th>Contribution</th></tr></thead>
        <tbody>{(Object.keys(factorTitles) as (keyof Factors)[]).map(key=>{
          const factor=factors[key];
          return <tr key={key}><th scope="row">{factorTitles[key]}</th><td>{factor.value===null?"Unavailable":technicalInputs?factor.value.toFixed(4):"Available"}</td>
            {technicalInputs&&<td>{factor.weight}</td>}<td>{factor.contribution===null?"Excluded":`${priorityPoints(factor.contribution)} points`}</td></tr>;
        })}</tbody>
      </table></div>
      <p>{used} factors used. Contributions sum to the score before rounding.{technicalInputs&&` Underlying score: ${String(values.review_score ?? "Unscored")}.`}</p>
      <p>Exposure: {usd(values.eligible_reported_amount_usd)} in eligible published allocations. {factors.exposure.value!==null ? `The percentile counts ${number(Math.round(factors.exposure.value*Number(values.nonmissing_exposure_count)))} comparators at or below this amount, including ties, out of ${number(values.nonmissing_exposure_count)} with known exposure.` : "No exposure percentile is available for this project."} The scoped comparison cohort contains {number(values.cohort_size)} {values.cohort_size===1 ? "project" : "projects"}.</p>
      {technicalInputs&&<p>For active projects with a closing date today or later, closing urgency is the greater of zero or 1 − days to closing ÷ 180. Historical concern is 1 when a retrospective source passage qualifies, otherwise unavailable.</p>}
    </details>
  </div>;
}
