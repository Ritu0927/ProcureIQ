"""Compare fixed, read-only analytical contracts on DuckDB and certified Databricks."""
import argparse
from decimal import Decimal
import json
from pathlib import Path
from time import perf_counter

import duckdb

from procureiq.copilot.lakehouse import DatabricksAnalytics

QUERIES={
    "contracts":"SELECT count(*) FROM gold.current_contracts",
    "projects":"SELECT count(*) FROM silver.projects",
    "allocation_totals":"""SELECT currency,count(eligible_reported_amount_usd),
         CAST(sum(eligible_reported_amount_usd) AS DECIMAL(38,6))
         FROM gold.current_contracts GROUP BY currency ORDER BY currency""",
    "categories":"SELECT category,count(*) FROM gold.current_contracts GROUP BY category ORDER BY category NULLS LAST",
    "methods":"SELECT method,count(*) FROM gold.current_contracts GROUP BY method ORDER BY method NULLS LAST",
    "data_quality":"""SELECT entity_type,entities,CAST(mean_completeness AS DECIMAL(16,6)),
         CAST(mean_consistency AS DECIMAL(16,6)),CAST(mean_information_reliability AS DECIMAL(16,6)),
         linkage_scored_entities,freshness_scored_entities FROM gold.data_quality_monitoring ORDER BY entity_type""",
    "historical_benchmarks":"""SELECT signing_year,reported_fiscal_year,currency,signed_contract_count,
         eligible_amount_count,CAST(median_usd AS DECIMAL(24,2))
         FROM gold.contract_award_benchmarks
         WHERE all_years=0 AND all_regions=1 AND all_countries=1 AND all_categories=1 AND all_methods=1
         ORDER BY signing_year,reported_fiscal_year,currency""",
}


def capture(db):
    def encode(v):
        return format(v,"f") if isinstance(v,Decimal) else v
    return {name:[[encode(v) for v in row] for row in db.execute(query,[]).fetchall()]
            for name,query in QUERIES.items()}


def run(root,live):
    start=perf_counter()
    cert=json.loads((root/"reports/phase3-metrics.json").read_text())["release_id"]
    path=root/"data/warehouse/releases"/cert/"procureiq.duckdb"
    with duckdb.connect(str(path),read_only=True) as db:
        local=capture(db)
    result={"local_queries_executed":len(local),"remote_queries_executed":0,"local":local,
            "status":"local_baseline_only","matches":None}
    if live:
        try:
            backend=DatabricksAnalytics(root)
            if backend.warehouse_release!=cert:
                raise ValueError("Local release mismatch")
            with backend.connection() as db:
                remote={}
                for name,query in QUERIES.items():
                    remote[name]=[[format(v,"f") if isinstance(v,Decimal) else v for v in row]
                                  for row in db.execute(query,[]).fetchall()]
                    result["remote_queries_executed"]+=1
            result.update(remote=remote,compared={name:local[name]==remote[name] for name in local})
            result["matches"]=sum(result["compared"].values())
            result["status"]="live_matched" if result["matches"]==len(QUERIES) else "live_mismatch"
        except Exception as error:
            result.update(status="live_failed",failure_type=type(error).__name__)
    result["elapsed_seconds"]=round(perf_counter()-start,3)
    return result


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--live",action="store_true",help="Connect to the configured warehouse using interactive OAuth")
    options=cli.parse_args()
    result=run(Path.cwd(),options.live)
    path=Path("reports/phase9a/databricks-live.json" if options.live else "reports/phase9a/databricks-local-baseline.json")
    path.write_text(json.dumps(result,indent=2)+"\n")
    print({k:v for k,v in result.items() if k not in {"local","remote"}})
    if options.live and result["status"]!="live_matched":
        raise SystemExit(1)
