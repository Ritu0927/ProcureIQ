"""Consolidate source flags into specialist-review requests without dropping provenance."""
from procureiq.documents.workbench import dicts

# Priority expresses the next review action, not evidence of procurement risk.
TAXONOMY = {
    "allocation reconciliation": (1, "Eligible reported financial totals", "Check published supplier shares before aggregating or request authorized records.",
        ("unresolved_allocation","missing_contract_value","invalid_contract_value","duplicate_award_key")),
    "date semantics": (1, "Date-based analysis", "Compare source dates and identify the fields relevant to this record's stage.",
        ("invalid_date","invalid_chronology")),
    "classification": (2, "Category and method analytics", "Check the publisher category and method; keep candidate links unverified.",
        ("missing_classification","conflicting_classification","candidate_classification_difference")),
    "entity linkage": (3, "Package and project linkage", "Review candidate references or lot identifiers where needed for the decision.",
        ("orphan_project","missing_identifier","unmatched_record","rejected_only","multiple_candidate_contracts",
         "ambiguous_relationship","no_verified_relationship","missing_description")),
    "snapshot freshness": (3, "Current status assessment", "Check for a newer public project record or ask the responsible custodian.",
        ("stale_record","unknown_freshness","future_board_date")),
    "supporting row identity": (3, "Supporting-record deduplication", "Review all candidate duplicate rows in their publisher context.",
        ("unproven_child_key",)),
    "same-day notice": (4, "Notice date interpretation", "Review notice stage before interpreting the same-day flag as a deadline.",
        ("same_day_notice",)),
}
_RULES = {rule:gap for gap, entry in TAXONOMY.items() for rule in entry[3]}
# Only shipped rule IDs and labels are interpolated here. User filters are bound.
_CASE = "CASE q.rule_id " + " ".join(f"WHEN '{rule}' THEN '{gap}'" for rule,gap in _RULES.items()) + " ELSE q.rule_id END"
_CTE = f"""WITH source AS (
    SELECT q.*,coalesce(q.entity_id,q.source_id || ':' || q.source_row::VARCHAR) entity_key,
        CASE WHEN q.entity_type IN ('project','project_theme','project_location','project_financer')
             THEN regexp_extract(q.entity_id,'^P[0-9]{{6}}',0)
             ELSE coalesce(c.project_id,n.project_id,l.project_id) END project_id,
        CASE WHEN q.entity_type='contract' THEN q.entity_id
             WHEN q.entity_type IN ('allocation','candidate_link') THEN split_part(q.entity_id,'/',1) END contract_id,
        {_CASE} gap, s.retrieval_at,s.source_url,s.sha256
    FROM quality.issues q JOIN bronze.sources s USING(source_id)
    LEFT JOIN silver.contracts c ON c.contract_id=CASE WHEN q.entity_type IN ('contract','allocation','candidate_link') THEN split_part(q.entity_id,'/',1) END
    LEFT JOIN silver.notices n ON n.notice_id=CASE WHEN q.entity_type='notice' THEN q.entity_id END
    LEFT JOIN silver.legacy_contract_awards l ON l.legacy_award_id=CASE WHEN q.entity_type='legacy_award' THEN q.entity_id END
    WHERE (? IS NULL OR q.rule_id=?) AND (? IS NULL OR s.retrieval_at<=?)
), scoped AS (
    SELECT * FROM source WHERE (? IS NULL OR project_id=?) AND (? IS NULL OR contract_id=?)
), grouped AS (
    SELECT entity_type,entity_key,project_id,contract_id,gap,count(*) flag_count,
           list(DISTINCT rule_id ORDER BY rule_id) rule_ids,list(DISTINCT dimension ORDER BY dimension) categories,
           min(source_id) source_id, min(source_url) source_url, max(retrieval_at) retrieval_at,min(sha256) sha256
    FROM scoped GROUP BY ALL
)"""
_PRIORITY = "CASE gap " + " ".join(f"WHEN '{gap}' THEN {details[0]}" for gap,details in TAXONOMY.items()) + " ELSE 3 END"


def params(rule=None, cutoff=None, project=None, contract=None):
    return [value for value in (rule,cutoff,project,contract) for _ in range(2)]


def summary(db, rule=None):
    totals=dicts(db,_CTE+""" SELECT count(*) grouped_requests,sum(flag_count) source_flags,
        count(DISTINCT project_id) known_projects,count(DISTINCT contract_id) known_contracts,
        count(*) FILTER(WHERE project_id IS NULL OR project_id='') unmapped_requests,
        count(*) FILTER(WHERE flag_count>1) bundled_requests
        FROM grouped""",params(rule))[0]
    totals["source_flags"]=int(totals["source_flags"] or 0)
    return totals


def groups(db, *, rule=None, cutoff=None, project=None, contract=None, limit=20, offset=0):
    rows=dicts(db,_CTE+f""" SELECT *,{_PRIORITY} priority FROM grouped
        ORDER BY priority,flag_count DESC,entity_type,entity_key,gap LIMIT ? OFFSET ?""",params(rule,cutoff,project,contract)+[limit,offset])
    for row in rows:
        _,capability,action,_=TAXONOMY.get(row["gap"],(3,"Source interpretability","Review source flags.",()))
        row.update(affected_capability=capability,follow_up=action)
    return rows


def originals(db, entity_type, entity_key, gap, *, rule=None, offset=0, limit=20):
    rows=dicts(db,_CTE+""" SELECT entity_type,entity_id,project_id,contract_id,rule_id,dimension,recommendation,
        source_id,source_row,source_url,retrieval_at
        FROM scoped WHERE entity_type=? AND entity_key=? AND gap=?
        ORDER BY source_id,source_row,rule_id LIMIT ? OFFSET ?""",
        params(rule)+[entity_type,entity_key,gap,limit+1,offset])
    return {"items":rows[:limit],"next_offset":offset+limit if len(rows)>limit else None}
