"""Approved read-only queries for the workspace UI."""
from datetime import date
from typing import Annotated

import duckdb
from pydantic import Field, model_validator

from procureiq.copilot.schema import ProjectID, StrictModel, Text
from procureiq.documents.workbench import dicts
from procureiq.intelligence.followups import groups, summary


class Filters(StrictModel):
    region: Text | None = None
    country: Text | None = None
    sector: Text | None = None
    category: Text | None = None
    method: Text | None = None
    project_id: ProjectID | None = None
    start: date | None = None
    end: date | None = None

    @model_validator(mode="after")
    def valid_range(self):
        if self.start and self.end and self.end < self.start:
            raise ValueError("End date must follow the start date")
        return self


def portfolio(tools, filters):
    fields={"region":"c.region","country":"c.country_key","category":"c.category",
            "method":"c.method","project_id":"c.project_id"}
    clauses, params = [], []
    for key, column in fields.items():
        value=getattr(filters,key)
        if value is not None:
            clauses.append(f"{column} = ?")
            params.append(value)
    if filters.sector:
        clauses.append("EXISTS (SELECT 1 FROM silver.project_sectors s WHERE s.project_id=c.project_id AND s.sector=?)")
        params.append(filters.sector)
    for key, op in (("start",">="),("end","<=")):
        value=getattr(filters,key)
        if value:
            clauses.append(f"c.signing_date {op} ?")
            params.append(value)
    where=" AND ".join(clauses) if clauses else "TRUE"
    source=f"FROM gold.current_contracts c WHERE {where}"
    with duckdb.connect(str(tools.warehouse),read_only=True) as db:
        summary=dicts(db,f"""SELECT count(*) contracts,count(DISTINCT project_id) covered_projects,
            count(eligible_reported_amount_usd) eligible_contracts,
            CAST(sum(eligible_reported_amount_usd) AS VARCHAR) eligible_usd,
            avg(overall_information_reliability) reliability,min(signing_date) first_date,max(signing_date) last_date,
            max(snapshot_date) AS "snapshot" {source}""",params)[0]
        if not params:
            summary["projects"]=db.execute("SELECT count(*) FROM silver.projects").fetchone()[0]
        else:
            summary["projects"]=summary["covered_projects"]
        groups={key:dicts(db,f"""SELECT {expr} AS name,count(*) AS count,
                CAST(sum(eligible_reported_amount_usd) AS VARCHAR) AS usd {source}
                GROUP BY 1 ORDER BY {sort} LIMIT {limit}""",params)
                for key,expr,sort,limit in (("years","signing_year","name",30),("categories","category","count DESC,name",8),
                      ("methods","method","count DESC,name",8),("regions","region","count DESC,name",8),
                      ("countries","country_key","count DESC,name",8))}
        options={key:[r[0] for r in db.execute(f"SELECT DISTINCT {column} FROM {table} WHERE {column} IS NOT NULL ORDER BY 1").fetchall()]
                 for key,column,table in (("region","region","gold.current_contracts"),
                     ("country","country_key","gold.current_contracts"),
                     ("sector","sector","silver.project_sectors"),
                     ("category","category","gold.current_contracts"),
                     ("method","method","gold.current_contracts"))}
        sources=dicts(db,"SELECT dataset,source_url,retrieval_at,sha256 FROM bronze.sources ORDER BY dataset")
    with duckdb.connect(str(tools.documents),read_only=True) as docs:
        coverage=dicts(docs,"""SELECT count(DISTINCT version_id) documents,
                   count(DISTINCT project_id) projects FROM project_documents
                   WHERE (? IS NULL OR project_id=?)""",[filters.project_id,filters.project_id])[0]
    return {"summary":summary,**groups,"filter_options":options,"sources":sources,"evidence_coverage":coverage,
            "scope":"Public signed contract snapshot. Filtered project count covers projects with matching signatures. Document coverage follows the project filter only."}


def search(tools, kind, q, project, offset, limit):
    spec={
        "projects":("silver.projects","project_id","project_name","project_id,project_name,status,country_raw,region,reported_closing_date,known_at"),
        "contracts":("silver.contracts","contract_id","description_raw","contract_id,project_id,description_raw,category,method,signing_date,CAST(eligible_reported_amount_usd AS VARCHAR) eligible_usd,allocation_status,known_at"),
        "notices":("silver.notices","notice_id","description_raw","notice_id,project_id,description_raw,notice_type,source_publication_date,deadline,notice_url"),
    }
    table,identifier,description,fields=spec[kind]
    with duckdb.connect(str(tools.warehouse),read_only=True) as db:
        rows=dicts(db,f"""SELECT {fields} FROM {table}
                 WHERE (contains(lower({identifier}),lower(?)) OR contains(lower({description}),lower(?)))
                   AND (? IS NULL OR project_id=?) ORDER BY {identifier} LIMIT ? OFFSET ?""",
                   [q,q,project,project,limit+1,offset])
    return {"items":rows[:limit],"next_offset":offset+limit if len(rows)>limit else None}


def quality(tools, rule):
    with duckdb.connect(str(tools.warehouse),read_only=True) as db:
        flags=dicts(db,"""SELECT rule_id,dimension,recommendation,count(*) count FROM quality.issues
                 WHERE (? IS NULL OR rule_id=?) GROUP BY 1,2,3 ORDER BY count DESC,rule_id""",[rule,rule])
        scores=dicts(db,"SELECT * FROM gold.data_quality_monitoring ORDER BY entity_type")
        availability=dicts(db,"SELECT * FROM quality.risk_input_availability ORDER BY input")
        sources=dicts(db,"SELECT dataset,retrieval_at,source_url FROM bronze.sources ORDER BY dataset")
        totals=summary(db,rule)
        followups=groups(db,rule=rule,limit=10)
    return {"totals":totals,"followups":followups,"flags":flags,"scores":scores,"availability":availability,"sources":sources,
            "scope":"Counts are issue records and may overlap. Reliability describes information quality."}
