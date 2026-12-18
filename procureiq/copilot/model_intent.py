"""Interpret public questions into bounded requests before any analytical tool runs."""
import re
from datetime import date
from typing import Literal

from pydantic import ValidationError

from procureiq import award_scope
from procureiq.copilot.question_scope import (
    GROUPS, REVIEW, SERIES, catalog, inherit_previous, named_filters, normalized, period, prepare_follow_up, resembles_about,
)
from procureiq.copilot.schema import ProjectID, Request, ReviewContext, StrictModel, Text
from procureiq.geography import INPUTS


class ProposedIntent(StrictModel):
    metric: Literal[
        "contracts", "projects_with_awards", "projects_approved", "project_count_ambiguous",
        "award_value", "median", "notices", "suppliers", "supplier_concentration",
        "knowledge", "detective", "policy", "quality", "review_closing_soon", "review_high_award_value",
        "review_confirm_closing_date", "review_combined", "inherit", "clarify", "unsupported",
    ]
    follow_up: bool = False
    geography: Text | None = None
    project_id: ProjectID | None = None
    date_scope: Text | None = None
    procurement_category: Text | None = None
    method: Text | None = None
    sector: Text | None = None
    subsector: Text | None = None
    award_series: Text | None = None
    review_type: Text | None = None
    grouping: Text | None = None
    horizon: Literal[30,60,90,180] | None = None
    unknown_scope: Text | None = None


PROMPT = """You are the intent classifier for a read-only procurement assistant. Output JSON, no answer.
metric selects exactly one action:
contracts = count contract signings. projects_with_awards = count distinct projects with contract signings. projects_approved = count projects with Board approvals. project_count_ambiguous = project count with neither event specified.
award_value = sum reported eligible amounts. median = median award value. notices = count published notices. suppliers = distinct suppliers. supplier_concentration = concentration.
review = queue of projects for management, including closing dates soon. knowledge = lessons or precedents from documents. detective = investigate a project's events. policy = guidance. quality = information reliability.
inherit = a follow-up that changes only the scope of a previous measure. clarify or unsupported = no reliable interpretation.
The allowed field candidates are extracted from THIS question. Never add a value from the previous scope or make up a field. A follow-up can use the previous scope, but a complete standalone question starts a fresh scope. Use the JSON schema choices.
Examples of semantic distinctions:
"Any projects approaching their closing dates?" -> review_closing_soon
"Number of projects that got Board clearance" -> projects_approved
"Count operations with a signed award" -> projects_with_awards
"Number of operations in a country last year" -> project_count_ambiguous
"And for that other country?" -> inherit, follow_up=true, if previous scope exists
"How many of those were for goods?" -> contracts, follow_up=true
"How many contracts did country A sign?" -> contracts, follow_up=false
"""

def refers_back(text):
    """A previous result is eligible only when the new question refers to it."""
    return bool(re.search(r"\b(?:their|those|them|these|same)\b|^(?:and\b|how many were\b)",text)) or (
        len(text.split())>2 and text.split()[0] in {"what","how"} and resembles_about(text.split()[1])
    )


def grounded_schema(tools, request):
    """Constrain generated scope slots to question-grounded reference candidates."""
    names,_=catalog(tools)
    schema=ProposedIntent.model_json_schema()
    question=request.question.casefold()
    text=" "+normalized(question)+" "
    choices={key:set() for key in ("geography","procurement_category","method","sector","subsector",
                                  "project_id","date_scope","grouping","award_series","review_type")}
    for name,options in names.items():
        if name in {"other","general","world","unknown"} or f" {name} " not in text:
            continue
        for field,_ in options:
            key={"country_key":"geography","region":"geography","category":"procurement_category"}.get(field,field)
            choices[key].add(name)
    for match in re.finditer(r"(?i:\b(?:in|for|country)\s+)([A-Z]{2,3})\b",request.question):
        if INPUTS.get(match[1].casefold(),"").startswith("country:"):
            choices["geography"].add(match[1])
    choices["project_id"].update(re.findall(r"\bP[0-9]{6}\b",request.question.upper()))
    for name in GROUPS:
        if re.search(r"\b(?:by|per) "+re.escape(name)+r"\b",text):
            choices["grouping"].add(name)
    if re.search(r"\bannual (?:trend|trends|breakdown)\b",text):
        choices["grouping"].add("annual")
    for patterns,key in ((SERIES,"award_series"),(REVIEW,"review_type")):
        for pattern in patterns.values():
            choices[key].update(match.group() for match in re.finditer(pattern,question))
    residual=question
    for pattern in SERIES.values():
        residual=re.sub(pattern," ",residual)
    dates,error=period(residual)
    if dates and not error:
        if "fiscal_year" in dates:
            choices["date_scope"].update(re.findall(r"\b(?:fy|fiscal year)\s*20\d{2}\b",residual))
        elif "year" in dates:
            choices["date_scope"].add(str(dates["year"]))
        else:
            tokens=list(re.finditer(r"\b(?:19|20)\d{2}(?:-\d{2}-\d{2})?\b",residual))
            if tokens:
                prefix=max(residual.rfind("between",0,tokens[0].start()),residual.rfind("from",0,tokens[0].start()))
                choices["date_scope"].add(residual[prefix if prefix>=0 else tokens[0].start():tokens[-1].end()])
    # Prefer a longer matching label over a name contained inside it.
    for key,values in choices.items():
        choices[key]={name for name in values if not any(f" {name} " in f" {other} " for other in values if other!=name)}
    properties=schema["properties"]
    for key,values in choices.items():
        properties[key]={"enum":sorted(values) if len(values)==1 else [*sorted(values),None]}
    reference=bool(request.prior_scope and refers_back(text.strip()))
    properties["follow_up"]={"enum":[False,True] if reference else [False]}
    if not reference and not re.search(r"\b(?:projects?|operations?)\b",text):
        properties["metric"]["enum"]=[metric for metric in properties["metric"]["enum"]
                                      if not metric.startswith(("project","review_"))]
    days=re.search(r"\b(30|60|90|180)\s*[- ]?days?\b",question)
    properties["horizon"]={"enum":[int(days[1])] if days else [None]}
    words=normalized(question).split(maxsplit=2)
    if len(words)==3 and any(words[2] in values for values in choices.values()) and (
        words[0] in {"what","how"} and resembles_about(words[1]) or
        words[0] in {"and","same"} and words[1] in {"for","in"}
    ):
        # A scope-only fragment cannot introduce a different measure.
        properties["metric"]={"enum":["inherit"]}
    schema["required"]=["metric","follow_up",*(key for key,values in choices.items() if values),*(["horizon"] if days else [])]
    return schema,{key:sorted(values) for key,values in choices.items() if values}


def propose(tools,request):
    """Return a bounded proposal and proof of which model responded, or allow fallback."""
    from procureiq.api.generation import SLOTS, provider
    from procureiq.api.local_model import interpret_question, model_name

    if provider() != "Ollama" or not SLOTS.acquire(blocking=False):
        return None, {"status":"deterministic fallback"}
    model = model_name()
    try:
        # Prior filters are already validated by Request. No answers, documents,
        # private review records, credentials, or raw database data enter this prompt.
        context={"question":request.question,"selected_project":request.project_id,
                 "previous_scope":request.prior_scope.model_dump(mode="json",exclude_none=True) if request.prior_scope else None}
        schema,candidates=grounded_schema(tools,request)
        context["explicit_candidates"]=candidates
        raw, returned_model = interpret_question(context,model,PROMPT,schema)
        if returned_model != model:
            return None, {"status":"deterministic fallback"}
        try:
            proposal=ProposedIntent.model_validate_json(raw)
        except ValidationError:
            return None, {"status":"deterministic fallback","model":returned_model}
        return proposal,{"status":"structured interpretation","model":returned_model}
    except Exception:
        return None, {"status":"deterministic fallback"}
    finally:
        SLOTS.release()


MEASURES = {"knowledge":"knowledge", "detective":"detective", "policy":"policy", "quality":"quality",
            "median":"benchmark", "projects_approved":"project_approvals"}


def resolve(tools, request, proposed):
    """Validate the proposal against the question, canonical filters and tool capabilities."""
    # A model may label a pronoun-based follow-up as a fresh question.
    # Never expand an unresolved reference to the whole portfolio.
    if request.prior_scope is None:
        _, clarification = prepare_follow_up(request)
        if clarification:
            return request, "unsupported", None, clarification
    metric=proposed.metric
    review_objective=metric.removeprefix("review_") if metric.startswith("review_") else None
    if review_objective:
        metric="review"
    if metric=="inherit":
        if not request.prior_scope:
            return request,"unsupported",None,"What would you like me to count or measure for that scope?"
        metric=request.prior_scope.measure
    if proposed.follow_up and not request.prior_scope:
        return request,"unsupported",None,"What would you like me to count or measure for that scope?"
    if proposed.follow_up and not refers_back(normalized(request.question)):
        return request,"unsupported",None,"Is this a new question, or should I reuse the previous scope?"
    if metric=="project_count_ambiguous":
        return request,"unsupported",None,"Do you mean projects with contracts signed in that period, or projects approved by the World Bank Board in that period?"
    if metric in {"clarify","unsupported"} or proposed.unknown_scope:
        return request,"unsupported",None,"Could you clarify the measure or scope? I can check signed awards, notices, project dates or public procurement evidence."

    route="review_queue" if review_objective else MEASURES.get(metric,"analytics")
    measure=metric if route in {"analytics","benchmark","quality","project_approvals"} else None
    updates={}
    question=normalized(request.question)
    def fail(message):
        return request,route,measure,message

    def set_scope(field,value,neutral=None):
        current=getattr(request,field)
        if current not in (None,neutral,value) or field in updates and updates[field]!=value:
            raise ValueError(f"The question conflicts with the selected {field.replace('_key','').replace('_',' ')}. Which scope should I use?")
        updates[field]=value

    spans=proposed.model_dump(exclude_none=True,exclude={"metric","follow_up","horizon"})
    if any(f" {normalized(value)} " not in f" {question} " for key,value in spans.items()
           if not (key=="grouping" and value=="annual" and "annual" in question)):
        return fail("I could not confirm all interpreted filters in your question. Could you restate the scope?")

    try:
        if metric in {"contracts","projects_with_awards","projects_approved","award_value","median"} and re.search(
            r"\b(?:without|excluding|except|unapproved|unsigned)\b",question
        ):
            raise ValueError("This tool does not support excluding records that way. Which positive scope should I use?")
        if proposed.metric!="inherit" and metric=="projects_approved" and not re.search(r"\b(?:board|approv\w*|clearance)\b",question):
            raise ValueError("Do you mean projects approved by the Board, or projects with contracts signed in that period?")
        if proposed.metric!="inherit" and metric=="projects_with_awards" and not re.search(r"\b(?:sign\w*|awards?|award records)\b",question):
            raise ValueError("Do you mean projects with signed awards, or projects approved by the Board?")
        if metric=="contracts" and re.search(r"\b(?:distinct|different|unique) projects\b|\bproject counts?\b",question):
            raise ValueError("Are you counting projects, or the individual contracts they signed?")
        proposed_series=[key for key,pattern in SERIES.items() if re.search(pattern,request.question,re.I)]
        if len(proposed_series)>1:
            raise ValueError("Which single STEP award series should I use?")
        if proposed.award_series:
            selected=[key for key,pattern in SERIES.items() if re.search(pattern,proposed.award_series,re.I)]
            if len(selected)!=1:
                raise ValueError("Which STEP award series should I use?")
            set_scope("award_series",selected[0],"all_step")
        if proposed_series and updates.get("award_series")!=proposed_series[0]:
            raise ValueError("Could you confirm the requested STEP award series?")

        remaining=request.question.casefold()
        for pattern in SERIES.values():
            remaining=re.sub(pattern," ",remaining)
        dates, date_error=period(remaining)
        if date_error:
            raise ValueError(date_error)
        model_dates, model_date_error=period(proposed.date_scope.casefold()) if proposed.date_scope else ({},None)
        if model_date_error or dates!=model_dates:
            raise ValueError("Could you confirm the date range or specify the calendar or fiscal year?")
        for field,value in dates.items():
            set_scope(field,value)

        ids=set(re.findall(r"\bP[0-9]{6}\b",request.question.upper()))
        if ids and ids!={proposed.project_id}:
            raise ValueError("Which single project should I use?")
        if proposed.project_id:
            set_scope("project_id",proposed.project_id)

        if route in {"knowledge","detective"} and re.search(r"\b(?:this|selected|that) project\b",question) and not (
            request.project_id or proposed.project_id or proposed.follow_up and request.prior_scope.project_id
        ):
            raise ValueError("Which project should I look up? Select a project or include its ID.")

        analytical=route not in {"knowledge","detective","policy"}
        if analytical:
            names,geography=catalog(tools)
            scoped=named_filters(remaining,names,request)
            if scoped[2]:
                raise ValueError(scoped[2])
            for field,span in (
                ("geography",proposed.geography),("category",proposed.procurement_category),("method",proposed.method),
                ("sector",proposed.sector),("subsector",proposed.subsector),
            ):
                if not span:
                    continue
                options=names.get(normalized(span),set())
                if field=="geography":
                    options={pair for pair in options if pair[0] in {"region","country_key"}}
                    reporting={pair for pair in options if pair[0]=="region"}
                    if reporting and "geographic entity" not in question:
                        options=reporting
                    if not options:
                        key=INPUTS.get(span.casefold())
                        if key and any(item["key"]==key for item in geography["geography_options"]):
                            options={("country_key",key)}
                else:
                    options={pair for pair in options if pair[0]==field}
                if len(options)!=1:
                    raise ValueError(f"Which {field} did you mean? Choose a recognized value in Filters.")
                key,value=next(iter(options))
                if key=="subsector":
                    parent,value=value
                    set_scope("sector",parent)
                set_scope(key,value)
            if any(updates.get(field)!=value for field,value in scoped[0].items()):
                raise ValueError("I could not verify that the interpretation retained every requested filter. Could you restate the scope?")
            if re.search(r"\b(?:global(?:ly)?|worldwide|all countries|all regions)\b",question) and (
                request.country_key or request.region
            ):
                raise ValueError("The question requests global coverage but a geographic filter is selected. Which scope should I use?")
            tail=re.search(r"\b(?:in|across|within|under|for) (?:the )?([\w ]+)$",question)
            if tail:
                qualifier=tail[1].strip()
                recognized=any(qualifier.startswith(normalized(value)) for value in spans.values())
                generic=re.match(r"(?:this|that|selected|all|any|available|public|next|calendar|fiscal)\b",qualifier)
                if (not recognized and not generic and not qualifier[0].isdigit()
                    and not qualifier.startswith("fy") and not qualifier.startswith("project ")):
                    raise ValueError("I could not match the requested qualifier. Which geography, sector, or period should I use?")
        elif proposed.geography or dates:
            raise ValueError("This evidence search can be scoped to a project. Choose a project ID or ask for the analytical measure separately.")

        if proposed.grouping:
            group="year" if proposed.grouping=="annual" else GROUPS.get(normalized(proposed.grouping))
            if group is None:
                raise ValueError("Which supported grouping should I use?")
            set_scope("group_by",group,"total")
        if re.search(r"\b(?:by|per) (?:country|region|(?:fiscal |calendar )?year|(?:procurement )?(?:category|method)|review type)\b",question) and not proposed.grouping:
            raise ValueError("Could you confirm how the results should be grouped?")
        reviews=[key for key,pattern in REVIEW.items() if re.search(pattern,request.question,re.I)]
        if proposed.review_type:
            matching=[key for key,pattern in REVIEW.items() if re.search(pattern,proposed.review_type,re.I)]
            if len(matching)!=1:
                raise ValueError("Which review type should I use?")
            set_scope("review_type",matching[0])
        if reviews and reviews!=[updates.get("review_type")]:
            raise ValueError("Could you confirm the review type?")

        if proposed.metric=="inherit" and not updates:
            raise ValueError("Which new country, sector or period should I use for the follow-up?")
        inherit_previous(request.model_copy(update={"follow_up":proposed.follow_up or proposed.metric=="inherit"}),updates,metric)
        candidate=Request.model_validate({**request.model_dump(),**updates})
        if candidate.year and candidate.fiscal_year:
            raise ValueError("Choose either a calendar year or a fiscal year.")
        if candidate.start and candidate.end and candidate.start>candidate.end:
            raise ValueError("The start date must precede the end date.")
        if candidate.year or candidate.fiscal_year:
            year=candidate.year or candidate.fiscal_year
            first,last=(date(year,1,1),date(year,12,31)) if candidate.year else (date(year-1,7,1),date(year,6,30))
            if (candidate.start and candidate.start>last) or (candidate.end and candidate.end<first):
                raise ValueError("The requested year and selected signing dates do not overlap.")
        if analytical and candidate.country_key and candidate.region:
            from procureiq.api.read import geography_catalog

            effective=geography if candidate.award_series=="all_step" else geography_catalog(tools,candidate.award_series)
            if not any(item["key"]==candidate.country_key and candidate.region in item["regions"] for item in effective["geography_options"]):
                raise ValueError("The country and reporting region do not match for this award series.")

        if metric in {"contracts","projects_with_awards","award_value","median","suppliers"} and not tools.historical:
            raise ValueError("The validated STEP analytical release is unavailable.")
        if metric=="median" and candidate.project_id:
            raise ValueError("The median award tool uses a different project benchmark. Clear the project filter for an award median.")
        if metric=="notices" and (candidate.award_series!="all_step" or proposed_series or candidate.start or candidate.end or
            candidate.fiscal_year or candidate.review_type or candidate.group_by in {"review_type","fiscal_year"} or
            candidate.project_id and candidate.group_by!="total"):
            raise ValueError("Notices have a separate publication scope. Clear signing-date, review, or STEP-series filters.")
        if metric=="suppliers" and (candidate.award_series=="all_step" or candidate.group_by!="total"):
            raise ValueError("Choose one STEP series for a unique-supplier total. Supplier identities cannot be combined across series.")
        if metric in {"projects_approved","review"} and (
            candidate.category or candidate.method or candidate.review_type or candidate.award_series!="all_step" or candidate.start or candidate.end
        ):
            raise ValueError("Award filters do not apply to this project measure. Clear them before continuing.")
        if metric=="projects_approved" and candidate.group_by not in {"total","year","fiscal_year","region","country"}:
            raise ValueError("Board approvals can be grouped by calendar year, fiscal year, reporting region or country.")
        if metric=="quality":
            if (candidate.award_series=="historical_step" or candidate.start or candidate.end or candidate.year or
                candidate.fiscal_year or candidate.category or candidate.method or candidate.review_type or candidate.group_by!="total"):
                raise ValueError("The certified score covers current STEP only. See Data Quality for source-specific findings.")
            candidate=candidate.model_copy(update={"award_series":"current_step"})
        if metric=="review":
            if not review_objective or candidate.year or candidate.fiscal_year or candidate.group_by!="total":
                raise ValueError("Which Management Review objective and closing window should I use?")
            stated=re.search(r"\b(\d+)\s*[- ]?days?\b",request.question,re.I)
            if stated and proposed.horizon!=int(stated[1]) or proposed.horizon and not stated:
                raise ValueError("Choose a closing window of 30, 60, 90 or 180 days.")
            candidate=candidate.model_copy(update={"workspace":ReviewContext(
                kind="review",objective=review_objective,horizon=proposed.horizon or 180)})
        if metric in {"notices","suppliers","supplier_concentration","projects_with_awards"}:
            if request.metric not in ("awards",metric):
                raise ValueError("The selected measure conflicts with your question.")
            candidate=candidate.model_copy(update={"metric":metric})
        elif request.metric!="awards":
            raise ValueError("The selected measure conflicts with your question.")
    except (ValueError,ValidationError) as error:
        return fail("Could you confirm the metric and scope?" if isinstance(error,ValidationError) else str(error))
    return candidate,route,measure,None
