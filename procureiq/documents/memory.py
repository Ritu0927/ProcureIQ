"""Extract scoped candidate observations and compare like-for-like reported claims."""
import itertools
import re
from collections import defaultdict

from procureiq.documents.chunk import key
from procureiq.documents.parse import normalized

PROCUREMENT = re.compile(r"procurement|bidding|tender|contract(?:ing|or|s)?\b|appels? d.offres|marchés? publics", re.I)
RULES = {
    "anticipated_risk": r"\brisk|\bchallenge",
    "specification_readiness": r"specification|terms of reference|technical design",
    "planning_problem": r"procurement plan|lack of planning|poor planning",
    "unrealistic_timeline": r"unrealistic|overoptimistic|optimistic timeline",
    "evaluation_bottleneck": r"(?:bid|proposal|evaluation).{0,36}(?:delay|lengthy)|delay.{0,36}evaluation",
    "document_revision": r"revis(?:ion|ed)|resubmi|amend",
    "market_constraint": r"competition|few bidders|market capacity|limited (?:market|interest)",
    "procurement_classification": r"procurement (?:method|category)|competitive bidding|direct selection",
    "capacity": r"capacity|staffing|qualified personnel|expertise",
    "contract_management": r"contract management|supervision|contractor performance",
    "implementation_bottleneck": r"bottleneck|implementation delay|procurement delay",
    "reported_delay_cause": r"delay.{0,120}(due to|because|resulted from|attribut)|(?:caused|led to).{0,90}delay",
    "success": r"successfully|completed on time|good practice|successful procurement",
    "mitigation": r"mitigat|risk response",
    "intervention": r"restructur|corrective action|introduced|capacity building|training|procurement support",
    "observed_outcome": r"was completed|were completed|was achieved|were achieved|met its target",
    "lesson": r"lessons? (?:learn|for)|lesson is|experience shows|should be considered",
    "financial_execution": r"disburse|cost overrun|financial management|exchange rate|budget",
    "procurement_complexity": r"complex|multiple contracts|number of packages",
}
PATTERNS = {name:re.compile(rule,re.I) for name,rule in RULES.items()}
AMOUNTS = re.compile(r"(?:(?:USD|US\$|EUR|€|SDR)\s*[\d,.]+(?:\s*(?:million|billion|thousand))?)",re.I)
DATE = re.compile(r"\b(?:20\d{2}-\d{2}-\d{2}|\d{1,2}[-/][A-Za-z]{3}[-/]20\d{2})\b")
RATINGS = re.compile(r"\b(highly satisfactory|moderately satisfactory|moderately unsatisfactory|highly unsatisfactory|unsatisfactory|satisfactory|not applicable)\b",re.I)
METRICS = {
    "completion_outcome_rating":r"(?:\boverall\s+)?\boutcome\s+(?:rating(?:\s+of)?|(?:of the project\s+)?is rated)",
    "implementation_progress_rating":r"overall implementation progress(?:\s*\(IP\))?",
    "pdo_rating":r"progress towards achievement of (?:the )?PDO",
}
PROSPECTIVE = {"PAD","PLAN","PPSD"}


def purpose(kind):
    return {"PAD":"appraisal_expectation","PLAN":"planning_or_plan_snapshot","PPSD":"planning_strategy",
            "ISR":"implementation_monitoring","ICR":"completion_self_evaluation",
            "ICRR":"independent_desk_review","PPAR":"independent_field_evaluation",
            "POLICY":"normative_text","SPD":"standard_template","GUIDANCE":"guidance"}.get(kind,"public_context")


def stage(category, kind):
    if category in {"evaluation_bottleneck","market_constraint"}:
        return "competition_evaluation"
    if category in {"contract_management","implementation_bottleneck","reported_delay_cause","financial_execution"}:
        return "implementation"
    if category in {"specification_readiness","planning_problem","anticipated_risk"}:
        return "planning_design"
    return {"PAD":"planning_design","PLAN":"planning_design","ISR":"implementation","ICR":"completion",
            "ICRR":"evaluation","PPAR":"evaluation"}.get(kind,"unknown")


def evidence_class(category, kind):
    if kind in PROSPECTIVE:
        return "reported_expectation"
    if category == "reported_delay_cause":
        return "reported_explanation"
    if category == "mitigation":
        return "reported_recommendation_or_action_candidate"
    if category == "lesson":
        return "retrospective_interpretation"
    return "reported_observation_candidate"


def extract(doc, units, sections):
    observations, claims = [], []
    headings = {row["id"]:row["title"] for row in sections}
    for unit in units:
        text = normalized(unit["text"])
        section = headings[unit["section_id"]]
        if len(text) < 20 or unit["kind"] in {"heading","annex"}:
            continue
        projects = doc["project_ids"]
        if len(projects) != 1:
            continue
        base = {"project_id":projects[0], "document_id":doc["document_id"], "version_id":doc["version_id"],
                "unit_id":unit["id"],"page":unit["page"],"section_id":unit["section_id"],"section":section,
                "publication_date":doc.get("publication_date"),"report_date":doc.get("document_date"),
                "source_kind":doc["kind"],"reporting_purpose":purpose(doc["kind"]),"source_url":doc["source_url"],
                "download_url":doc["download_url"],"known_at":doc["retrieved_at"]}
        if len(text) >= 55 and (PROCUREMENT.search(text) or PROCUREMENT.search(section)):
            for category, pattern in PATTERNS.items():
                if pattern.search(text):
                    observations.append({**base,"id":key(unit["id"],category),"category":category,
                        "procurement_stage":stage(category,doc["kind"]),"evidence_scope":"project",
                        "claim_class":evidence_class(category,doc["kind"]),"package_id":None,"contract_id":None,
                        "observation_date":None,"passage":unit["text"],"verification_status":"unreviewed_candidate",
                        "trigger":pattern.search(text).group(),"date_mentions":DATE.findall(text),
                        "amount_mentions":AMOUNTS.findall(text),"extraction_confidence":"heuristic_trigger"})
        for metric, pattern in METRICS.items():
            if metric == "completion_outcome_rating" and doc["kind"] not in {"ICR","ICRR","PPAR"}:
                continue
            if metric != "completion_outcome_rating" and doc["kind"] != "ISR":
                continue
            match = re.search(pattern,text,re.I)
            ratings = RATINGS.findall(text[match.end():match.end()+110]) if match else []
            if not ratings and doc["kind"] == "ICRR" and re.match(r"^Outcome\b",text):
                comparison = RATINGS.findall(text[:100])
                if len(comparison)==2:
                    ratings = comparison
            if ratings:
                value = ratings[-1] if doc["kind"] in {"ISR","ICRR"} else ratings[0]
                claims.append({**base,"id":key(unit["id"],metric),"metric":metric,
                   "value":value.lower(),"rating_mentions":[rating.lower() for rating in ratings],
                   "scope":"project","passage":unit["text"],"verification_status":"unreviewed_candidate"})
    return observations, claims


def compare_claims(claims):
    groups = defaultdict(dict)
    for claim in claims:
        key_fields = claim["project_id"], claim["metric"], claim["scope"]
        doc_value = claim["version_id"],claim["value"]
        groups[key_fields].setdefault(doc_value,claim)
    pairs = []
    for group in groups.values():
        for left, right in itertools.combinations(group.values(),2):
            if left["version_id"] == right["version_id"] or left["value"] == right["value"]:
                continue
            first, second = sorted((left,right),key=lambda row:(row["report_date"] or "",row["version_id"]))
            if first["metric"] == "completion_outcome_rating":
                classification = "cross_authority_rating_difference"
            elif first["report_date"] != second["report_date"]:
                classification = "different_reporting_dates_change_or_difference"
            else:
                classification = "same_date_rating_difference_candidate"
            pairs.append({"id":key(first["id"],second["id"]), "project_id":first["project_id"],"metric":first["metric"],
                "left_id":first["id"],"right_id":second["id"],"classification":classification,
                "verification_status":"unreviewed_candidate","known_at":max(first["known_at"],second["known_at"])})
    return pairs


def plan_facts(doc, units, sections):
    """Keep comparable rows only when the plan explicitly labels the activity reference."""
    if doc["kind"] != "PLAN" or len(doc["project_ids"]) != 1:
        return []
    headings = {r["id"]:r["title"] for r in sections}
    outcomes = []
    for unit in units:
        rows = unit.get("cells") or []
        if len(rows) < 2:
            continue
        header_index, reference, headers = None, None, None
        for index, row in enumerate(rows[:4]):
            simplified = [normalized(c or "").lower() for c in row]
            candidate = next((i for i,name in enumerate(simplified)
                              if re.search(r"activity\s*reference|contract\s*ref\.",name)),None)
            if candidate is not None:
                header_index, reference, headers = index, candidate, simplified
                break
        if reference is None:
            continue
        fields = {i:field for i,name in enumerate(headers) if i != reference
                  for field,regex in {"procurement_method":r"procurementmethod|procumethod|selectmethod|^method$",
                     "estimated_amount":r"estimatedamount","activity_status":r"processstatus|^status$",
                     "planned_timeline":r"planned|bidopening|dateofcontract",
                     "scope_specification":r"description","market_approach":r"marketapproach"}.items()
                  if re.search(regex,re.sub(r"[\s.]","",name))}
        for index,row in enumerate(rows[header_index+1:],header_index+1):
            if len(row) <= reference:
                continue
            raw_ref = normalized(row[reference] or "").split(" / ",1)[0].replace("- ", "-").strip()
            if not re.fullmatch(r"[\w.-]{3,}(?:[-/][\w.-]+)+",raw_ref):
                continue
            for col,field in fields.items():
                if col < len(row) and normalized(row[col] or ""):
                    if field == "estimated_amount" and not re.search(r"US\$|USD|EUR|SDR|€",headers[col],re.I):
                        continue
                    outcomes.append({"id":key(unit["id"],index,col),"project_id":doc["project_ids"][0],
                        "version_id":doc["version_id"],"unit_id":unit["id"],"page":unit["page"],
                        "section":headings[unit["section_id"]],"reference":raw_ref,"metric":field,
                        "column_label":headers[col],"value":row[col],"document_date":doc.get("document_date"),
                        "publication_date":doc.get("publication_date"),"known_at":doc["retrieved_at"],
                        "source_url":doc["source_url"],"verification_status":"unreviewed_candidate"})
    return outcomes


def compare_plans(facts):
    groups = defaultdict(dict)
    for fact in facts:
        group = tuple(fact[field] for field in ("project_id","reference","metric","column_label"))
        groups[group].setdefault((fact["version_id"],normalized(fact["value"]).casefold()),fact)
    output = []
    for items in groups.values():
        for left,right in itertools.combinations(items.values(),2):
            if left["version_id"]==right["version_id"] or normalized(left["value"]).casefold()==normalized(right["value"]).casefold():
                continue
            a,b = sorted((left,right),key=lambda row:(row["document_date"] or "",row["version_id"]))
            output.append({"id":key(a["id"],b["id"]),"project_id":a["project_id"],"metric":a["metric"],
                "left_id":a["id"],"right_id":b["id"],
                "classification":"dated_plan_change_or_difference" if a["document_date"] != b["document_date"] else "same_date_difference_candidate",
                "verification_status":"unreviewed_candidate","known_at":max(a["known_at"],b["known_at"])})
    return output
