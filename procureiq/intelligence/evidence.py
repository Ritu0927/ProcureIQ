"""Source-backed specialist workflows over frozen document and procurement records."""
import networkx as nx

from procureiq.copilot.evidence import document_finding, scoped_ids
from procureiq.documents.workbench import dicts, reviewed


def cited(db, request, unit_id, project=None, **kwargs):
    row=scoped_ids(db,request,[unit_id]).get(unit_id)
    return document_finding(row,project,**kwargs)


def consistency(db, request, *, limit=None):
    output=[]
    # Table identifiers below are two fixed registry constants, with values bound separately.
    for table,date in (("claims","report_date"),("plan_facts","document_date")):
        rows=dicts(db,f"""SELECT d.id,d.metric,d.classification,d.project_id,
                 l.unit_id left_unit,r.unit_id right_unit,l.version_id left_version,r.version_id right_version,
                 l.page left_page,r.page right_page,l.{date} left_date,r.{date} right_date
                 FROM differences d JOIN {table} l ON d.left_id=l.id JOIN {table} r ON d.right_id=r.id
                 WHERE d.source_table=? AND (? IS NULL OR d.project_id=?)
                   AND try_cast(d.known_at AS TIMESTAMPTZ)<=?
                 ORDER BY d.id LIMIT ?""",[table,request.project_id,request.project_id,request.as_of,limit or request.limit])
        for row in rows:
            scope="Requires specialist review" if row["classification"]=="cross_authority_rating_difference" else "Potential discrepancy"
            pair=[]
            units=scoped_ids(db,request,[row["left_unit"],row["right_unit"]])
            for side in ("left","right"):
                unit=units.get(row[f"{side}_unit"])
                if (not unit or unit["version_id"]!=row[f"{side}_version"] or unit["page"]!=row[f"{side}_page"]):
                    continue
                finding=document_finding(unit,row["project_id"],heading=f"{scope}: {row['metric']}.",
                                         assertion_status="unreviewed_difference_candidate")
                if finding:
                    finding.values.update({**row,"side":side,"classification_for_review":scope,
                        "review_question":"Do scope, currency, version, authority or reporting date explain the difference?",
                        "authorized_revision":"not established"})
                    pair.append(finding)
            if len(pair)==2:
                output.extend(pair)
    return output


def historical_impact(db, request):
    # Existing machine source-checked historical example, joined back to the actual parsed unit.
    if request.project_id not in (None,"P146970"):
        return []
    hits=[x for x in reviewed(db,request.as_of.isoformat()) if x["project_id"]=="P146970"
          and x["document_id"]=="WDS:40067350" and x["page"]==9]
    if not hits:
        return []
    row=dicts(db,"""SELECT unit_id FROM observations WHERE id=?""",[hits[0]["observation_id"]])[0]
    evidence=cited(db,request,row["unit_id"],"P146970",
        heading="IEG reports early financial-management and procurement-related implementation delays and a 16-month parent project extension.",
        assertion_status="source_checked_reported_impact")
    if not evidence:
        return []
    cause="reported combined financial-management and procurement delays"
    impact="reported parent project extension"
    graph=nx.DiGraph()
    graph.add_edge(cause,impact,evidence_id=evidence.claim_id,relationship="reported_historical_impact")
    evidence.values.update({"from":cause,"to":impact,"relationship":"reported_historical_impact",
                            "reported_downstream":sorted(nx.descendants(graph,cause)),
                            "scope":"project","package_dependency_verified":False})
    return [evidence]


def policy_versions(db, request, unit_ids):
    items=[]
    for item in scoped_ids(db,request,unit_ids).values():
        evidence=document_finding(item,heading=f"Policy or guidance archival reference: {item['title']}")
        if evidence:
            evidence.values.update({"edition":item["edition"],"effective_date":None,
                  "supersedes":None,"transition_applicability":"requires governing instrument and specialist review"})
            items.append(evidence)
    return items


def detective_archive(db, request):
    if request.project_id is None:
        history=reviewed(db,request.as_of.isoformat())
        output=[]
        for row in history[:request.limit]:
            unit=db.execute("SELECT unit_id FROM observations WHERE id=?",[row["observation_id"]]).fetchone()
            if unit:
                item=cited(db,request,unit[0],row["project_id"],heading="Source-checked historical precedent.",
                           assertion_status="source_passage_checked")
                if item:
                    item.values.update({"category":row["category"],"role":row["role"]})
                    output.append(item)
        return output
    rows=dicts(db,"""SELECT o.unit_id,o.category,o.claim_class,o.observation_date,o.report_date,o.id
         FROM observations o WHERE project_id=? AND try_cast(known_at AS TIMESTAMPTZ)<=?
         AND category IN ('capacity','anticipated_risk','implementation_bottleneck','reported_delay_cause',
                          'intervention','lesson','observed_outcome','market_constraint','planning_problem')
         QUALIFY row_number() OVER (PARTITION BY category ORDER BY
                   CASE WHEN observation_date IS NULL THEN 1 ELSE 0 END,report_date DESC,id)=1
         ORDER BY coalesce(observation_date,report_date) NULLS LAST,id LIMIT ?""",
         [request.project_id,request.as_of,request.limit])
    units=scoped_ids(db,request,[r["unit_id"] for r in rows])
    items=[]
    for row in rows:
        classification = {"reported_delay_cause":"reported explanation","lesson":"candidate association"}.get(
            row["category"],"candidate association" if row["claim_class"]!="reported_expectation" else "documented planning expectation")
        f=document_finding(units.get(row["unit_id"]),request.project_id,
            heading=f"{classification.title()} involving {row['category'].replace('_',' ')}.",
            assertion_status="source_checked_candidate")
        if f:
            f.values.update({**row,"classification":classification,"scope":"project"})
            items.append(f)
    return items
