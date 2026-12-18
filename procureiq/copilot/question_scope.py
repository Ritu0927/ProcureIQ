"""Resolve supported analytical questions against the same filters used by the portfolio."""
from collections import defaultdict
from datetime import date
import re
import unicodedata

from procureiq import award_scope
from procureiq.geography import INPUTS


def normalized(text):
    folded = unicodedata.normalize("NFKD", text.casefold())
    return re.sub(r"\W+", " ", "".join(char for char in folded if not unicodedata.combining(char))).strip()


def catalog(tools):
    # Load reference labels from the retained releases, regardless of SQL execution mode.
    from procureiq.api import read

    geography = read.geography_catalog(tools)
    names = defaultdict(set)

    def add(field, value, *labels):
        for label in labels:
            if label and len(normalized(label)) > 2:
                names[normalized(label)].add((field, value))

    for entity in geography["geography_options"]:
        if entity["kind"] != "unknown":
            add("country_key", entity["key"], entity["label"])
    countries = {entity["key"] for entity in geography["geography_options"] if entity["kind"]=="country"}
    for alias,key in INPUTS.items():
        if key in countries and len(alias)>3:
            add("country_key",key,alias)
    for key, label in geography["region_labels"].items():
        if key != "other":
            add("region", key, label)
    for item in read.sectors(tools)["classifications"]:
        sector = item["sector"]
        if not sector or ":" in sector:
            continue
        add("sector", sector, item["sector_name"])
        if item["subsector"] and item["subsector_name"] and ":" not in item["subsector"]:
            add("subsector", (sector, item["subsector"]), item["subsector_name"])
    if tools.historical:
        with award_scope.connection(tools, remote=False) as db:
            for category, method in db.execute(
                "SELECT DISTINCT category,method FROM history.gold.combined_step_awards"
            ).fetchall():
                add("category", category, category)
                add("method", method, method)
    return names, geography


GROUPS = {"calendar year": "year", "year": "year", "fiscal year": "fiscal_year",
          "region": "region", "country": "country", "category": "category",
          "procurement category": "category", "method": "method", "procurement method": "method",
          "review type": "review_type"}
SERIES = {
    "current_step": r"\b(?:current step|ds00005|fy\s*2020\s+onwards?)\b",
    "historical_step": r"\b(?:historical step|ds04691|fy\s*2017\s*(?:–|-|to|through)\s*(?:fy\s*)?2019)\b",
    "all_step": r"\b(?:combined step|all step|fy\s*2017\s+onwards?)\b",
}
REVIEW = {"Prior": r"\bprior[ -]review(?:ed)?\b", "Post": r"\bpost[ -]review(?:ed)?\b",
          "Unknown": r"\b(?:unknown|unclassified)[ -]review(?: type)?\b"}
UNSUPPORTED = re.compile(
    r"\b(?:amendments?|cancellations?|re.?biddings?|invoices?|payments?|expenditure|spend|"
    r"disbursements?|tender duration|award duration|(?:average|mean|median) (?:time|duration)|"
    r"success rate|beneficiaries|contractors?|tenders?|bids?|projects?)\b", re.I,
)
COUNT = r"\b(?:how many|count|number of|total|tally)\b"


AWARD_STATISTICS = r"\b(?:minimum|maximum|mean|average|median|lowest|highest)\b"


def asks_award_statistics(question):
    if not re.search(r"\b(?:awards?|contracts?)\b", question, re.I):
        return False
    return bool(re.search(r"\bbenchmarks?\b", question, re.I)
                or (re.search(AWARD_STATISTICS, question, re.I)
                    and re.search(r"\b(?:values?|amounts?|allocations?)\b", question, re.I)))



def analytical_intent(question, routed, request):
    """Return the approved workflow and the requested answer measure."""
    if routed == "quality" or re.search(r"\binformation reliability\b", question):
        return "quality", "quality"
    if routed not in {"analytics", "benchmark", "unsupported"}:
        return routed, None
    if request.metric == "supplier_concentration" or re.search(r"\bsupplier concentration\b", question):
        return "analytics", "supplier_concentration"
    notices = bool(re.search(r"\bnotices?\b", question))
    contracts = bool(re.search(r"\b(?:contracts?|awards?)\b", question))
    if notices and contracts:
        return "unsupported", None
    if request.metric == "notices" and contracts:
        return "unsupported", None
    if request.metric == "notices" or notices:
        return ("analytics", "notices") if re.search(COUNT + r"|\b(?:trend|published|publication)\b", question) else ("unsupported", None)
    if re.search(r"\bsuppliers?\b", question):
        return ("analytics", "suppliers") if re.search(COUNT + r"|\b(?:unique|distinct)\b", question) else ("unsupported", None)
    if routed == "benchmark" and (request.project_id or re.search(r"\bp[0-9]{6}\b",question)) and "median" not in question:
        return "benchmark", None
    if routed == "benchmark" or asks_award_statistics(question) or (contracts and re.search(r"\bmedian\b", question)):
        return "benchmark", "median"
    if contracts and re.search(r"\b(?:values?|amounts?) of\b", question):
        return "analytics", "award_value"
    if re.search(r"\b(?:award|contract|allocation) (?:values?|amounts?)\b|\b(?:financial exposure|eligible (?:reported )?(?:award )?allocations?)\b", question):
        return "analytics", "award_value"
    if contracts and re.search(COUNT + r"|\b(?:signed|trend)\b", question) or re.search(r"\bannual trends?\b", question):
        return "analytics", "contracts"
    return "unsupported", None


def period(question):
    """Parse ISO ranges, inclusive calendar year ranges, or a fiscal/calendar year."""
    iso = re.findall(r"\b\d{4}-\d{2}-\d{2}\b", question)
    if iso:
        try:
            first, last = map(date.fromisoformat, iso) if len(iso) == 2 else (None, None)
        except ValueError:
            first = last = None
        if first and first <= last and re.search(r"\b(?:from|between|through|to|and)\b", question):
            if not re.search(r"\b(?:19|20)\d{2}\b", re.sub(r"\d{4}-\d{2}-\d{2}", "", question)):
                return {"start": first, "end": last}, None
        return {}, "Please give an unambiguous start and end date in YYYY-MM-DD format."
    if re.search(r"\b(?:in|during|on|from)\s+\d{1,3}\b|\b(?:19|20)\d{2}[–/-]\d{2}\b|\d{1,2}/\d{1,2}|\b(?:q[1-4]|quarter|last year|this year|last month|this month|yesterday|today|since|before|after|until)\b|"
                 r"\b(?:january|february|march|april|may|june|july|august|september|october|november|december)\s+\d", question):
        return {}, "Specify a calendar year, fiscal year or two ISO dates to clarify the time period."
    fiscal = re.findall(r"\b(?:fy|fiscal year)\s*((?:20)\d{2})\b", question)
    remaining = re.sub(r"\b(?:fy|fiscal year)\s*20\d{2}\b", "", question)
    years = re.findall(r"\b(?:19|20)\d{2}\b", remaining)
    if len(fiscal) == 1 and not years:
        return {"fiscal_year": int(fiscal[0])}, None
    if not fiscal and len(years) == 1 and int(years[0]) >= 2000:
        return {"year": int(years[0])}, None
    if not fiscal and len(years) == 2 and re.search(r"\b(?:from|between|through|to)\b|\d[–-]\d", question):
        start, end = map(int, years)
        if 2000 <= start <= end:
            return {"start": date(start, 1, 1), "end": date(end, 12, 31)}, None
    if years or fiscal or re.search(r"\bfy\s*\d", question):
        return {}, "Clarify the period using one calendar year, one fiscal year or an explicit date range."
    return {}, None


def named_filters(text, names, request):
    """Prefer the longest exact reference label. Reject unresolved taxonomy ambiguity."""
    matches = defaultdict(set)
    remainder = " " + normalized(text) + " "
    for name in sorted(names, key=len, reverse=True):
        token = " " + name + " "
        if token not in remainder:
            continue
        options = names[name]
        if name in {"other", "general", "unknown"} or (name=="world" and not re.search(r"\bgeographic (?:entity|scope)\b",text)):
            continue
        # A reporting-region name defaults to the Region filter. A geographic
        # aggregate carrying that same label is a separate source population.
        regional = {option for option in options if option[0]=="region"}
        if regional:
            if re.search(r"\bgeographic (?:entity|scope)\b",text):
                options=options-regional
                if not options:
                    return {},remainder,"No geographic entity matches that reporting-region name."
            else:
                options=regional
        for field, value in options:
            matches[field].add(value)
        remainder = remainder.replace(token, " ")
    filters = {}
    if "subsector" in matches:
        parents = matches.get("sector") or ({request.sector} if request.sector else set())
        possible = {(parent, child) for parent, child in matches["subsector"] if not parents or parent in parents}
        if len(possible) != 1:
            return {}, remainder, "The subsector is ambiguous. Select its parent sector and subsector."
        parent, child = next(iter(possible))
        filters.update(sector=parent, subsector=child)
    for field, values in matches.items():
        if field == "subsector":
            continue
        if len(values) != 1:
            return {}, remainder, f"More than one {field.replace('_key','')} matches. Select one in Filters."
        filters[field] = next(iter(values))
    return filters, remainder, None


FOLLOW_UP = {
    "contracts": "Count signed contracts",
    "award_value": "Total eligible reported award value",
    "median": "Median eligible reported award value",
    "notices": "Count published procurement notices",
    "suppliers": "Count unique suppliers",
    "projects_approved": "Count projects with Board approval",
    "projects_with_awards": "Count distinct projects with signed awards",
}


def resembles_about(word):
    """Accept one edit in the follow-up cue, never in a scope value."""
    target = "about"
    word = word.casefold()
    if len(word) == len(target):
        differences = [i for i, (left, right) in enumerate(zip(word, target)) if left != right]
        if len(differences) <= 1:
            return True
        if len(differences) == 2:
            first, last = differences
            return last == first + 1 and word[first:last+1] == target[first:last+1][::-1]
    elif abs(len(word) - len(target)) == 1:
        longer, shorter = sorted((word, target), key=len, reverse=True)
        return any(longer[:i] + longer[i+1:] == shorter for i in range(len(longer)))
    return False


def prepare_follow_up(request):
    question = request.question
    cue = re.match(r"(?i)^(?:what|how)\s+([a-z]+)\s+(.+?)\s*\??$", question)
    next_scope = cue if cue and resembles_about(cue[1]) else None
    reference = re.search(r"\b(?:their|those|these|them)\b|^how many were\b",question,re.I)
    if not (next_scope or reference):
        return request.model_copy(update={"follow_up":False}), None
    if request.prior_scope is None:
        return request, "What would you like me to count or measure? For example, ask how many contracts were signed in a country."
    if next_scope:
        tail=next_scope[2].strip(" ?")
        if not tail or re.fullmatch(r"them|it|those|the same|that|this",tail,re.I):
            return request, "Name the country, sector or time period you want to use for this follow-up."
        question=f"{FOLLOW_UP[request.prior_scope.measure]} in {tail}"
    else:
        # Resolve omitted nouns only for a verified award cohort. Keep the
        # remaining qualifiers for the same scope checks as a full question.
        if request.prior_scope.measure in {"contracts", "award_value", "median"}:
            question = re.sub(r"\btheir ((?:total |reported )?)(values?|amounts?)\b",
                              r"the \1award \2", question, flags=re.I)
            if not re.search(r"\b(?:contracts?|awards?|notices?|suppliers?|projects?)\b", question, re.I):
                question = re.sub(r"^how many (?:of them )?were\b", "How many contracts were",
                                  question, flags=re.I)
        question=re.sub(r"\btheir\b","the",question,flags=re.I)
        question=re.sub(r"\b(?:those|these)\b","the",question,flags=re.I)
    return request.model_copy(update={"question":question,"follow_up":True}),None


def inherit_previous(request, updates, measure):
    if not request.follow_up or request.prior_scope is None:
        return
    previous=request.prior_scope.model_dump(exclude_none=True,exclude={"measure"})
    if measure=="notices":
        for field in ("award_series","start","end","fiscal_year","review_type"):
            previous.pop(field,None)
    if {"year","fiscal_year","start","end"} & updates.keys():
        for field in ("year","fiscal_year","start","end"):
            previous.pop(field,None)
    if "sector" in updates:
        previous.pop("subsector",None)
    if "country_key" in updates:
        previous.pop("region",None)
    if "region" in updates:
        previous.pop("country_key",None)
    if re.search(r"\b(?:global(?:ly)?|worldwide|all countries|all regions)\b",request.question,re.I):
        previous.pop("country_key",None)
        previous.pop("region",None)
    for field,value in previous.items():
        current=getattr(request,field)
        if field not in updates and (current is None or field=="award_series" and current=="all_step"):
            updates[field]=value


def interpret(tools, request, routed):
    question = request.question.casefold()
    intent, measure = analytical_intent(question, routed, request)
    if measure is None:
        return request, intent, None, None
    updates = {}
    problem = None
    if re.search(r"\b(?:legacy|prior.reviewed legacy|ds01004)\b", question):
        problem = "Legacy prior-reviewed rows are separate from STEP analytics. Use Project Investigation to inspect those awards."
    if intent in {"analytics", "benchmark"}:
        if "%" in question or re.search(r"\b(?:average|mean|minimum|maximum|percentile|percentage|ratio|share|why|compare|top)\b", question):
            if measure != "supplier_concentration" and not (
                measure == "median" and "%" not in question
                and not re.search(r"\b(?:percentile|percentage|ratio|share|why|compare|top)\b", question)
            ):
                problem = "That calculation or comparison is not supported by this question format. Ask for a count, eligible award total or median."

    def set_filter(field, value, neutral=None):
        nonlocal problem
        inherited = getattr(request, field)
        if inherited not in (None, neutral, value) or field in updates and updates[field]!=value:
            problem = f"The question conflicts with the selected {field.replace('_key','').replace('_',' ')}. Change Filters or revise the question."
        else:
            updates[field] = value

    series = [key for key, pattern in SERIES.items() if re.search(pattern, question)]
    if len(series) > 1:
        problem = "Select one award series before asking for a result."
    elif series:
        set_filter("award_series", series[0], "all_step")
    for pattern in SERIES.values():
        question = re.sub(pattern, " ", question)

    dates, date_problem = period(question)
    problem = problem or date_problem
    for field, value in dates.items():
        set_filter(field, value)
    if (updates.get("year", request.year) and updates.get("fiscal_year", request.fiscal_year)):
        problem = "Choose either a calendar year or a fiscal year."
    start, end = updates.get("start",request.start), updates.get("end",request.end)
    if start and end and end < start:
        problem = "Choose a signing-date range whose start precedes its end."
    year = updates.get("year",request.year)
    fiscal_year = updates.get("fiscal_year",request.fiscal_year)
    if year or fiscal_year:
        first = date(year,1,1) if year else date(fiscal_year-1,7,1)
        last = date(year,12,31) if year else date(fiscal_year,6,30)
        if (start and start > last) or (end and end < first):
            problem = "The requested year and selected signing dates do not overlap."

    group_pattern = r"\bby (" + "|".join(sorted(GROUPS,key=len,reverse=True)) + r")\b"
    groups = {GROUPS[name] for name in re.findall(group_pattern, question)}
    if re.search(r"\bannual trends?\b", question):
        groups.add("year")
    if len(groups) > 1:
        problem = "Choose one grouping for the result."
    elif groups:
        set_filter("group_by", next(iter(groups)), "total")
    question = re.sub(group_pattern, " ", question)
    reviews = [key for key, pattern in REVIEW.items() if re.search(pattern, question)]
    if len(reviews) > 1:
        problem = "Choose one review type."
    elif reviews:
        set_filter("review_type", reviews[0])
    for pattern in REVIEW.values():
        question = re.sub(pattern, " ", question)

    if re.search(r"\bin (?:the )?world\b",question) and not re.search(r"\bgeographic (?:entity|scope)\b",question):
        problem = "Do you mean all reporting geographies or the publisher's World geographic entity? Use worldwide for all geographies."
    if re.search(r"\b(?:global(?:ly)?|worldwide|all countries|all regions)\b",question) and (
        request.country_key or request.region
    ):
        problem = "The question requests global coverage but Filters select a geography. Clear the geographic filters to continue."
    if not problem:
        names, geography = catalog(tools)
        available={item["key"] for item in geography["geography_options"]}
        for match in re.finditer(r"(?i:\b(?:in|for|country)\s+)([A-Z]{2,3})\b",request.question):
            key=INPUTS.get(match.group(1).casefold())
            if key in available and key.startswith("country:"):
                set_filter("country_key",key)
                question=re.sub(r"\b"+match.group(1).casefold()+r"\b"," ",question,count=1)
        filters, remainder, ambiguity = named_filters(question, names, request)
        problem=problem or ambiguity
        for field, value in filters.items():
            set_filter(field, value)
        other = UNSUPPORTED.search(remainder)
        if other and not (other[0].casefold().startswith("project") and re.search(r"\b(?:project\s+p[0-9]{6}|all projects)\b", question)):
            problem = "That measure is outside the supported award, notice and source-scoped supplier analytics."
        # Bounded grammar: leftover qualifiers could materially alter the query.
        allowed = re.compile(
            r"\b(?:a|an|as|at|by|on|in|across|within|under|for|of|the|and|to|from|through|between|"
            r"me|please|tell|give|show|what|which|are|is|was|were|has|have|been|did|we|can|you|how|many|"
            r"all|worldwide|world|globally|global|calendar|fiscal|year|years|yearly|fy|fy\d{4}|country|region|project|projects|p\d{6}|"
            r"step|award|awards|contracts|contract|notices|notice|data|information|quality|reliability|procurement|usd|"
            r"signed|signing|awarded|during|published|publication|reported|recorded|public|records|record|amounts?|values?|"
            r"eligible|allocations?|financial|exposure|median|minimum|maximum|mean|average|lowest|highest|benchmarks?|comparables?|trends?|annual|"
            r"count|counts|number|total|tally|suppliers?|unique|distinct|concentration|dollars?|sector|subsector|category|method|geographic|entity|scope|\d+)\b"
        )
        if not problem and allowed.sub("",re.sub(r"\ball (?:countries|regions)\b"," ",remainder)).strip():
            problem = "A requested qualifier could not be matched. Choose a recognized filter or rephrase the metric and scope."
        inherit_previous(request,updates,measure)
        country = updates.get("country_key",request.country_key)
        region = updates.get("region",request.region)
        series_key = updates.get("award_series",request.award_series)
        if country and region and not problem:
            from procureiq.api.read import geography_catalog

            effective_geo = geography if series_key == "all_step" else geography_catalog(tools, series_key)
            if not any(item["key"] == country and region in item["regions"] for item in effective_geo["geography_options"]):
                problem = "The selected geography and reporting region do not match in this award series."

    candidate=request.model_copy(update=updates)
    if measure in {"notices", "suppliers", "supplier_concentration"}:
        candidate=candidate.model_copy(update={"metric":measure})
    elif request.metric!="awards":
        problem = "The question and selected measure conflict."
    if measure == "notices" and (series or candidate.award_series!="all_step" or candidate.start or candidate.end
        or candidate.fiscal_year or candidate.review_type or candidate.group_by in {"fiscal_year","review_type"}
        or (candidate.project_id and candidate.group_by!="total")):
        problem = "Notices use publication dates and a separate source. Clear award-series, signing-date or review filters and choose a supported publication-year grouping."
    if measure == "suppliers" and (candidate.award_series=="all_step" or candidate.group_by!="total" or not tools.historical):
        problem = "Unique supplier counts require one STEP award series and a total. Choose current or historical STEP. Cross-series supplier identity is unverified."
    if measure == "median" and (candidate.project_id or re.search(r"\bproject\s+p[0-9]{6}\b",question)):
        problem = "The benchmark tool uses a different project-specific comparison. Clear the project filter for a scoped award median."
    if measure == "quality" and (re.search(r"\b(?:notices?|amendments?|suppliers?)\b",question) or candidate.award_series=="historical_step" or dates or candidate.start or candidate.end
        or candidate.year or candidate.fiscal_year or candidate.category or candidate.method or candidate.review_type
        or candidate.group_by!="total"):
        problem = "Comparable contract reliability is unavailable for that scope. The certified score covers current STEP only. See Data Quality for source-specific findings."
    elif measure=="quality":
        candidate=candidate.model_copy(update={"award_series":"current_step"})
    return candidate,intent,measure,problem
