"""Acyclic LangGraph orchestration for evidence-constrained procurement answers."""
from typing import TypedDict
import re

import duckdb
from langgraph.graph import END, START, StateGraph

from procureiq.copilot.evidence import (INJECTION,dataset,document_finding,finding,scoped_ids,
                                        source_url,structured_finding)
from procureiq.copilot.schema import Request, Response
from procureiq.documents.workbench import dicts

from procureiq.intelligence import evidence as advanced_evidence, portfolio

ADVANCED = {
    "consistency": advanced_evidence.consistency,
    "archive": advanced_evidence.detective_archive,
    "impact": advanced_evidence.historical_impact,
}

NUMERICAL = {"analytics":"gold.current_contracts", "quality":"quality.issues",
             "benchmark":"gold.contract_award_benchmarks"}
ROUTES = {"analytics":("analytics",), "knowledge":("knowledge",),"policy":("policy",),
          "quality":("quality",),"detective":("chronology","investigation","graph","archive"),
          "prevention":("prevention",),"twin":("twin",),"benchmark":("benchmark",),
          "briefing":("analytics","quality","investigation","knowledge"),
          "attention":("attention",),"consistency":("consistency",),"missing":("missing",),
          "policy_history":("policy_history",),"impact":("impact",),
          "preventive_review":("chronology","archive","prevention","missing"),
          "management":("analytics","attention","archive","missing")}


class State(TypedDict,total=False):
    request: Request
    intent: str
    plan: tuple[str,...]
    data: dict
    gaps: list[str]
    result: Response


def choose_intent(request):
    if request.intent!="auto":
        return request.intent
    q=request.question.casefold()
    for intent, pattern in (
        ("twin",r"monte carlo|scenario|simulate|critical path|delay propagation"),
        ("preventive_review",r"investigat.*checklist|package.*missing.*historical"),
        ("management",r"management briefing|management portfolio"),
        ("attention",r"attention queue|prioriti[sz]e"),
        ("missing",r"information request|missing data checklist"),
        ("consistency",r"cross.document|consistency review"),
        ("policy_history",r"regulatory time travel|policy version|historical guidance"),
        ("impact",r"development impact|development objective impact"),
        ("prevention",r"prevent|checklist|proposed package"),
        ("policy",r"regulation|guidance|policy|standard procurement documents"),
        ("briefing",r"briefing|portfolio summary|management report"),
        ("quality",r"missing|data quality|inconsistent|freshness"),
        ("benchmark",r"benchmarks?|comparables?"),
        ("detective",r"investigate|timeline|contradict|bottleneck|intervention"),
        ("analytics",r"how many|total|count|trend|concentration|financial exposure"),
        ("knowledge",r"lesson|precedent|design|delay|implementation|evaluation|planning")):
        if re.search(pattern,q):
            return intent
    return "unsupported"


def compile_workflow(tools, provider=None):
    """Every request traverses the same four nodes and at most four bounded tools."""
    def route(state):
        request=state["request"]
        mentioned = set(re.findall(r"\bP[0-9]{6}\b", request.question.upper()))
        if not request.project_id and len(mentioned)==1:
            request=request.model_copy(update={"project_id":next(iter(mentioned))})
        intent=choose_intent(request)
        gaps=[]
        gaps_for_later=None
        plan=ROUTES.get(intent,())
        if INJECTION.search(request.question):
            gaps.append("Instruction override text was detected. Use a procurement question without tool instructions.")
        elif re.search(r"actual (?:spend|payments|expenditure)|who approved|reason .{0,45}supplier failed|"
                       r"predict .{0,40}(?:cancel|amend|expiry)|approve (?:this|the) (?:procurement|tender)",
                       request.question,re.I):
            gaps.append("The requested operational outcome, decision or attribution requires validated records or human authority.")
        elif request.contract_id:
            parent=tools.contract_project(request)
            if not parent or not parent[0] or (request.project_id and request.project_id!=parent[0]):
                gaps.append("The contract is absent, unavailable at cutoff, or outside the requested project scope.")
            elif intent not in {"detective","missing"}:
                gaps.append("The contract identifier is supported for investigation and information requests.")
            else:
                request=request.model_copy(update={"project_id":parent[0]})
                if mentioned and mentioned!={request.project_id}:
                    gaps.append("The requested project conflicts with the registered contract project.")
                if intent=="detective":
                    plan=("chronology","missing")
                    gaps_for_later="Contract-level dependencies and explanations require package-specific evidence."
        elif mentioned and mentioned!={request.project_id}:
            gaps.append("Provide one project identifier that agrees with the request scope.")
        elif not tools.project_visible(request):
            gaps.append("The project identifier is absent or unavailable at the requested cutoff.")
        elif intent=="detective" and not request.project_id:
            gaps.append("Select a valid project ID to reconstruct project chronology.")
        elif intent=="prevention" and request.package is None:
            gaps.append("Provide the proposed package, including its procurement method, value and duration assumptions.")
        elif intent=="twin" and request.simulation is None:
            gaps.append("Provide bounded Digital Twin scenario assumptions.")
        elif not plan:
            gaps.append("No supported procurement intent was found.")
        return {"request":request,"intent":intent,"plan":() if gaps else plan,
                "gaps":gaps or ([gaps_for_later] if gaps_for_later else [])}

    def run_tool(name, request):
        if name in {"knowledge","policy","policy_history"}:
            units=tools.documents_for(request,policy=name!="knowledge")
            if name!="policy_history":
                return units
            with duckdb.connect(str(tools.documents),read_only=True) as db:
                return advanced_evidence.policy_versions(db,request,units)
        if name in ADVANCED:
            with duckdb.connect(str(tools.documents),read_only=True) as db:
                return ADVANCED[name](db,request)
        if name in {"attention","missing"}:
            return getattr(portfolio,name)(tools,request)
        return getattr(tools,name)(request)

    def collect(state):
        request=state["request"]
        result={}
        gaps=list(state["gaps"])
        for name in state["plan"]:
            try:
                result[name]=run_tool(name,request)
            except ValueError:
                gaps.append(f"{name} could not validate the selected inputs.")
        return {"data":result,"gaps":gaps}

    def verify(state):
        request=state["request"]
        data=state["data"]
        sections={name:[] for name in ("verified_numerical_findings","relevant_historical_precedents",
                   "documented_risks","proposed_actions","supporting_evidence","conflicting_evidence")}
        gaps=list(state["gaps"])
        counters={"replayed_queries":0,"checked_document_units":0,"blocked_candidates":0,"independently_reviewed_claims":0}

        def add(name,item):
            if item:
                sections[name].append(item)
            else:
                counters["blocked_candidates"]+=1

        for name,view in NUMERICAL.items():
            if name not in data:
                continue
            original=data[name]
            if not original:
                gaps.append(f"No qualifying {name} rows were available for the selected filters and cutoff.")
                continue
            replay=getattr(tools,name)(request)
            counters["replayed_queries"]+=1
            if original!=replay:
                gaps.append(f"The {name} result failed numerical replay.")
                counters["blocked_candidates"]+=len(original)
                continue
            if name=="analytics" and request.metric!="awards":
                view={"notices":"silver.notices" if request.project_id else "gold.notice_trends",
                      "supplier_concentration":"gold.supplier_concentration"}[request.metric]
            source_name = "notices" if name=="analytics" and request.metric=="notices" else "awards"
            if name=="benchmark" and request.project_id:
                source_name, view = "projects", "pilot experience fingerprints"
            source=dataset(tools.warehouse,source_name,request.as_of)
            definitions={
                "quality":"Public contract information-quality findings per rule; totals may overlap and do not measure procurement risk.",
                "benchmark":("Pilot peer similarity using available planning-era identifiers and features; missing components are explicit."
                             if request.project_id else
                             "Public signature cohort and median of eligible published allocation shares; excludes held amounts."),
                "analytics":{"awards":"Current IPF signed contract records and eligible reported USD allocations; excludes held amounts from money.",
                             "notices":"Public notice records by publication cohort.",
                             "supplier_concentration":"Published allocation-share concentration by signature year and currency."}[request.metric],
            }
            scope=request.model_dump(mode="json",include={
                "project_id","region","category","method","country_key","group_by","metric","year","as_of","limit"})
            for index,row in enumerate(replay):
                add("verified_numerical_findings",structured_finding(definitions[name],
                    f"{view}[{index}]; filters={scope}",row,source,request.project_id))

        observation_rows, differences, design=data.get("investigation",([],[],[]))
        ids=list(data.get("knowledge",[]))+list(data.get("policy",[]))+[r["unit_id"] for r in observation_rows]+[r["id"] for r in design]
        claims={}
        with duckdb.connect(str(tools.documents),read_only=True) as db:
            claim_ids=[r[field] for r in differences for field in ("left_id","right_id")]
            if claim_ids:
                claims={r["id"]:r for r in dicts(db,"""SELECT id,unit_id,page,version_id,project_id,report_date,metric,value,source_kind
                    FROM claims WHERE id IN (SELECT unnest(?)) AND project_id=?
                    AND try_cast(known_at AS TIMESTAMPTZ)<=?""",[claim_ids,request.project_id,request.as_of])}
                ids.extend(r["unit_id"] for r in claims.values())
            advice=data.get("prevention",[])
            advice_rows={}
            for item in advice:
                # Match the exact publisher passage and physical page rather than trusting the advisory engine's URL.
                matches=dicts(db,"""SELECT u.id FROM units u JOIN catalog c USING(version_id)
                          WHERE u.text=? AND c.download_url=? AND u.page=?
                          AND list_contains(c.project_ids,?) ORDER BY u.id LIMIT 2""",
                          [item["evidence"],item["citation"].split("#page=")[0],
                           int(item["citation"].split("#page=")[-1]),item["historical_project"]])
                if len(matches)==1:
                    key=matches[0]["id"]
                    advice_rows[key]=item
                    ids.append(key)
            source_units=scoped_ids(db,request,ids)

        counters["checked_document_units"]=len(set(ids))
        for key in data.get("knowledge",[]):
            add("relevant_historical_precedents",document_finding(source_units.get(key),request.project_id,
                                                              version=tools.retriever.version))
        for key in data.get("policy",[]):
            add("supporting_evidence",document_finding(source_units.get(key),version=tools.retriever.version))
        if "policy" in data:
            gaps.append("Project-specific policy applicability and effective date require the governing agreement or other authoritative evidence.")
        for row in design:
            add("supporting_evidence",document_finding(source_units.get(row["id"]),request.project_id,
                                                      heading="Appraisal-stage statement of project design."))
        for row in observation_rows:
            label=row["category"].replace("_"," ")
            add("documented_risks",document_finding(source_units.get(row["unit_id"]),request.project_id,
                 heading=f"Unreviewed evidence candidate for {label}; source reporting classification: {row['claim_class']}.",
                 assertion_status="source_checked_candidate"))
        for difference in differences:
            pair=[]
            for key in (difference["left_id"],difference["right_id"]):
                claim=claims.get(key)
                unit=source_units.get(claim["unit_id"]) if claim else None
                if not claim or not unit or unit["version_id"]!=claim["version_id"] or unit["page"]!=claim["page"]:
                    continue
                rendered=document_finding(unit,request.project_id,
                    heading=f"Potential difference {difference['id']}: {claim['source_kind']}, {claim['report_date']}. "
                    "Inspect the quoted source; different dates or authority may explain the difference.",
                    assertion_status="unreviewed_difference_candidate")
                if rendered:
                    pair.append(rendered)
            if len(pair)==2:
                sections["conflicting_evidence"].extend(pair)
            else:
                counters["blocked_candidates"]+=2
        for key,item in advice_rows.items():
            heading=f"Advisory check: {item['check']} Review project context, method, scope, value and schedule before adapting it."
            checked=document_finding(source_units.get(key),item["historical_project"],heading=heading,
                                     assertion_status="unreviewed_advisory_source")
            if checked:
                checked.values.update({"classification":"historical advisory","relevance":item["comparison_signals"],
                                       "required_information":["package readiness","governing edition","local market and approval constraints"]})
            add("proposed_actions",checked)
        if advice:
            counters["blocked_candidates"]+=len(advice)-len(advice_rows)
            gaps.append("Confirm the package jurisdiction, timetable and governing edition. No eligibility or binding determination is made.")

        if data.get("chronology"):
            replay=tools.chronology(request)
            counters["replayed_queries"]+=1
            if replay==data["chronology"]:
                for row in replay:
                    kind=row["kind"]
                    source=dataset(tools.warehouse,"notices" if kind=="notice" else "awards",request.as_of)
                    add("supporting_evidence",structured_finding(
                        "Separate publisher chronology event. No notice-to-signature link is inferred.",
                        f"{row['id']}; source_id={row['source_id']}; row={row['source_row']}",row,source,request.project_id,
                        row["id"] if kind=="signature" else None))
            else:
                counters["blocked_candidates"]+=len(data["chronology"])
        if data.get("graph"):
            replay=tools.graph(request)
            counters["replayed_queries"]+=1
            if replay==data["graph"]:
                for row in replay:
                    origin=source_url(row["source_url"])
                    if not origin:
                        counters["blocked_candidates"]+=1
                        continue
                    contract=row["from_id"] if row["from_type"]=="contract" else None
                    add("supporting_evidence",finding("Recorded graph relationship with its stored evidence status.", "graph",
                        row["id"],project_id=request.project_id,contract_id=contract,values=row,source_url=origin,
                        publication_date=row["publication_date"],retrieval_timestamp=row["known_at"],
                        attribution_scope="publisher contract/project identifier" if contract else "project",
                        verification_status=row["verification_status"]))
            else:
                counters["blocked_candidates"]+=len(data["graph"])
        if data.get("twin"):
            replay=tools.twin(request)
            counters["replayed_queries"]+=1
            if replay==data["twin"]:
                add("supporting_evidence",finding("Conditional simulation using only submitted assumptions.", "simulation",
                    "request.simulation",values=replay,attribution_scope="hypothetical scenario",
                    verification_status="seeded_simulation_replay"))
            else:
                counters["blocked_candidates"]+=1

        for name,section in (("attention","proposed_actions"),("missing","proposed_actions"),
                             ("consistency","conflicting_evidence"),("archive","supporting_evidence"),
                             ("impact","supporting_evidence"),("policy_history","supporting_evidence")):
            if name not in data:
                continue
            replay=run_tool(name,request)
            counters["replayed_queries"]+=1
            if replay!=data[name]:
                counters["blocked_candidates"]+=1
                continue
            if name=="missing":
                replay, missing_inputs = replay
                gaps.extend(missing_inputs)
            if name=="policy_history":
                gaps.append("The public corpus does not establish two comparable regulation editions or project-specific transition rules.")
            if name=="consistency":
                gaps.append("Review dates, authority and currency before assigning a consistency classification. Unobserved fields remain insufficient.")
            counters["checked_document_units"]+=sum(f.evidence.evidence_type=="document" for f in replay)
            for item in replay:
                add(section,item)
        if state["intent"]=="preventive_review" and not request.package:
            gaps.append("Add package context to receive a preventive checklist.")
        if state["intent"] in {"detective","management"}:
            gaps.append("Public snapshots have limited lifecycle coverage. Interpret document observations at their cited scope.")
        if counters["blocked_candidates"]:
            gaps.append("Some candidate evidence failed provenance, scope, safety or replay checks and was suppressed.")
        answered=any(sections.values())
        if not answered and not gaps:
            gaps.append("No source passage or structured finding met the scope and provenance requirements.")
        provider_status="disabled; no LLM executed"
        if provider and answered:
            try:
                for section in ("relevant_historical_precedents","supporting_evidence"):
                    items=sections[section]
                    inputs=[(item.claim_id,item.evidence.evidence_type) for item in items
                            if item.evidence.evidence_type!="simulation"]
                    if len(inputs)<2:
                        continue
                    ordered=provider.order(inputs)
                    ids=[x[0] for x in inputs]
                    if len(ordered)!=len(ids) or set(ordered)!=set(ids):
                        raise ValueError("Presentation order must contain exactly the vetted IDs")
                    positions={key:i for i,key in enumerate(ordered)}
                    sections[section]=sorted(items,key=lambda x:positions.get(x.claim_id,len(positions)))
                    provider_status="approved provider ordered public evidence IDs; no generated claims"
            except Exception:
                provider_status="provider failed or returned unsupported IDs; deterministic evidence retained"
        timeline = []
        if state["intent"] in {"detective","preventive_review"}:
            entries = []
            for item in sections["supporting_evidence"]+sections["documented_risks"]:
                stamp=item.values.get("event_date") or item.values.get("observation_date") or item.values.get("report_date") or item.evidence.publication_date
                if stamp:
                    entries.append((str(stamp),item.claim_id))
            timeline=[key for _,key in sorted(set(entries))]
        return {"result":Response(chronological_claim_ids=timeline,question=request.question,intent=state["intent"],mode="deterministic_extractive",
            execution_status="answered" if answered else "abstained",
            executive_summary="The scoped public sources returned the findings below." if answered else "The requested conclusion is unsupported by the available evidence.",
            information_gaps=gaps,confidence_limitations=[
                "Passage and record checks validate provenance, not independent semantic support.",
                "Published allocations are not independently audited expenditure. Public records have incomplete operational coverage."],
            human_review_requirements=["Verify project-specific applicability and material interpretations before procurement decisions."],
            tools_called=list(data),provider_status=provider_status,validation=counters,**sections)}

    graph=StateGraph(State)
    graph.add_node("route",route)
    graph.add_node("collect",collect)
    graph.add_node("verify_and_render",verify)
    graph.add_edge(START,"route")
    graph.add_edge("route","collect")
    graph.add_edge("collect","verify_and_render")
    graph.add_edge("verify_and_render",END)
    return graph.compile()
