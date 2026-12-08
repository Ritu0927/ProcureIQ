"""Evidence-backed advisory package checklist with a conservative time boundary."""
import argparse
from collections import defaultdict
from pathlib import Path
import json
import re

import duckdb

from procureiq.documents.ingest import write_json
from procureiq.documents.workbench import dicts, reviewed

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
            text=terms(row["passage"])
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
            picked.append({"check":CHECKS[row["category"]],"classification":"historical advisory",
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
