"""Read-only H3 application and direct-query parity check."""
import argparse
from decimal import Decimal
import json
from pathlib import Path

from procureiq.api.read import Filters, portfolio
from procureiq.copilot.schema import Request
from procureiq.copilot.tools import ProcurementTools
from procureiq.copilot.workflow import compile_workflow
from procureiq import award_scope as scope

CASES = {
    "combined": {}, "current": {"award_series": "current_step"},
    "historical": {"award_series": "historical_step"},
    "region_country": {"region": "europe and central asia", "country": "country:ROU"},
    "sector_subsector": {"sector": "EX", "subsector": "ES"},
    "category_method": {"category": "goods", "method": "request for bids"},
    "review": {"award_series": "historical_step", "review_type": "Unknown"},
    "combined_filters": {"country": "country:ROU", "sector": "HX", "start": "2016-07-01", "end": "2025-12-31"},
}


def stable(value):
    return json.loads(json.dumps(value, default=lambda item:
                                 format(item.normalize(), "f") if isinstance(item, Decimal) else str(item)))


def capture(tools):
    result = {}
    for name, params in CASES.items():
        output = portfolio(tools, Filters(**params))
        result[name] = {key: output[key] for key in (
            "summary", "years", "countries", "regions", "categories", "methods",
            "review_types", "sector_groups", "subsector_groups")}
        # The historical scope has no certified reliability. Floating-point
        # current reliability is validated separately in the certified release.
        result[name]["summary"].pop("reliability")
    workflow = compile_workflow(tools)
    for series in scope.SERIES:
        condition, params = scope.series_filter(series)
        with scope.connection(tools) as db:
            direct = db.execute(f"""SELECT COUNT(*),COUNT(DISTINCT project_id),
                    SUM(source_allocations),CAST(SUM(eligible_reported_amount_usd) AS DECIMAL(30,2))
                    FROM history.gold.combined_step_awards c WHERE {condition}""", params).fetchone()
        summary = result[{"all_step": "combined", "current_step": "current",
                          "historical_step": "historical"}[series]]["summary"]
        if tuple(direct) != (summary["contracts"], summary["projects"], summary["allocation_rows"],
                             Decimal(summary["eligible_usd"])):
            raise ValueError(f"Application and direct SQL disagree for {series}")
        for intent in ("analytics", "management"):
            request = Request(question="Show award counts and eligible allocations", intent=intent, award_series=series)
            answer = workflow.invoke({"request": request})["result"]
            findings = [row.values for row in answer.verified_numerical_findings]
            if len(findings) != 1 or findings[0]["signed_contract_count"] != summary["contracts"]:
                raise ValueError(f"{intent} and direct SQL disagree for {series}")
            result[f"{intent}_{series}"] = findings
    return stable(result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    root = Path.cwd()
    local = capture(ProcurementTools.local(root, mode="duckdb"))
    result = {"local_cases": local, "status": "local_passed", "matches": {}}
    if args.live:
        try:
            remote = capture(ProcurementTools.local(root, mode="databricks"))
            result["matches"] = {name: baseline == remote.get(name) for name, baseline in local.items()}
            result["status"] = "live_matched" if all(result["matches"].values()) else "live_mismatch"
            result["remote_cases"] = remote
        except Exception as exc:
            result.update(status="live_failed", failure_type=type(exc).__name__)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(result["status"], sum(result["matches"].values()), "live matches")
    if args.live and result["status"] != "live_matched":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
