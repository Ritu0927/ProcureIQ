"""Approved read-only queries for the workspace UI."""
from datetime import date
from decimal import Decimal
import json
import re
from pathlib import Path
from typing import Annotated, Literal

import duckdb
from pydantic import Field, model_validator

from procureiq import award_scope as history
from procureiq.copilot.schema import ProjectID, StrictModel, Text
from procureiq.documents.workbench import dicts
from procureiq.intelligence.followups import groups, summary
from procureiq.sectors import catalog as sector_catalog, predicate as sector_predicate
from procureiq.geography import geography, group_label, predicate, region_label


class Filters(StrictModel):
    award_series: history.AwardSeries = "all_step"
    review_type: Literal["Prior", "Post", "Unknown"] | None = None
    region: Text | None = None
    country: Text | None = None
    sector: Text | None = None
    subsector: Text | None = None
    category: Text | None = None
    method: Text | None = None
    project_id: ProjectID | None = None
    fiscal_year: int | None = Field(default=None, ge=2000, le=2100)
    start: date | None = None
    end: date | None = None

    @model_validator(mode="after")
    def valid_range(self):
        if self.start and self.end and self.end < self.start:
            raise ValueError("End date must follow the start date")
        if self.subsector and not self.sector:
            raise ValueError("Select a sector before a subsector")
        return self


def geography_options(db, source="FROM gold.current_contracts", params=()):
    entries = {}
    for key, region in db.execute(f"SELECT DISTINCT country_key,region {source}", params).fetchall():
        entity = geography(key)
        entry = entries.setdefault(entity.key, {
            "key": entity.key, "label": entity.label, "kind": entity.kind,
            "regions": set(), "source_keys": set(),
        })
        if region is not None:
            entry["regions"].add(region)
        if key is not None:
            entry["source_keys"].add(key)
    for entry in entries.values():
        for field in ("regions", "source_keys"):
            entry[field] = sorted(entry[field])
    return sorted(entries.values(), key=lambda entry: (entry["label"].casefold(), entry["key"]))


def fiscal_year_options(db, source, params=()):
    return [row[0] for row in db.execute(
        f"SELECT DISTINCT c.reported_fiscal_year {source} ORDER BY 1 DESC", params,
    ).fetchall()]


def geography_catalog(tools, award_series: history.AwardSeries = "all_step"):
    if getattr(tools, "historical", None):
        with history.connection(tools, remote=False) as db:
            condition, params = history.series_filter(award_series)
            source = f"FROM history.gold.combined_step_awards c WHERE {condition}"
            options = geography_options(db, source, params)
            years = fiscal_year_options(db, source+" AND c.reported_fiscal_year IS NOT NULL", params)
    else:
        with duckdb.connect(str(tools.warehouse), read_only=True) as db:
            options = geography_options(db)
            years = fiscal_year_options(db, "FROM gold.current_contracts c WHERE c.reported_fiscal_year IS NOT NULL")
    return {
        "award_series": award_series,
        "geography_options": options,
        "fiscal_years": years,
        "region_labels": {region: region_label(region)
                          for region in sorted({r for entry in options for r in entry["regions"]})},
    }


def sectors(tools):
    with duckdb.connect(str(tools.warehouse), read_only=True) as db:
        return {"classifications": sector_catalog(db)}


CONTRACT_RELIABILITY_COLUMNS = {
    "completeness": "completeness",
    "consistency": "consistency",
    "linkage": "entity_linkage_reliability",
}


def contract_reliability(db, warehouse, source, params):
    # Gold projects the applicable contract dimensions. The certified contract
    # reliability rule assigns NULL to freshness, whose observation is project-level.
    checks = ", ".join(
        f"count({column}) {name}_available, "
        f"count(CASE WHEN {column}=1 THEN 1 END) {name}_passed, avg(CAST({column} AS DECIMAL(24,15))) {name}_mean"
        for name, column in CONTRACT_RELIABILITY_COLUMNS.items()
    )
    counts = dicts(db, f"SELECT {checks} {source}", params)[0]
    with duckdb.connect(str(warehouse), read_only=True) as local:
        weights = dicts(local, """SELECT weight_completeness, weight_consistency, weight_linkage, weight_freshness
                                  FROM audit.quality_config""")[0]
    return [
        {"dimension": name, "weight": weights[f"weight_{name}"],
         "available": counts.get(f"{name}_available", 0), "passed": counts.get(f"{name}_passed", 0),
         "mean": counts.get(f"{name}_mean"), "applicable": name != "freshness"}
        for name in (*CONTRACT_RELIABILITY_COLUMNS, "freshness")
    ]


def portfolio(tools, filters):
    if getattr(tools, "historical", None):
        return step_portfolio(tools, filters)
    fields={"region":"c.region","category":"c.category",
            "method":"c.method","project_id":"c.project_id","fiscal_year":"c.reported_fiscal_year"}
    clauses, params = [], []
    for key, column in fields.items():
        value=getattr(filters,key)
        if value is not None:
            clauses.append(f"{column} = ?")
            params.append(value.lower().strip() if key == "region" else value)
    if filters.country is not None:
        condition, values = predicate("c.country_key", filters.country)
        clauses.append(condition)
        params.extend(values)
    for key, op in (("start",">="),("end","<=")):
        value=getattr(filters,key)
        if value:
            clauses.append(f"c.signing_date {op} ?")
            params.append(value)
    backend = getattr(tools, "analytics_backend", None)
    connection = backend.connection() if backend else duckdb.connect(str(tools.warehouse),read_only=True)
    with connection as db:
        if filters.sector is not None:
            condition, values = sector_predicate(db, "c.project_id", filters.sector, filters.subsector)
            clauses.append(condition)
            params.extend(values)
        where = " AND ".join(clauses) if clauses else "TRUE"
        source = f"FROM gold.current_contracts c WHERE {where}"
        summary=dicts(db,f"""SELECT count(*) contracts,count(DISTINCT project_id) covered_projects,
            count(eligible_reported_amount_usd) eligible_contracts,
            CAST(sum(eligible_reported_amount_usd) AS VARCHAR) eligible_usd,
            avg(CAST(overall_information_reliability AS DECIMAL(24,15))) reliability,min(signing_date) first_date,max(signing_date) last_date,
            max(snapshot_date) AS snapshot_at {source}""",params)[0]
        summary["snapshot"] = summary.pop("snapshot_at")
        # Count publisher-scoped identifiers separately from contract-grain financial metrics.
        # The retained source uses Supplier ID 0 on seven rows with no reported supplier.
        summary["unique_suppliers"] = db.execute(f"""SELECT count(DISTINCT a.supplier_id)
            FROM silver.contract_suppliers a
            WHERE a.supplier_id IS NOT NULL
              AND nullif(trim(a.supplier_id_raw), '') IS NOT NULL
              AND trim(a.supplier_id_raw) <> '0'
              AND a.contract_id IN (SELECT c.contract_id {source})""", params).fetchone()[0]
        reliability_dimensions = contract_reliability(db, tools.warehouse, source, params)
        if not clauses:
            summary["projects"]=db.execute("SELECT count(*) FROM silver.projects", []).fetchone()[0]
        else:
            summary["projects"]=summary["covered_projects"]
        groups={key:dicts(db,f"""SELECT {expr} AS name,count(*) AS count,
                CAST(sum(eligible_reported_amount_usd) AS VARCHAR) AS usd {source}
                GROUP BY 1 ORDER BY {sort} LIMIT {limit}""",params)
                for key,expr,sort,limit in (("years","signing_year","name",30),("categories","category","count DESC,name",8),
                      ("methods","method","count DESC,name",8),("regions","region","count DESC,name",8),
                      ("countries",group_label("country_key"),"count DESC,name",8))}
        for row in groups["regions"]:
            row["name"] = region_label(row["name"])
        options={key:[r[0] for r in db.execute(f"SELECT DISTINCT {column} FROM {table} WHERE {column} IS NOT NULL ORDER BY 1", []).fetchall()]
                 for key,column,table in (("region","region","gold.current_contracts"),
                     ("category","category","gold.current_contracts"),
                     ("method","method","gold.current_contracts"),
                     ("sector","sector","silver.project_sectors"))}
        geo_options = geography_options(db)
        years = fiscal_year_options(db, "FROM gold.current_contracts c WHERE c.reported_fiscal_year IS NOT NULL")
        options["country"] = [entry["key"] for entry in geo_options if entry["kind"] == "country"]
        sources=dicts(db,"SELECT dataset,source_url,retrieval_at,sha256 FROM bronze.sources ORDER BY dataset")
    with duckdb.connect(str(tools.documents),read_only=True) as docs:
        coverage=dicts(docs,"""SELECT count(DISTINCT version_id) documents,
                   count(DISTINCT project_id) projects FROM project_documents
                   WHERE (? IS NULL OR project_id=?)""",[filters.project_id,filters.project_id])[0]
    return {"summary":summary,"reliability_dimensions":reliability_dimensions,**groups,"filter_options":options,"geography_options":geo_options,
            "fiscal_years":years,"region_labels":{region:region_label(region) for region in options["region"]},"sources":sources,"evidence_coverage":coverage,
            "scope":"Public signed contract snapshot. Filtered project count covers projects with matching signatures. Document coverage follows the project filter only."}


def award_source(db, filters, *, as_of=None, year=None, fiscal_year=None):
    bound, params = history.series_filter(filters.award_series)
    clauses = [bound]
    for key in ("region", "category", "method", "project_id", "review_type"):
        value = getattr(filters, key)
        if value is not None:
            clauses.append(f"c.{key} = ?")
            params.append(value if key in {"project_id", "review_type"} else value.strip().lower())
    for value, clause in ((filters.start, "c.signing_date >= ?"), (filters.end, "c.signing_date <= ?"),
                          (year, "c.signing_year = ?"), (fiscal_year if fiscal_year is not None else filters.fiscal_year, "c.reported_fiscal_year = ?"), (as_of, "c.known_at <= ?"),
                          (as_of.date() if as_of else None, "c.signing_date <= ?")):
        if value is not None:
            clauses.append(clause)
            params.append(value)
    for condition, values in (predicate("c.country_key", filters.country),
                               sector_predicate(db, "c.project_id", filters.sector, filters.subsector)):
        clauses.append(condition)
        params.extend(values)
    raw_review = """CASE lower(trim(b."Review type")) WHEN 'prior' THEN 'Prior'
                    WHEN 'post' THEN 'Post' ELSE 'Unknown' END"""
    # Resolve review at contract grain. Where supplier rows disagree, report Unknown.
    review = f"""SELECT concat('DS00005:',trim(b."WB Contract Number")) contract_id,
                CASE WHEN COUNT(DISTINCT {raw_review})=1 THEN MIN({raw_review}) ELSE 'Unknown' END review_type
                FROM bronze.awards b GROUP BY 1
                UNION ALL SELECT contract_id,
                CASE WHEN COUNT(DISTINCT review_type)=1 THEN MIN(review_type) ELSE 'Unknown' END
                FROM history.silver.historical_award_context GROUP BY contract_id"""
    return f"""FROM (
        SELECT a.*, year(a.signing_date) signing_year, coalesce(r.review_type,'Unknown') review_type
        FROM history.gold.combined_step_awards a LEFT JOIN ({review}) r ON a.contract_id=r.contract_id
        ) c WHERE {" AND ".join(clauses)}""", params


def scoped_supplier_count(db, series, source, params):
    allocation_table = ("silver.contract_suppliers" if series == "current_step"
                        else "history.silver.historical_allocations")
    return db.execute(f"""SELECT count(DISTINCT a.supplier_id)
        FROM {allocation_table} a WHERE a.supplier_id IS NOT NULL
        AND lower(trim(a.supplier_id_raw)) NOT IN ('','0','null')
        AND a.contract_id IN (SELECT c.contract_id {source})""", params).fetchone()[0]


def step_portfolio(tools, filters):
    with history.connection(tools) as db:
        periods = dicts(db, """SELECT award_series, MIN(signing_date) AS first_date,
            MAX(signing_date) AS last_date FROM history.gold.combined_step_awards GROUP BY award_series""")
        signing_coverage = {}
        for series, datasets in history.SERIES.items():
            selected_periods = [row for row in periods if row["award_series"] in datasets]
            if selected_periods:
                signing_coverage[series] = {
                    "first_date": min(row["first_date"] for row in selected_periods),
                    "last_date": max(row["last_date"] for row in selected_periods),
                }
        source, params = award_source(db, filters)
        summary = dicts(db, f"""SELECT count(*) contracts, count(DISTINCT project_id) projects,
            count(eligible_reported_amount_usd) eligible_contracts, coalesce(sum(source_allocations),0) allocation_rows,
            CAST(sum(eligible_reported_amount_usd) AS VARCHAR) eligible_usd,
            min(signing_date) first_date,max(signing_date) last_date,max(snapshot_date) AS snapshot
            {source}""", params)[0]
        summary["covered_projects"] = summary["projects"]
        country_count = len({entity.key for (key,) in db.execute(f"SELECT DISTINCT country_key {source}", params).fetchall()
                             if (entity := geography(key)).kind == "country"})
        summary.update(unique_suppliers=None, countries_economies=country_count, reliability=None)
        dimensions = []
        if filters.award_series != "all_step":
            summary["unique_suppliers"] = scoped_supplier_count(db, filters.award_series, source, params)
        if filters.award_series == "current_step":
            reliability_source = f"""FROM gold.current_contracts
                WHERE contract_id IN (SELECT c.contract_id {source})"""
            summary["reliability"] = db.execute(
                f"SELECT avg(CAST(overall_information_reliability AS DECIMAL(24,15))) {reliability_source}", params).fetchone()[0]
            dimensions = contract_reliability(db, tools.warehouse, reliability_source, params)
        groups = {key: dicts(db, f"""SELECT {expr} AS name,count(*) AS count,
                    CAST(sum(eligible_reported_amount_usd) AS VARCHAR) AS usd {source}
                    GROUP BY 1 ORDER BY {sort}""", params)
                  for key, expr, sort in (("years", "signing_year", "name"), ("categories", "category", "count DESC,name"),
                    ("methods", "method", "count DESC,name"), ("regions", "region", "count DESC,name"),
                    ("countries", group_label("country_key"), "count DESC,name"), ("review_types", "review_type", "count DESC,name"))}
        for row in groups["regions"]:
            row["name"] = region_label(row["name"])
        # Distinct contract/category membership prevents duplicate allocation within a sector.
        for key, expr in (("sector_groups", "coalesce(parent.label,m.sector_name)"),
                          ("subsector_groups", "m.subsector_name")):
            groups[key] = dicts(db, f"""SELECT name,count(*) AS count,
                CAST(sum(amount) AS VARCHAR) AS usd FROM (
                SELECT DISTINCT scoped.contract_id,scoped.amount,{expr} AS name
                FROM (SELECT c.contract_id,c.project_id,c.eligible_reported_amount_usd AS amount {source}) scoped
                JOIN history.silver.project_sectors s ON scoped.project_id=s.project_id
                JOIN history.silver.project_sector_reference m
                ON s.major_sector_raw IS NOT DISTINCT FROM m.major_sector_raw
                AND s.sector_raw IS NOT DISTINCT FROM m.sector_raw
                LEFT JOIN (
                    SELECT sector, MIN(sector_name) AS label
                    FROM history.silver.project_sector_reference GROUP BY sector
                ) parent ON m.harmonized_parent=parent.sector
                ) membership GROUP BY name ORDER BY count DESC,name LIMIT 20""", params)
        # Options depend on series; the other applied filters do not hide valid alternatives.
        option_source, option_params = award_source(db, Filters(award_series=filters.award_series))
        options = {key: [r[0] for r in db.execute(
            f"SELECT DISTINCT {key} {option_source} AND {key} IS NOT NULL ORDER BY 1", option_params).fetchall()]
                   for key in ("region", "category", "method", "review_type")}
        options["sector"] = []
        geo_options = geography_options(db, option_source, option_params)
        years = fiscal_year_options(db, option_source+" AND c.reported_fiscal_year IS NOT NULL", option_params)
        options["country"] = [entry["key"] for entry in geo_options if entry["kind"] == "country"]
    with duckdb.connect(str(tools.documents), read_only=True) as docs:
        coverage = dicts(docs, """SELECT count(DISTINCT version_id) documents,count(DISTINCT project_id) projects
            FROM project_documents WHERE (? IS NULL OR project_id=?)""", [filters.project_id, filters.project_id])[0]
    return {"summary": summary, "reliability_dimensions": dimensions, **groups, "filter_options": options,
            "geography_options": geo_options, "fiscal_years":years, "region_labels": {r: region_label(r) for r in options["region"]},
            "sources": history.sources(tools, filters.award_series), "evidence_coverage": coverage,
            "award_series": filters.award_series, "signing_coverage": signing_coverage,
            "scope": history.LABELS[filters.award_series] + ". Documents follow project scope only."}


def search(tools, kind, q, project, offset, limit):
    if kind == "contracts" and getattr(tools, "historical", None):
        with history.connection(tools, remote=False) as db:
            rows = dicts(db, """SELECT x.source_award_id AS contract_id,x.award_series,x.record_grain,
                x.project_id,x.description_raw,x.category,x.method,x.signing_date,x.source_id,x.source_row,
                cast(c.eligible_reported_amount_usd AS VARCHAR) eligible_usd,
                cast(coalesce(h.published_allocation_sum_usd, cc.published_allocation_sum_usd,
                              l.reported_amount_usd) AS VARCHAR) reported_usd,
                c.allocation_status,l.supplier_name_raw legacy_supplier,coalesce(hs.source_url,fs.source_url) source_url
                FROM (SELECT * FROM history.gold.contract_search
                    WHERE (contains(lower(source_award_id),lower(?)) OR contains(lower(description_raw),lower(?)))
                    AND (? IS NULL OR project_id=?) ORDER BY signing_date DESC,source_award_id,source_row
                    LIMIT ? OFFSET ?) x
                LEFT JOIN history.gold.combined_step_awards c ON c.contract_id=x.source_award_id
                LEFT JOIN history.silver.historical_contracts h ON h.contract_id=x.source_award_id
                LEFT JOIN silver.contracts cc ON cc.contract_id=x.source_award_id
                LEFT JOIN history.silver.legacy_awards l ON x.award_series='DS01004'
                     AND l.source_id=x.source_id AND l.source_row=x.source_row
                LEFT JOIN history.bronze.sources hs ON hs.source_id=x.source_id
                LEFT JOIN bronze.sources fs ON fs.source_id=x.source_id
                ORDER BY x.signing_date DESC,x.source_award_id,x.source_row""", [q,q,project,project,limit+1,offset])
            for row in rows[:limit]:
                row["suppliers"] = []
                if row["award_series"] in ("DS00005","DS04691"):
                    table = ("silver.contract_suppliers" if row["award_series"] == "DS00005"
                             else "history.silver.historical_allocations")
                    row["suppliers"] = dicts(db, f"""SELECT supplier_id,supplier_name_raw AS supplier,
                            cast(amount_usd AS VARCHAR) AS reported_usd FROM {table}
                            WHERE contract_id=? ORDER BY supplier_id""", [row["contract_id"]])
        return {"items":rows[:limit],"next_offset":offset+limit if len(rows)>limit else None,
                "scope":"All three source series. Legacy amounts are source-row values."}
    spec={
        "projects":("silver.projects","project_id","project_name","project_id,project_name,status,country_raw,country_key,region,reported_closing_date,known_at"),
        "contracts":("silver.contracts","contract_id","description_raw","contract_id,project_id,description_raw,category,method,signing_date,CAST(eligible_reported_amount_usd AS VARCHAR) eligible_usd,allocation_status,known_at"),
        "notices":("silver.notices","notice_id","description_raw","notice_id,project_id,description_raw,notice_type,source_publication_date,deadline,notice_url"),
    }
    table,identifier,description,fields=spec[kind]
    with duckdb.connect(str(tools.warehouse),read_only=True) as db:
        rows=dicts(db,f"""SELECT {fields} FROM {table}
                 WHERE (contains(lower({identifier}),lower(?)) OR contains(lower({description}),lower(?)))
                   AND (? IS NULL OR project_id=?) ORDER BY {identifier} LIMIT ? OFFSET ?""",
                   [q,q,project,project,limit+1,offset])
    if kind == "projects":
        for row in rows:
            row["country_name"] = geography(row["country_key"], row["country_raw"]).label
            row["region_name"] = region_label(row["region"])
    return {"items":rows[:limit],"next_offset":offset+limit if len(rows)>limit else None}


def project_record_counts(tools, project):
    with duckdb.connect(str(tools.warehouse), read_only=True) as db:
        notices = db.execute("SELECT count(*) FROM silver.notices WHERE project_id=?", [project]).fetchone()[0]
        current = None if getattr(tools, "historical", None) else db.execute(
            "SELECT count(*) FROM silver.contracts WHERE project_id=?", [project],
        ).fetchone()[0]
    if current is not None:
        awards = {"DS00005": current}
    else:
        with history.connection(tools, remote=False) as db:
            awards = {"DS00005": 0, "DS04691": 0, "DS01004": 0}
            awards.update(db.execute(
                "SELECT award_series,count(*) FROM history.gold.contract_search WHERE project_id=? GROUP BY 1",
                [project],
            ).fetchall())
    return {"project_id": project, "awards": awards, "notices": notices}


def quality(tools, rule, offset=0):
    with duckdb.connect(str(tools.warehouse),read_only=True) as db:
        flags=dicts(db,"""SELECT rule_id,dimension,recommendation,count(*) count FROM quality.issues
                 WHERE (? IS NULL OR rule_id=?) GROUP BY 1,2,3 ORDER BY count DESC,rule_id""",[rule,rule])
        scores=dicts(db,"SELECT * FROM gold.data_quality_monitoring ORDER BY entity_type")
        availability=dicts(db,"SELECT * FROM quality.risk_input_availability ORDER BY input")
        sources=dicts(db,"SELECT dataset,retrieval_at,source_url FROM bronze.sources ORDER BY dataset")
        totals=summary(db,rule)
        followups=groups(db,rule=rule,limit=10,offset=offset)
    historical_quality = None
    if getattr(tools, "historical", None):
        with history.connection(tools, remote=False) as db:
            historical_quality = {
                "reconciliation": dicts(db, """SELECT allocation_status, COUNT(*) contracts,
                    SUM(source_allocations) allocation_rows,
                    CAST(SUM(published_allocation_sum_usd) AS VARCHAR) reported_usd,
                    CAST(SUM(eligible_reported_amount_usd) AS VARCHAR) eligible_usd
                    FROM history.silver.historical_contracts GROUP BY allocation_status ORDER BY 1"""),
                "current_reconciliation": dicts(db, """SELECT c.allocation_status,COUNT(*) contracts,
                    CAST(SUM(c.published_allocation_sum_usd) AS VARCHAR) reported_usd,
                    CAST(SUM(c.eligible_reported_amount_usd) AS VARCHAR) eligible_usd
                    FROM silver.contracts c JOIN gold.current_contracts g ON c.contract_id=g.contract_id
                    GROUP BY c.allocation_status ORDER BY 1"""),
                "review_rows": dicts(db, """SELECT review_type,COUNT(*) AS allocation_rows
                    FROM history.silver.historical_award_context GROUP BY review_type ORDER BY 1"""),
                "supplier_candidates": db.execute("SELECT COUNT(*) FROM history.silver.step_supplier_id_review").fetchone()[0],
                "unresolved_geography": dicts(db, """SELECT g.source_key,g.example_raw_label,COUNT(*) contracts
                    FROM history.silver.historical_contracts c JOIN history.silver.geography_reference g
                      ON g.source_key=c.country_key WHERE g.geography_kind='unknown'
                    GROUP BY 1,2 ORDER BY 3 DESC,1"""),
                "historical_missing": dicts(db, """SELECT
                    count(*) FILTER (WHERE nullif(trim("Borrower Contract Reference Number"),'') IS NULL) missing_reference,
                    count(*) FILTER (WHERE nullif(trim("Contract Description"),'') IS NULL) missing_description,
                    count(*) FILTER (WHERE nullif(trim("Project Global Practice"),'') IS NULL) missing_global_practice
                    FROM history.bronze.awards""")[0],
                "source": history.sources(tools,"historical_step")[0],
            }
        reconciliation = historical_quality["reconciliation"] + historical_quality["current_reconciliation"]
        holdouts = [row for row in reconciliation if row["allocation_status"] == "unequal_reported_shares"]
        historical_quality["financial_overview"] = {
            "eligible_usd": str(sum(Decimal(row["eligible_usd"]) for row in reconciliation if row["eligible_usd"] is not None)),
            "held_usd": str(sum(Decimal(row["reported_usd"]) for row in holdouts if row["reported_usd"] is not None)),
            "holdout_contracts": sum(row["contracts"] for row in holdouts),
        }
    return {"totals":totals,"next_offset":offset+10 if offset+10<totals["grouped_requests"] else None,"followups":followups,"flags":flags,"scores":scores,"availability":availability,"sources":sources,
            "historical":historical_quality,"scope":"Counts are issue records and may overlap. Reliability describes information quality."}


def comparison_items(project=None):
    path=Path(__file__).resolve().parents[2]/"reports/phase7/consistency-review.json"
    rows=json.loads(path.read_text())
    return [row for row in rows if project is None or row["evidence"]["project_id"]==project]


def plan_activity_description(cells, reference, column, value):
    """Read a description only from the retained table row that supports the fact."""
    rows = json.loads(cells) if cells else []
    for index, row in enumerate(rows[:4]):
        headers = [" ".join((cell or "").lower().split()) for cell in row]
        refs = [i for i, header in enumerate(headers)
                if re.search(r"activity\s*reference|contract\s*ref\.", header)]
        columns = [i for i, header in enumerate(headers) if header == column]
        if len(refs) != 1 or len(columns) != 1:
            continue
        ref_col, value_col = refs[0], columns[0]
        descriptions = [i for i, header in enumerate(headers) if header == "description"]
        matches = []
        for row in rows[index+1:]:
            if len(row) <= max(ref_col,value_col):
                continue
            ref, _, description = " ".join((row[ref_col] or "").split()).partition(" / ")
            if ref.replace("- ", "-").strip() != reference:
                continue
            if not description and len(descriptions) == 1 and descriptions[0] < len(row):
                description = " ".join((row[descriptions[0]] or "").split())
            matches.append((description, " ".join((row[value_col] or "").split())))
        if len(matches) == 1 and matches[0][1] == " ".join((value or "").split()):
            return matches[0][0] or None
        return None
    return None


def comparison_display(service, findings):
    """Look up display metadata for the existing frozen comparison sides."""
    pair_ids = sorted({finding["values"]["id"] for finding in findings})
    if not pair_ids:
        return {}
    with duckdb.connect(str(service.documents), read_only=True) as db:
        rows = dicts(db, """WITH candidate_pairs AS (
            SELECT id, project_id, metric, classification, left_id, right_id, source_table
            FROM differences WHERE id IN (SELECT unnest(?))
        ), sides AS (
            SELECT *, 'left' AS side, left_id AS fact_id FROM candidate_pairs
            UNION ALL
            SELECT *, 'right' AS side, right_id AS fact_id FROM candidate_pairs
        ), facts AS (
            SELECT 'claims' AS source_table, id, project_id, metric, version_id, unit_id, page,
                   value, rating_mentions, NULL AS activity_reference, NULL AS activity_column FROM claims
            UNION ALL
            SELECT 'plan_facts', id, project_id, metric, version_id, unit_id, page,
                   value, NULL, reference, column_label FROM plan_facts
        )
        SELECT s.id, s.side, s.project_id, s.metric, s.classification, f.version_id,
               f.unit_id, f.page, f.value, f.rating_mentions, f.activity_reference,
               c.title, c.kind, p.project_name, u.cells, f.activity_column
        FROM sides s JOIN facts f ON f.id=s.fact_id AND f.source_table=s.source_table
          AND f.project_id=s.project_id AND f.metric=s.metric
        LEFT JOIN catalog c USING(version_id)
        LEFT JOIN units u ON u.id=f.unit_id AND u.version_id=f.version_id
        LEFT JOIN projects p ON p.project_id=s.project_id
        """, [pair_ids])
    by_side = {}
    for row in rows:
        by_side.setdefault((row["id"], row["side"]), []).append(row)
    display = {}
    for finding in findings:
        values, evidence = finding["values"], finding["evidence"]
        matches = by_side.get((values["id"], values["side"]), [])
        if len(matches) != 1:
            continue
        row = matches[0]
        if (row["project_id"], row["metric"], row["classification"], row["version_id"], row["unit_id"], row["page"]) != (
            evidence["project_id"], values["metric"], values["classification"], evidence["document_version"],
            evidence["record_reference"], evidence["page"],
        ):
            continue
        side = {key: row[key] for key in (
            "value", "rating_mentions", "activity_reference", "title", "kind", "project_name",
        )}
        if row["activity_reference"]:
            side["activity_description"] = plan_activity_description(
                row["cells"], row["activity_reference"], row["activity_column"], row["value"],
            )
        display.setdefault(values["id"], {})[values["side"]] = side
    for sides in display.values():
        left, right = sides.get("left",{}), sides.get("right",{})
        if left.get("activity_reference") or right.get("activity_reference"):
            matched = same_plan_activity(left,right)
            for side in sides.values():
                side["activity_matches"] = matched
    return display


def same_plan_activity(left, right):
    description = left.get("activity_description")
    return bool(description and description.casefold() == (right.get("activity_description") or "").casefold()
                and left.get("activity_reference") == right.get("activity_reference"))
