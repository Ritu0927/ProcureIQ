"""Context-bound reads for existing procurement workspaces."""
import re

import duckdb

from procureiq import award_scope
from procureiq.copilot.evidence import dataset, document_finding, scoped_ids, structured_finding
from procureiq.copilot.schema import ComparisonContext, DocumentContext, QualityContext, ReviewContext


QUEUE_LABELS = {"closing_soon":"Closing Soon", "high_award_value":"High Award Value",
                "confirm_closing_date":"Closing Date Needs Confirmation", "combined":"Combined Review"}
QUALITY_LABELS = {"financial":"Financial allocation issues","notice_dates":"Notice date inconsistencies",
                  "outdated":"Outdated project records","missing":"Missing essential information"}


def selected_route(request):
    context=request.workspace
    if context is None:
        return None,None
    intents={"project":"detective","package":"prevention","simulation":"twin","document":"selected_document",
             "comparison":"selected_comparison","review":"review_queue","quality":"actionable_quality"}
    patterns={
        "project":r"project|timeline|procurement|findings|evidence|risks?|happened|intervention|award|document",
        "package":r"package|checklist|prevent|recommend|evidence|lesson|risks?|review",
        "simulation":r"simulation|simulated|schedule|delay|duration|completion|mitigation|critical path|dependenc|downstream|deadline|p50|p80|p90",
        "document":r"document|passage|excerpt|source|report|evidence|summari[sz]e|what does",
        "comparison":r"compar|difference|change|rating|evidence|source|document",
        "review":r"review|priority|closing|award value|which projects|why",
        "quality":r"quality|issue|holdout|missing|allocation|outdated|notice|source",
    }
    question=request.question.casefold()
    if context.kind not in intents or not re.search(patterns[context.kind],question):
        return None,"Ask about the selected workspace context, or clear it to ask a different question."
    if re.search(r"\b(?:approve|override|change a decision|forecast actual|misconduct|caused|prove)\b",question):
        return None,"The selected public evidence cannot establish that finding or authorize a decision."
    if isinstance(context,QualityContext) and "reliability" in question:
        return None,"This view reports actionable issues. Clear the workspace context to ask about the separate certified current STEP reliability measure."
    if isinstance(context,ReviewContext):
        requested=review_objective(question)
        if requested and requested!=context.objective:
            return None,"This question names a different objective. Choose that objective in Management Review before sending it to Copilot."
    if isinstance(context,QualityContext):
        requested=quality_issue(question)
        if requested and requested!=context.issue:
            return None,"Select the requested issue category in Data Quality before sending it to Copilot."
    if isinstance(context,ReviewContext):
        horizon=re.search(r"\b(\d+)[ -]days?\b",question)
        # An explicit "next N days" question is cumulative and only matches
        # the first of the non-overlapping review windows.
        cumulative_days = (30 if context.closing_window == "next_30" else None) if context.closing_window else context.horizon
        if horizon and int(horizon[1])!=cumulative_days:
            return None,"Choose the requested closing window in Management Review before sending it to Copilot."
    return intents[context.kind],None


def review_objective(question):
    for key,pattern in (
        ("confirm_closing_date",r"closing dates? (?:need|requiring|needs) confirmation|past (?:reported )?closing"),
        ("closing_soon",r"closing soon|projects clos(?:e|ing) (?:in|within|soon)"),
        ("high_award_value",r"high award value|highest award values?"),
        ("combined",r"combined review"),
    ):
        if re.search(pattern,question.casefold()):
            return key
    return None


def quality_issue(question):
    for key,pattern in (
        ("financial",r"financial allocation issues?|(?:allocation|financial) holdouts?"),
        ("notice_dates",r"notice date inconsistenc|out.of.order notice dates"),
        ("outdated",r"outdated project records?|stale project records?"),
        ("missing",r"missing essential information"),
    ):
        if re.search(pattern,question.casefold()):
            return key
    return None


def read_selection(tools, request):
    from procureiq.api.read import comparison_items, comparison_display

    context=request.workspace
    if isinstance(context,DocumentContext):
        ids=[context.passage] if context.passage else tools.documents_for(request)
        with duckdb.connect(str(tools.documents),read_only=True) as db:
            rows=scoped_ids(db,request,ids)
        findings=[]
        for unit in ids:
            row=rows.get(unit)
            if row and row["version_id"]==context.document_version and (context.page is None or row["page"]==context.page):
                item=document_finding(row,request.project_id)
                if item:
                    findings.append(item)
        return findings[:request.limit],None
    if isinstance(context,ComparisonContext):
        sides=[item for item in comparison_items(request.project_id) if item["values"]["id"]==context.pair_id]
        if len(sides)!=2:
            return [],None
        display=comparison_display(tools,sides).get(context.pair_id,{})
        ids=[item["evidence"]["record_reference"] for item in sides]
        with duckdb.connect(str(tools.documents),read_only=True) as db:
            rows=scoped_ids(db,request,ids)
        findings=[]
        for side in sides:
            evidence=side["evidence"]
            row=rows.get(evidence["record_reference"])
            if not row or row["version_id"]!=evidence["document_version"] or row["page"]!=evidence["page"]:
                return [],None
            item=document_finding(row,evidence["project_id"],heading="Source passage for the comparison",
                                  assertion_status=evidence["verification_status"])
            if not item or item.evidence.original_passage!=evidence["original_passage"]:
                return [],None
            findings.append(item)
        values={}
        for key in ("left","right"):
            side=display.get(key) or {}
            values[key]={"value":side.get("value") if len(set(side.get("rating_mentions") or []))<=1 else None,
                         "date":sides[0]["values"].get(f"{key}_date"),
                         "ambiguous":len(set(side.get("rating_mentions") or []))>1}
        activity = (sides[0]["values"]["metric"] in {"activity_status","procurement_method"}
                    or any(side.get("activity_reference") for side in display.values()))
        if activity and not display.get("left",{}).get("activity_matches"):
            return findings,{"kind":"comparison","metric":sides[0]["values"]["metric"],
                             "classification":sides[0]["values"]["classification"],"activity_needs_confirmation":True,
                             **{key:{**value,"value":None} for key,value in values.items()}}
        return findings,{"kind":"comparison","metric":sides[0]["values"]["metric"],
                         "classification":sides[0]["values"]["classification"],**values}
    return [],None


def review_result(tools, request, attention):
    from procureiq.api.management_review import ReviewQuery, queue

    context=request.workspace
    scope=request.model_dump(include={"project_id","region","country_key","sector","subsector","as_of"})
    return queue(tools,ReviewQuery(**scope,objective=context.objective,horizon=context.horizon,
                                      closing_window=context.closing_window),attention)


def quality_result(tools, request):
    from procureiq.api.quality_review import ReviewFilters, review

    scope=request.model_dump(include={"project_id","region","sector","subsector","award_series","fiscal_year","start","end"})
    return review(tools,ReviewFilters(**scope,country=request.country_key,issue=request.workspace.issue,
                                     record=request.workspace.record,limit=request.limit),request.as_of)


def review_evidence(tools, request, data):
    objective=data["objective"]
    info={"kind":"review","objective":objective,"horizon":data["horizon"],"total":data["total"],"rows":[]}
    if data["closing_window"]:
        info["closing_window"]=data["closing_window"]
    findings=[]
    sources=data["award_sources"] if objective=="high_award_value" else [dataset(tools.warehouse,"projects",request.as_of)]
    scope=request.model_dump(mode="json",include={"country_key","region","sector","subsector","project_id","as_of"})
    for row in data["rows"]:
        fields={key:row.get(key) for key in ("project_id","project_name","reported_closing_date","days_to_close",
                                             "eligible_reported_amount_usd","review_score")}
        info["rows"].append(fields)
    award_refs=[{"dataset":source["dataset"],"url":source["source_url"]} for source in sources if source and "dataset" in source]
    for source in sources[:1]:
        item=structured_finding(QUEUE_LABELS[objective],"Management Review",{"scope":scope,"source_references":award_refs},source)
        if item:
            findings.append(item)
    if objective=="combined":
        source=dataset(tools.warehouse,"awards",request.as_of)
        item=structured_finding("Certified current STEP financial exposure","Management Review combined exposure",{},source)
        if item:
            findings.append(item)
    return info,findings


def quality_evidence(tools, request, data):
    issue=request.workspace.issue
    info={"kind":"quality","issue":issue,"cards":[row for row in data["cards"] if not issue or row["issue"]==issue],
          "financial_sources":data["financial_sources"] if issue in (None,"financial") else []}
    sources=[]
    if issue in (None,"financial","missing"):
        sources.extend(award_scope.sources(tools,request.award_series))
    if issue in (None,"notice_dates","missing"):
        sources.append(dataset(tools.warehouse,"notices",request.as_of))
    if issue in (None,"outdated","missing"):
        sources.append(dataset(tools.warehouse,"projects",request.as_of))
    findings=[structured_finding("Public records checked by Data Quality","Actionable Data Quality review",{},source)
              for source in sources if source and source["retrieval_at"]<=request.as_of]
    return info,[item for item in findings if item]
