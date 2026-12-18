"""Acyclic LangGraph orchestration for evidence-constrained procurement answers."""
from typing import TypedDict
import re

import duckdb
from langgraph.graph import END, START, StateGraph

from procureiq.copilot.evidence import (INJECTION,dataset,document_finding,finding,scoped_ids,
                                        source_url,structured_finding)
from procureiq.copilot.schema import QualityContext, Request, Response, ReviewContext
from procureiq.copilot.question_scope import SERIES, asks_award_statistics, interpret, prepare_follow_up
from procureiq.copilot import model_intent, workspaces
from procureiq.documents.workbench import dicts

from procureiq.intelligence import evidence as advanced_evidence, portfolio

ADVANCED = {
    "consistency": advanced_evidence.consistency,
    "archive": advanced_evidence.detective_archive,
    "impact": advanced_evidence.historical_impact,
}

NUMERICAL = {"analytics":"gold.current_contracts", "quality":"quality.issues",
             "project_approvals":"silver.projects Board approval date",
             "benchmark":"gold.contract_award_benchmarks"}
ROUTES = {"analytics":("analytics",), "project_approvals":("project_approvals",), "knowledge":("knowledge",),"policy":("policy",),
          "quality":("quality",),"detective":("chronology","investigation","graph","archive"),
          "prevention":("prevention",),"twin":("twin",),"benchmark":("benchmark",),
          "briefing":("analytics","quality","investigation","knowledge"),
          "attention":("attention",),"consistency":("consistency",),"missing":("missing",),
          "policy_history":("policy_history",),"impact":("impact",),
          "preventive_review":("chronology","archive","prevention","missing"),
          "management":("analytics","attention","archive","missing"),
          "review_queue":("review_queue",),"actionable_quality":("actionable_quality",),
          "selected_document":("selected_evidence",),"selected_comparison":("selected_evidence",)}


class State(TypedDict,total=False):
    request: Request
    interpret_question: bool
    answer_measure: str | None
    original_question: str
    proposal: model_intent.ProposedIntent | None
    intent_interpretation: dict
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
    """A proposal can select only a validated scope and a bounded tool plan."""
    def propose_intent(state):
        request=state["request"]
        if (not state.get("interpret_question") or request.intent!="auto" or request.workspace or request.contract_id
            or INJECTION.search(request.question) or asks_award_statistics(request.question)):
            return {}
        proposal,metadata=model_intent.propose(tools,request)
        return {"proposal":proposal,"intent_interpretation":metadata}

    def route(state):
        request=state["request"]
        original_question=request.question
        follow_up_error=None
        proposal=state.get("proposal")
        if state.get("interpret_question") and not request.workspace and not proposal:
            request,follow_up_error=prepare_follow_up(request)
        mentioned = set(re.findall(r"\bP[0-9]{6}\b", request.question.upper()))
        if not request.project_id and len(mentioned)==1:
            request=request.model_copy(update={"project_id":next(iter(mentioned))})
        intent="unsupported" if proposal else choose_intent(request)
        gaps=[]
        measure=None
        problem=follow_up_error
        if proposal:
            request,intent,measure,problem=model_intent.resolve(tools,request,proposal)
        elif state.get("interpret_question") and not INJECTION.search(original_question) and not problem:
            objective=workspaces.review_objective(request.question)
            if not request.workspace and objective:
                window=re.search(r"\b(30|60|90|180)[ -]days?\b",request.question)
                request=request.model_copy(update={"workspace":ReviewContext(
                    kind="review",objective=objective,horizon=int(window[1]) if window else 180)})
            issue=workspaces.quality_issue(request.question)
            if not request.workspace and issue:
                request=request.model_copy(update={"workspace":QualityContext(kind="quality",issue=issue)})
            if request.workspace:
                selected,problem=workspaces.selected_route(request)
                intent=selected or "unsupported"
                if not problem and intent in {"review_queue","actionable_quality"}:
                    tail=re.search(r"\b(?:in|for|under|from|across|within|after|before) (?!the next\b|next\b)([^?]+)",request.question,re.I)
                    if tail and not re.fullmatch(r"(?:(?:this|the) (?:scope|selection|portfolio|data quality view|queue)|(?:30|60|90|180)[ -]days?)[. ]*",tail[1],re.I):
                        literal=request.model_copy(update={"question":"Count signed contracts "+tail[0]})
                        candidate,_,_,problem=interpret(tools,literal,"analytics")
                        fields=("region","country_key","sector","subsector","project_id")
                        if not problem:
                            request=request.model_copy(update={field:getattr(candidate,field) for field in fields})
                            if (any(getattr(candidate,field) for field in ("category","method","review_type","year","fiscal_year"))
                                or any(getattr(candidate,field)!=getattr(request,field) for field in ("start","end"))):
                                problem="That award filter does not apply to this workspace objective."
                    series=[key for key,pattern in SERIES.items() if re.search(pattern,request.question,re.I)]
                    if not problem and series:
                        if intent!="actionable_quality" or len(series)!=1 or request.award_series not in ("all_step",series[0]):
                            problem="The named award series is incompatible with the selected workspace scope."
                        else:
                            request=request.model_copy(update={"award_series":series[0]})
            elif request.intent in {"auto","analytics","benchmark","quality"}:
                request,intent,measure,problem=interpret(tools,request,intent)
        if problem:
            return {"request":request,"original_question":original_question,"intent":intent,"answer_measure":measure,"plan":(),"gaps":[problem]}
        gaps_for_later=None
        plan=ROUTES.get(intent,())
        if INJECTION.search(original_question):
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
            gaps.append("What would you like to find out? Try asking about signed awards, project dates or procurement evidence.")
        return {"request":request,"original_question":original_question,"intent":intent,"answer_measure":measure,"plan":() if gaps else plan,
                "gaps":gaps or ([gaps_for_later] if gaps_for_later else [])}

    def run_tool(name, request):
        if name=="review_queue":
            return workspaces.review_result(tools,request,lambda payload:compile_workflow(tools).invoke(
                {"request":payload})["result"])
        if name=="actionable_quality":
            return workspaces.quality_result(tools,request)
        if name=="selected_evidence":
            return workspaces.read_selection(tools,request)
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

        workspace_result=None
        for name, render in (("review_queue",workspaces.review_evidence),("actionable_quality",workspaces.quality_evidence)):
            if name in data:
                counters["replayed_queries"]+=1
                if run_tool(name,request)==data[name]:
                    workspace_result,items=render(tools,request,data[name])
                    sections["verified_numerical_findings"].extend(items)
                else:
                    gaps.append("The workspace results changed during verification. Try again.")
        if "selected_evidence" in data:
            items,workspace_result=data["selected_evidence"]
            counters["checked_document_units"]+=len(items)
            sections["supporting_evidence"].extend(items)
            if not items:
                gaps.append("The selected source could not be verified at this scope. Reopen the document or comparison in Document Library.")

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
            if name=="analytics" and request.metric not in {"awards","projects_with_awards"}:
                view={"notices":"silver.notices" if request.project_id or request.sector else "gold.notice_trends",
                      "supplier_concentration":"gold.supplier_concentration","suppliers":"STEP supplier allocations"}[request.metric]
            source_name = "projects" if name=="project_approvals" else "notices" if name=="analytics" and request.metric=="notices" else "awards"
            if name=="benchmark" and request.project_id:
                source_name, view = "projects", "pilot experience fingerprints"
            source=dataset(tools.warehouse,source_name,request.as_of)
            definitions={
                "project_approvals":"Distinct projects by the publisher’s Board Approval Date.",
                "quality":"Public contract information-quality findings per rule; totals may overlap and do not measure procurement risk.",
                "benchmark":("Pilot peer similarity using available planning-era identifiers and features; missing components are explicit."
                             if request.project_id else
                             "Public signature cohort and median of eligible published allocation shares; excludes held amounts."),
                "analytics":{"projects_with_awards":"Distinct projects with matching STEP award signatures.",
                             "awards":"Current IPF signed contract records and eligible reported USD allocations; excludes held amounts from money.",
                             "notices":"Public notice records by publication cohort.",
                             "supplier_concentration":"Published allocation-share concentration by signature year and currency.",
                             "suppliers":"Distinct valid source-scoped supplier identifiers within one STEP series."}[request.metric],
            }
            if getattr(tools,"historical",None) and ((name=="analytics" and request.metric in {"awards","suppliers","projects_with_awards"}) or
                                                     (name=="benchmark" and not request.project_id)):
                from procureiq import award_scope as history
                sources = history.sources(tools,request.award_series)
                source = sources[0] if sources else None
                view = ("Gold STEP award scope joined to valid source-scoped supplier allocations"
                        if request.metric=="suppliers" else "H2 gold.combined_step_awards")
                definitions[name] = history.LABELS[request.award_series] + (
                    ". Descriptive eligible allocation benchmarks." if name=="benchmark"
                    else ". Distinct valid supplier identifiers within this award series." if request.metric=="suppliers"
                    else ". Distinct projects with matching STEP award signatures." if request.metric=="projects_with_awards"
                    else ". Signed contracts and eligible reported allocations. Held amounts are excluded.")
            scope=request.model_dump(mode="json",include={
                "project_id","region","category","method","country_key","sector","subsector","group_by","metric","year","fiscal_year","as_of","limit","award_series","start","end","review_type"})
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

        counters["checked_document_units"]+=len(set(ids))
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
                                       "check":item["check"],"why":item["why"],"source_country":item["source_country"],
                                       "country_match":item["country_match"],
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
                    source=row if row.get("source_url") else dataset(tools.warehouse,"notices" if kind=="notice" else "awards",request.as_of)
                    add("supporting_evidence",structured_finding(
                        ("Publisher signing record · " + row["award_series"] if row.get("award_series") else
                         "Separate publisher chronology event. No notice-to-signature link is inferred."),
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
        answered=any(sections.values()) or workspace_result is not None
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
        measure=state.get("answer_measure")
        scope=request.model_dump(mode="json",exclude_none=True,include={
            "project_id","contract_id","region","country_key","sector","subsector","category","method","review_type",
            "award_series","year","fiscal_year","start","end","group_by","metric",
        }) if state.get("interpret_question") and answered else None
        if scope and (measure in {"notices","projects_approved"} or state["intent"] in {"review_queue","selected_document","selected_comparison","detective","prevention","twin"}):
            scope.pop("award_series",None)
        if scope and state["intent"]=="review_queue":
            scope={field:value for field,value in scope.items() if field in {"region","country_key","sector","subsector","project_id"}}
        if scope and state["intent"] in {"twin","prevention","selected_comparison","selected_document","detective"}:
            scope={key:value for key,value in scope.items() if key in {"project_id","contract_id"}} or None
        if scope and state["intent"]=="actionable_quality":
            scope={field:value for field,value in scope.items() if field not in {"method","category","review_type","group_by","metric"}}
        if measure=="suppliers":
            limitations=["Missing supplier identifiers are excluded. Supplier identities are source-scoped."]
        elif measure=="notices":
            limitations=["Published notice records are a separate source and do not establish a link to an award."]
        elif measure=="projects_approved":
            limitations=["Approval cohorts use the Board Approval Date in the local Projects & Operations snapshot, separate from signed-award cohorts."]
        elif measure=="median":
            limitations=["Historical reported award values are reference information. They exclude held allocations and do not establish validated cost estimates or actual expenditure."]
        elif measure in {"contracts","award_value","projects_with_awards"}:
            limitations=["Published awards are public snapshot records. Financial values exclude held allocations and do not represent expenditure."]
        elif state["intent"]=="review_queue":
            limitations=["Management Review applies region, country, sector and project filters. It does not use the portfolio signing-date, category, method, review or award-series filters."]
        elif state["intent"]=="actionable_quality":
            limitations=["Award series and signing dates apply only to contracts. Notice and project issue counts use their respective public sources. Historical STEP has no certified Information Reliability score."]
        elif state["intent"] in {"selected_document","selected_comparison"}:
            limitations=["Source attribution checks do not establish an independently reviewed finding. Comparisons need specialist interpretation."]
        elif measure=="quality":
            limitations=["Information reliability describes public records for current STEP awards only."]
        else:
            limitations=["Passage and record checks validate provenance, not independent semantic support.",
                         "Published allocations are not independently audited expenditure. Public records have incomplete operational coverage."]
        return {"result":Response(intent_interpretation=state.get("intent_interpretation"),effective_scope=scope,answer_measure=measure,workspace_result=workspace_result,chronological_claim_ids=timeline,question=state.get("original_question",request.question),intent=state["intent"],mode="deterministic_extractive",
            execution_status="answered" if answered else "abstained",
            executive_summary="The scoped public sources returned the findings below." if answered else "The requested conclusion is unsupported by the available evidence.",
            information_gaps=gaps,confidence_limitations=limitations if answered else [],
            human_review_requirements=[] if measure or request.workspace else ["Verify project-specific applicability and material interpretations before procurement decisions."],
            tools_called=list(data),provider_status=provider_status,validation=counters,**sections)}

    graph=StateGraph(State)
    graph.add_node("propose_intent",propose_intent)
    graph.add_node("route",route)
    graph.add_node("collect",collect)
    graph.add_node("verify_and_render",verify)
    graph.add_edge(START,"propose_intent")
    graph.add_edge("propose_intent","route")
    graph.add_edge("route","collect")
    graph.add_edge("collect","verify_and_render")
    graph.add_edge("verify_and_render",END)
    return graph.compile()
