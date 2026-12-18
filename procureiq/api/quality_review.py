"""Actionable projections over certified flags and separately validated H2 facts."""
from typing import Annotated, Literal

from pydantic import Field, StringConstraints

from procureiq import award_scope
from procureiq.api.read import Filters
from procureiq.documents.workbench import dicts
from procureiq.geography import predicate
from procureiq.intelligence.followups import TAXONOMY
from procureiq.sectors import predicate as sector_predicate


class ReviewFilters(Filters):
    issue: Literal["financial", "notice_dates", "outdated", "missing"] | None = None
    record: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)] | None = None
    offset: int = Field(default=0, ge=0, le=100000)
    limit: int = Field(default=10, ge=1, le=30)


# A missing field and an orphan project link are labeled independently.
ACTIONS = {
    "unresolved_allocation": ("financial", "Supplier shares need reconciliation", "Reported value is held out of eligible totals.", "allocation reconciliation"),
    "invalid_chronology": ("notice_dates", "Notice dates are out of order", "The published sequence may distort deadline analysis.", "date semantics"),
    "stale_record": ("outdated", "Active project record is outdated", "The last reported update was over 365 days before retrieval.", "snapshot freshness"),
    "unknown_freshness": ("missing", "Project update date is unavailable", "Source freshness cannot be assessed.", "snapshot freshness"),
    "missing_identifier": ("missing", "Project identifier is missing or invalid", "The record cannot be linked to a public project.", "entity linkage"),
    "orphan_project": ("missing", "Project reference is absent from this snapshot", "The public project context could not be joined.", "entity linkage"),
    "missing_classification": ("missing", "Category or method is missing", "Classification-based analysis may omit this record.", "classification"),
    "missing_description": ("missing", "Description is missing", "The package can be harder to identify.", "entity linkage"),
    "historical_reference": ("missing", "Borrower contract reference is missing", "The published award is harder to trace to its package.", "entity linkage"),
    "historical_review": ("missing", "Review type is unknown", "Prior- and post-review comparisons need a confirmed type.", "classification"),
    "missing_contract_value": ("missing", "Allocation amount is missing", "The reported contract value cannot be reconciled.", "allocation reconciliation"),
}
HISTORICAL_ACTIONS = {
    "historical_reference": "Confirm the borrower reference in the original award or package record.",
    "historical_review": "Confirm prior or post review in the original source before using this award in a review-type comparison.",
}
REVIEW_LABELS = {1: "Check before using", 2: "Confirm before comparing", 3: "Follow up as needed", 4: "Source interpretation"}
ACTION_VALUES = ",".join(
    "(" + ",".join("'" + value.replace("'", "''") + "'" for value in (rule, *details))
    + f",{TAXONOMY[details[-1]][0]})" for rule, details in ACTIONS.items()
)

BASE = """
WITH historical_review AS (
    SELECT contract_id, MIN(source_row) AS source_row
    FROM history.silver.historical_award_context
    WHERE review_type='Unknown'
    GROUP BY contract_id
), candidates AS (
    SELECT q.entity_type,q.entity_id,q.rule_id,q.source_id,q.source_row,
           c.project_id,c.country_key,c.region,c.signing_date,c.reported_fiscal_year,'DS00005' AS dataset
    FROM quality.issues q JOIN gold.current_contracts c ON q.entity_id=c.contract_id
    WHERE q.entity_type='contract' AND q.rule_id IN
      ('unresolved_allocation','missing_identifier','orphan_project','missing_classification','missing_description','missing_contract_value')
    UNION ALL
    SELECT q.entity_type,q.entity_id,q.rule_id,q.source_id,q.source_row,
           n.project_id,n.country_key,n.region,NULL,NULL,'DS00979'
    FROM quality.issues q JOIN silver.notices n ON q.entity_id=n.notice_id
    WHERE q.entity_type='notice' AND q.rule_id IN
      ('invalid_chronology','missing_identifier','orphan_project','missing_classification','missing_description')
    UNION ALL
    SELECT q.entity_type,q.entity_id,q.rule_id,q.source_id,q.source_row,
           p.project_id,p.country_key,p.region,NULL,NULL,'Projects & Operations'
    FROM quality.issues q JOIN silver.projects p ON q.entity_id=p.project_id
    WHERE q.entity_type='project' AND q.rule_id IN ('stale_record','unknown_freshness')
    UNION ALL
    SELECT 'contract',c.contract_id,f.rule_id,c.source_id,
           CASE WHEN f.rule_id='historical_review' THEN hr.source_row ELSE c.source_row END,
           c.project_id,c.country_key,c.region,c.signing_date,c.reported_fiscal_year,'DS04691'
    FROM history.gold.historical_step_awards c LEFT JOIN historical_review hr USING (contract_id),
    LATERAL (VALUES
        ('unresolved_allocation',c.allocation_status='unequal_reported_shares'),
        ('missing_description',c.title IS NULL),
        ('historical_reference',c.reference IS NULL),
        ('historical_review',hr.source_row IS NOT NULL)
    ) f(rule_id,flagged) WHERE f.flagged
), source AS (
    SELECT source_id,source_url,retrieval_at,sha256 FROM bronze.sources
    UNION ALL SELECT source_id,source_url,retrieval_at,sha256 FROM history.bronze.sources
), scoped AS (
    SELECT c.*, p.project_name,s.source_url,s.retrieval_at,s.sha256,a.issue,a.label,a.impact,a.gap,a.priority
    FROM candidates c JOIN source s USING (source_id)
    LEFT JOIN silver.projects p USING (project_id)
    JOIN (VALUES {actions}) a(rule_id,issue,label,impact,gap,priority) USING (rule_id)
    WHERE {where}
)
"""


def review(tools, filters, cutoff=None):
    clauses, args = [], []
    if filters.award_series != "all_step":
        clauses.append("(c.entity_type <> 'contract' OR c.dataset = ?)")
        args.extend(award_scope.SERIES[filters.award_series])
    for value, clause in (
        (filters.project_id, "c.project_id = ?"),
        (filters.region, "c.region = lower(trim(?))"),
        (filters.fiscal_year, "(c.entity_type <> 'contract' OR c.reported_fiscal_year = ?)"),
        (filters.start, "(c.entity_type <> 'contract' OR c.signing_date >= ?)"),
        (filters.end, "(c.entity_type <> 'contract' OR c.signing_date <= ?)"),
        (cutoff, "s.retrieval_at <= ?"),
    ):
        if value is not None:
            clauses.append(clause)
            args.append(value)
    if filters.record:
        clauses.append("""(contains(lower(c.entity_id),lower(?)) OR contains(lower(c.project_id),lower(?))
                        OR contains(lower(p.project_name),lower(?)))""")
        args.extend([filters.record] * 3)
    with award_scope.connection(tools, remote=False) as db:
        for condition, values in (predicate("c.country_key", filters.country),
                                  sector_predicate(db, "c.project_id", filters.sector, filters.subsector)):
            clauses.append(condition)
            args.extend(values)
        sql = BASE.format(actions=ACTION_VALUES, where=" AND ".join(clauses))
        counts = dicts(db, sql + """SELECT issue,entity_type,COUNT(DISTINCT entity_id) AS records
            FROM scoped GROUP BY issue,entity_type ORDER BY issue,entity_type""", args)
        items = dicts(db, sql + """
            SELECT entity_type,entity_id,project_id,project_name,dataset,issue,
                   MIN(priority) AS priority, MIN(impact) AS impact,
                   LIST(DISTINCT label ORDER BY label) AS issues,
                   LIST(DISTINCT rule_id ORDER BY rule_id) AS rules,
                   LIST(STRUCT_PACK(rule_id:=rule_id, source_id:=source_id,source_row:=source_row,
                        source_url:=source_url,retrieval_at:=retrieval_at,sha256:=sha256,
                        origin:=CASE WHEN dataset='DS04691' THEN 'H2 historical source check' ELSE 'Certified flag' END)
                        ORDER BY rule_id,source_row) AS evidence
            FROM scoped WHERE (? IS NULL OR issue=?)
            GROUP BY entity_type,entity_id,project_id,project_name,dataset,issue
            ORDER BY priority,entity_type,entity_id,issue LIMIT ? OFFSET ?
        """, [*args, filters.issue, filters.issue, filters.limit + 1, filters.offset])
        financial_sources = dicts(db, sql + """SELECT dataset,COUNT(DISTINCT entity_id) AS records
            FROM scoped WHERE issue='financial' GROUP BY dataset ORDER BY dataset""", args)
    for item in items:
        item["review_label"] = REVIEW_LABELS[item["priority"]]
        item["actions"] = list(dict.fromkeys(
            HISTORICAL_ACTIONS.get(rule, TAXONOMY[ACTIONS[rule][-1]][2]) for rule in item.pop("rules")
        ))
        impact = item.pop("impact")
        item["why"] = ("Several fields or references need confirmation before analysis."
                       if len(item["issues"]) > 1 else impact)
    return {"cards": counts, "financial_sources": financial_sources, "items": items[:filters.limit],
            "next_offset": filters.offset + filters.limit if len(items) > filters.limit else None}
