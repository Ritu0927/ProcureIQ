"""Transparent portfolio triage and information requests from approved public views."""
import duckdb
import numpy as np

from procureiq.copilot.evidence import dataset, structured_finding
from procureiq.documents.workbench import dicts, reviewed
from procureiq.intelligence.evidence import cited
from procureiq.intelligence.followups import groups
from procureiq.geography import predicate
from procureiq.sectors import predicate as sector_predicate


def weighted(features, weights):
    terms=[(features[key],value) for key,value in weights.items() if features[key] is not None and value>0]
    if not terms:
        return None
    return round(sum(score*weight for score,weight in terms)/sum(weight for _,weight in terms),4)


def review_breakdown(features, weights):
    """Explain the existing weighted score in points before final rounding."""
    total_weight = sum(weights[key] for key, value in features.items() if value is not None and weights[key] > 0)
    return {
        key: {"value": value, "weight": weights[key],
              "contribution": value * weights[key] / total_weight
              if total_weight and value is not None and weights[key] > 0 else None}
        for key, value in features.items()
    }


def attention(tools, request):
    public_source=dataset(tools.warehouse,"projects",request.as_of)
    if not public_source:
        return []
    with duckdb.connect(str(tools.warehouse),read_only=True) as db:
        # Cohort counts and allocations are already reconciled to one row per project.
        if not tools.snapshot_available(db,request):
            return []
        geographic_filter, geographic_parameters = predicate("p.country_key", request.country_key)
        sector_filter, sector_params = sector_predicate(db, "p.project_id", request.sector, request.subsector)
        rows=dicts(db,f"""SELECT p.project_id,p.project_name,p.status,p.reported_closing_date,p.source_row,
                         p.record_update_date,g.eligible_reported_amount_usd,q.completeness,
                         q.overall_information_reliability
                  FROM silver.projects p JOIN gold.project_procurement_profiles g USING(project_id)
                  JOIN quality.information_reliability q ON q.entity_type='project' AND q.entity_id=p.project_id
                  WHERE p.known_at<=? AND (? IS NULL OR p.region=lower(?))
                    AND {geographic_filter} AND {sector_filter}
                    AND ((? IS NULL AND lower(p.status)='active') OR p.project_id=?)
                  ORDER BY p.project_id""",[request.as_of,request.region,request.region,*geographic_parameters,*sector_params,request.project_id,request.project_id])
    nonnull=np.sort(np.asarray([float(r["eligible_reported_amount_usd"]) for r in rows if r["eligible_reported_amount_usd"] is not None]))
    weights=request.weights.model_dump()
    award_source=dataset(tools.warehouse,"awards",request.as_of)
    with duckdb.connect(str(tools.documents),read_only=True) as docs:
        checked={}
        for r in reviewed(docs,request.as_of.isoformat()):
            if r["role"]=="retrospective":
                checked.setdefault(r["project_id"],r)
        concern_count=sum(row["project_id"] in checked for row in rows)
        for row in rows:
            amount=row["eligible_reported_amount_usd"]
            days=(row["reported_closing_date"]-request.as_of.date()).days if row["reported_closing_date"] else None
            # A past snapshot closing date needs confirmation before an urgency score is assigned.
            closing=max(0,1-days/180) if days is not None and days>=0 and row["status"].lower()=="active" else None
            features={"exposure":float(np.searchsorted(nonnull,float(amount),side="right")/len(nonnull)) if amount is not None else None,
                      "closing":closing,"concern":1.0 if row["project_id"] in checked else None}
            row.update({"review_score":weighted(features,weights),"exposure_percentile":features["exposure"],
                        "review_factors":review_breakdown(features,weights),
                        "closing_date_follow_up":days is not None and days < 0 and row["status"].lower()=="active",
                        "intervention_urgency":closing,"documented_historical_concern":features["concern"],
                        "information_reliability":row["overall_information_reliability"],
                        "sensitivity_without_exposure":weighted(features,{**weights,"exposure":0}),
                        "weights":weights,"cohort_size":len(rows),"nonmissing_exposure_count":len(nonnull),
                        "cohort_documented_concern_count":concern_count,
                        "missing_scoring_inputs":[key for key,val in features.items() if val is None],
                        "record_age_days":(request.as_of.date()-row["record_update_date"]).days if row["record_update_date"] else None,
                        "follow_up":"Confirm the latest closing date, planned milestones, and unresolved procurement items with the responsible project team.",
                        "limitations":"Design-assumption score. Verified dependencies and overdue milestones are unavailable in this snapshot."})
        rows.sort(key=lambda r:(r["review_score"] is None,-(r["review_score"] or 0),r["project_id"]))
        output=[]
        for row in rows[:request.limit]:
            item=structured_finding("Priority review recommendation from published snapshot and configured design weights.",
                f"gold.project_procurement_profiles / silver.projects[{row['source_row']}]",
                row,public_source,row["project_id"])
            if item:
                output.append(item)
            if award_source and row["eligible_reported_amount_usd"] is not None:
                amount=structured_finding("Eligible published award allocations used for exposure ranking.",
                    "gold.project_procurement_profiles.eligible_reported_amount_usd",
                    {"eligible_reported_amount_usd":row["eligible_reported_amount_usd"],"currency":"USD"},
                    award_source,row["project_id"])
                if amount:
                    output.append(amount)
            if row["project_id"] in checked:
                check=checked[row["project_id"]]
                unit=docs.execute("SELECT unit_id FROM observations WHERE id=?",[check["observation_id"]]).fetchone()
                if unit:
                    f=cited(docs,request,unit[0],row["project_id"],heading="Historically reported concern for priority review.")
                    if f:
                        output.append(f)
    return output


def missing(tools, request):
    result=[]
    with duckdb.connect(str(tools.warehouse),read_only=True) as db:
        rows=groups(db,cutoff=request.as_of,project=request.project_id,contract=request.contract_id,
                    limit=request.limit) if request.project_id or request.contract_id else []
        for row in rows:
            row["responsible_role"]="procurement specialist"
            line=structured_finding("Consolidated information follow-up.",
                f"quality.issues/{row['entity_type']}/{row['entity_key']}/{row['gap']}",row,
                row,row["project_id"],row["contract_id"])
            if line:
                result.append(line)
        gaps=dicts(db,"SELECT * FROM quality.risk_input_availability ORDER BY input")
    if getattr(tools, "historical", None) and request.contract_id and request.contract_id.startswith("DS04691:"):
        from procureiq.api.quality_review import ReviewFilters, review

        filters = ReviewFilters(award_series="historical_step", record=request.contract_id,
                                project_id=request.project_id, limit=request.limit)
        for item in review(tools, filters, cutoff=request.as_of)["items"]:
            evidence = item["evidence"][0]
            line = structured_finding("Historical STEP information follow-up.",
                f"{item['entity_id']}; source row {evidence['source_row']}",
                {"issues": item["issues"], "follow_up": " ".join(item["actions"]),
                 "source_row": evidence["source_row"]}, evidence, item["project_id"], item["entity_id"])
            if line:
                result.append(line)
    return result,[f"{g['input']}: unavailable publicly in this release. {g['follow_up']} "
                   "Authorized internal access may be required if the record was not publicly disclosed." for g in gaps]
