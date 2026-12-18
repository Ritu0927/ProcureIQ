"""Read-only management queues over certified project metadata and STEP awards."""
from datetime import datetime, timezone
from typing import Annotated, Literal

import duckdb
from pydantic import AwareDatetime, Field, model_validator

from procureiq import award_scope
from procureiq.copilot.schema import ClosingWindow, ProjectID, Request, ReviewObjective, StrictModel, Text
from procureiq.documents.workbench import dicts
from procureiq.geography import geography, predicate
from procureiq.sectors import predicate as sector_predicate


CLOSING_BOUNDS = {
    "next_30": (0, 30),
    "days_31_60": (31, 60),
    "days_61_90": (61, 90),
    "days_91_180": (91, 180),
    "all_upcoming": (0, None),
}


class ReviewQuery(StrictModel):
    format: Literal["json", "csv", "md"] = "json"
    objective: ReviewObjective = "closing_soon"
    horizon: int = 180
    closing_window: ClosingWindow | None = None
    as_of: AwareDatetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    region: Text | None = None
    country_key: Text | None = None
    sector: Text | None = None
    subsector: Text | None = None
    project_id: ProjectID | None = None

    @model_validator(mode="after")
    def validate_scope(self):
        if self.horizon not in (30, 60, 90, 180):
            raise ValueError("Choose a 30, 60, 90 or 180-day window")
        if self.subsector and not self.sector:
            raise ValueError("Select a sector before a subsector")
        return self


def project_rows(tools, query):
    with duckdb.connect(str(tools.warehouse), read_only=True) as db:
        country_sql, country_params = predicate("p.country_key", query.country_key)
        sector_sql, sector_params = sector_predicate(db, "p.project_id", query.sector, query.subsector)
        rows = dicts(db, f"""SELECT p.project_id, p.project_name, p.status, p.country_key, p.country_raw,
                  p.reported_closing_date, p.closing_date_raw, p.effective_date, p.record_update_date,
                  p.retrieval_at, p.source_id, p.source_row, s.source_url, s.sha256
            FROM silver.projects p JOIN bronze.sources s USING(source_id)
            WHERE p.known_at <= ? AND (? IS NULL OR p.region=lower(?))
              AND {country_sql} AND {sector_sql}
              AND ((? IS NULL AND lower(p.status)='active') OR p.project_id=?)
            ORDER BY p.project_id""", [query.as_of, query.region, query.region, *country_params, *sector_params,
                                      query.project_id, query.project_id])
    return rows


def combined_awards(tools, cutoff):
    if not tools.historical:
        return {}, []
    sources = award_scope.sources(tools, "all_step")
    if {source["dataset"] for source in sources} != set(award_scope.SERIES["all_step"]) or any(
        source["retrieval_at"] > cutoff for source in sources
    ):
        return {}, []
    with award_scope.connection(tools) as db:
        rows = dicts(db, """SELECT project_id, SUM(eligible_reported_amount_usd) AS eligible_reported_amount_usd
            FROM history.gold.combined_step_awards
            WHERE known_at <= ? AND signing_date <= ?::DATE
            GROUP BY project_id HAVING COUNT(eligible_reported_amount_usd) > 0""",
            [cutoff, cutoff.date()])
    return {row["project_id"]: row["eligible_reported_amount_usd"] for row in rows}, sources


def review(tools, query):
    cutoff = query.as_of.astimezone(timezone.utc)
    profiles = project_rows(tools, query)
    summary = {"closing_soon": 0, "confirm_closing_date": 0, "unusable_dates": 0, "active_projects": 0}
    awards, award_sources = combined_awards(tools, cutoff) if query.objective == "high_award_value" else ({}, [])
    window = query.closing_window if query.objective == "closing_soon" else None
    first_day, last_day = CLOSING_BOUNDS[window] if window else (0, query.horizon)
    focus_rows = []
    context = {}
    for row in profiles:
        reported, effective = row["reported_closing_date"], row["effective_date"]
        usable = reported is not None and (effective is None or reported >= effective)
        days = (reported-cutoff.date()).days if usable else None
        updated = row["record_update_date"]
        row.update(country=geography(row["country_key"], row["country_raw"]).label,
                   days_to_close=days, usable_closing_date=usable,
                   update_age_days=(cutoff.date()-updated).days if updated else None,
                   eligible_reported_amount_usd=awards.get(row["project_id"]))
        if query.objective == "combined":
            context[row["project_id"]] = row
        if row["status"].lower() != "active":
            continue
        summary["active_projects"] += 1
        soon = days is not None and first_day <= days and (last_day is None or days <= last_day)
        past = days is not None and days < 0
        summary["closing_soon"] += soon
        summary["confirm_closing_date"] += past
        summary["unusable_dates"] += not usable
        if ((query.objective == "closing_soon" and soon)
                or (query.objective == "confirm_closing_date" and past)
                or (query.objective == "high_award_value" and row["eligible_reported_amount_usd"] is not None)):
            focus_rows.append(row)
    if query.objective == "high_award_value":
        focus_rows.sort(key=lambda row: (-row["eligible_reported_amount_usd"], row["project_id"]))
    elif query.objective in {"closing_soon", "confirm_closing_date"}:
        # Past dates nearest to the cutoff come first, followed by older dates.
        focus_rows.sort(key=lambda row: (abs(row["days_to_close"]), row["project_id"]))
    for row in focus_rows[:10]:
        if row["eligible_reported_amount_usd"] is not None:
            row["eligible_reported_amount_usd"] = str(row["eligible_reported_amount_usd"])
    return {"award_sources": award_sources, "summary": summary, "rows": focus_rows[:10], "total": len(focus_rows), "as_of": cutoff,
            "context": context, "objective": query.objective, "horizon": query.horizon, "closing_window": window}

def queue(tools, filters, attention):
    """Use one ordered result for the dashboard, exports and Copilot."""
    result = review(tools, filters)
    context = result.pop("context")
    if filters.objective == "combined":
        request = Request(question="Review portfolio priority", intent="attention", limit=10,
                          weights={"exposure":2,"closing":2,"concern":2},
                          **filters.model_dump(exclude={"format","objective","horizon","closing_window"}))
        answer = attention(request)
        result["answer"] = answer
        result["rows"] = [{**context.get(item.evidence.project_id,{}),**item.values}
                          for item in answer.proposed_actions if "review_score" in item.values]
        result["total"] = result["rows"][0]["cohort_size"] if result["rows"] else 0
    return result
