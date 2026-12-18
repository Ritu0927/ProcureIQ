"""Evidence-backed advisory package checklist with a conservative time boundary."""
import argparse
from collections import defaultdict
from pathlib import Path
import json
import re

import duckdb

from procureiq.documents.ingest import write_json
from procureiq.documents.workbench import cited_excerpt, dicts, reviewed
from procureiq.geography import INPUTS

CHECKS={
 "capacity":"Confirm who owns bid evaluation and whether the team has adequate procurement capacity.",
 "market_constraint":"Document market sounding and justify the packaging and qualification assumptions.",
 "implementation_bottleneck":"Review expected approval handoffs and set a check-in date for unresolved dependencies.",
 "reported_delay_cause":"Test the reported explanation against this package's governance and approval workflow.",
 "mitigation":"Assign an owner, a monitoring trigger and evidence needed to assess the mitigation.",
 "lesson":"Identify which conditions make this lesson applicable and confirm them with the implementing team.",
 "specification_readiness":"Verify design, specifications and technical review sign-off before scheduling the tender.",
 "contract_management":"Plan supervision capacity, inspection milestones and escalation paths.",
 "planning_problem":"Cross-check the plan against approval lead times and readiness dependencies.",
 "anticipated_risk":"Record the risk assumption and identify evidence that could invalidate it.",
}


CHECK_PURPOSES = {
    "capacity": "An evaluation team with clear responsibilities can identify staffing gaps before bids arrive.",
    "market_constraint": "Market evidence helps test whether packaging and qualifications are practical for potential bidders.",
    "implementation_bottleneck": "Clear approval owners and review dates make unresolved dependencies visible before they hold up the package.",
    "reported_delay_cause": "A reported delay in another project helps identify which local approvals and responsibilities are worth checking.",
    "mitigation": "An owner and monitoring trigger make it possible to tell whether the proposed action is being used.",
    "lesson": "A historical lesson transfers only if the conditions that made it relevant also apply to this package.",
    "specification_readiness": "Early design and specification sign-off helps identify unresolved technical requirements before tender.",
    "contract_management": "Agreed supervision and escalation arrangements help the team respond to delivery issues.",
    "planning_problem": "Checking readiness and approval lead times makes the planned tender dates easier to assess.",
    "anticipated_risk": "Evidence against an assumption helps the team decide whether the risk needs action.",
}


# Frozen observations also tag equipment specifications as "capacity".
# Staffing advice needs evidence about people or institutional capability.
STAFF_CAPACITY = re.compile(
    r"\b(?:staffing|qualified personnel|procurement (?:staff|expertise|specialists?)|"
    r"(?:institutional|organizational|administrative|procurement|technical staff|human resource) capacity|"
    r"capacity (?:to (?:conduct|manage|implement|carry out|handle) procurement|"
    r"of (?:the )?(?:procurement team|implementing agenc(?:y|ies)|staff)))\b",
    re.I,
)


def terms(text):
    return set(re.findall(r"[^\W_]{4,}", (text or "").casefold()))


def checklist(store, baseline, package):
    required={"description","category","sector","stage","institution","market_context","cutoff"}
    if not required<=set(package) or not isinstance(package["description"],str) or not package["description"].strip():
        raise ValueError("Package description, decision cutoff and context keys are required")
    with duckdb.connect(str(store),read_only=True) as db, duckdb.connect(str(baseline),read_only=True) as wb:
        checked={row["observation_id"] for row in reviewed(db,package["cutoff"])}
        portfolio=defaultdict(set)
        categories=defaultdict(set)
        for project,sector in wb.execute("""SELECT p.project_id,p.sector
             FROM silver.project_sectors p JOIN bronze.sources s USING(source_id)
             WHERE s.retrieval_at <= ?::TIMESTAMPTZ""",[package["cutoff"]]).fetchall():
            portfolio[project].add(sector)
        for project,category in wb.execute("""SELECT DISTINCT c.project_id,c.category
            FROM silver.contracts c WHERE c.known_at<=?::TIMESTAMPTZ
             AND c.signing_date<=timezone('UTC',?::TIMESTAMPTZ)::DATE""",
             [package["cutoff"]]*2).fetchall():
            categories[project].add(category)
        rows=dicts(db,"""SELECT o.*,p.country,p.region FROM evidence_as_of(?) o JOIN projects p USING(project_id)
          JOIN edges e ON e.unit_id=o.unit_id AND e.to_id=o.id AND e.predicate='EVIDENCE_SUPPORTS_OBSERVATION'""",
          [package["cutoff"]])
        evidence=[]
        for row in rows:
            if row["category"] not in CHECKS or not row["page"]:
                continue
            excerpt = cited_excerpt(row["passage"])
            if row["category"] == "capacity" and not STAFF_CAPACITY.search(" ".join(excerpt.split())):
                continue
            text=terms(excerpt)
            signals={"description_overlap":len(terms(package["description"])&text)/max(1,len(terms(package["description"]))),
                     "stage_match":package["stage"]==row["procurement_stage"],
                     "sector_match":any(terms(package["sector"])&terms(x) for x in portfolio[row["project_id"]]),
                     "category_observed_at_project":package["category"].casefold() in categories[row["project_id"]],
                     "institution_overlap":bool(terms(package["institution"])&text),
                     "market_overlap":bool(terms(package["market_context"])&text),
                     "region_match":bool(package.get("region")) and package["region"].casefold()==row["region"].casefold(),
                     "source_checked":row["id"] in checked}
            if not signals["description_overlap"] and not signals["source_checked"]:
                continue
            score=sum(signals.values())
            evidence.append((score,row,signals))
        evidence.sort(key=lambda item:(-item[0],item[1]["id"]))
        picked=[]
        used=set()
        for score,row,signals in evidence:
            if row["category"] in used:
                continue
            used.add(row["category"])
            source_country=row["country"]
            package_country=INPUTS.get((package.get("country") or "").strip().casefold())
            source_geography=INPUTS.get((source_country or "").strip().casefold())
            countries=all((key or "").startswith("country:") for key in (source_geography,package_country))
            country_match=source_geography==package_country if countries else None
            picked.append({"check":CHECKS[row["category"]],"why":CHECK_PURPOSES[row["category"]],
                           "source_country":source_country,"country_match":country_match,"classification":"historical advisory",
                           "evidence_scope":row["evidence_scope"],"reporting_purpose":row["reporting_purpose"],
                           "source_status":"source-passage checked" if signals["source_checked"] else "unreviewed candidate",
                           "comparison_signals":signals,"heuristic_score":score,
                           "historical_project":row["project_id"],"evidence":row["passage"],
                           "citation":f"{row['download_url']}#page={row['page']}"})
            if len(picked)==5:
                break
        policy=dicts(db,"""SELECT title,source_url,edition FROM catalog WHERE kind='POLICY'
            AND try_cast(retrieved_at AS TIMESTAMPTZ)<=?::TIMESTAMPTZ AND parse_status IN ('success','partial')""",
            [package["cutoff"]])
        return {"input":package,"advisory_checklist":picked,"policy_reference_documents":policy,
                "mandatory_requirements_status":"Applicability requires the package's governing instrument and edition",
                "confidence":"Exploratory relevance scores. Procurement specialist review required."}


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    for key in ("store","baseline","package","output"):
        cli.add_argument(key,type=Path)
    args=cli.parse_args()
    write_json(args.output,checklist(args.store,args.baseline,json.loads(args.package.read_text())))
