"""Project-cohort public finance, governance and lifecycle source materialization."""
import argparse
from collections import Counter
import json
from pathlib import Path
from time import monotonic

import duckdb

from procureiq.documents.ingest import hash_file, write_json
from procureiq.documents.workbench import dicts
from procureiq.feasibility.evidence import export_csv
from procureiq.warehouse.bronze import literal

IDA_URL="https://financesonefiles.worldbank.org/f-one/DS00976/RS00906/IDA_Statement_Of_Credits__Grants_and_Guarantees___Historical_Data.csv"


def run(workspace, release, baseline, out):
    started=monotonic()
    data=workspace/"ida-history.csv"
    with duckdb.connect() as db:
        db.execute(f"ATTACH {literal(release)} AS docs (READ_ONLY)")
        db.execute(f"ATTACH {literal(baseline)} AS baseline (READ_ONLY)")
        db.execute("SET threads=3")
        db.execute(f"""CREATE TABLE finance AS
           SELECT f.*, p.project_id AS normalized_project_id,
             coalesce(try_strptime("End of Period",'%m/%d/%Y')::DATE, try_cast("End of Period" AS DATE),
                      try_strptime("End of Period",'%d-%b-%Y')::DATE) AS snapshot_period
           FROM read_csv({literal(data)},header=true,all_varchar=true) f
           JOIN docs.main.projects p ON trim(f."Project ID")=p.project_id""")
        db.execute(f"COPY finance TO {literal(workspace/'ida-pilot.parquet')} (FORMAT PARQUET, COMPRESSION ZSTD)")
        finance=dicts(db,"""SELECT count(*) AS rows, count(DISTINCT normalized_project_id) AS projects,
            count(DISTINCT "Credit Number") AS instruments, count(*) FILTER(WHERE snapshot_period IS NULL) AS undated,
            min(snapshot_period)::VARCHAR AS first_period,max(snapshot_period)::VARCHAR AS last_period,
            count(*)-count(DISTINCT ("Credit Number",snapshot_period)) AS surplus_instrument_period_keys
            FROM finance""")[0]
        finance.update({"sha256":hash_file(data),"source_url":IDA_URL,"bytes":data.stat().st_size})
        timestamp=workspace/"ida-history-retrieved.txt"
        finance["observed_retrieval_at"]=timestamp.read_text().strip() if timestamp.exists() else None
        exports={}
        folders=workspace.parent/"documents"/"feasibility"
        for name,series in (("wgi","GOV_WGI_GE_EST"),("cpia","IQ.CPA.PUBS.XQ")):
            src=folders/(name+".json")
            meta,rows=json.loads(src.read_text())
            countries={r["id"]:r["region"]["value"] for r in json.loads((folders/"countries.json").read_text())[1]}
            normalized_records=[{"series":series,"economy_id":row["countryiso3code"],"publisher_code":row["country"]["id"],
                "year":int(row["date"]),"value":row["value"],"aggregate_or_unmapped":countries.get(row["countryiso3code"]) in (None,"Aggregates"),
                "vintage_lastupdated":meta["lastupdated"]} for row in rows]
            path=workspace/(name+"-normalized.json")
            write_json(path, normalized_records)
            db.execute(f"COPY (SELECT * FROM read_json_auto({literal(path)})) TO {literal(workspace/(name+'.parquet'))} (FORMAT PARQUET)")
            nonnull=[r for r in normalized_records if r["value"] is not None]
            exports[name]={"rows":len(rows),"nonnull":len(nonnull),"vintage_lastupdated":meta["lastupdated"],
                           "sha256":hash_file(src),"nonaggregate_nonnull":sum(not r["aggregate_or_unmapped"] for r in nonnull)}
        plan=dicts(db,"""SELECT metric, count(*) AS candidate_rows,count(DISTINCT project_id) AS projects
          FROM docs.main.plan_facts GROUP BY 1 ORDER BY 1""")
        notice=dicts(db,"""SELECT notice_phase, count(DISTINCT n.notice_id) AS rows
          FROM baseline.resolution.entity_links n JOIN baseline.silver.contracts c ON c.contract_id=n.contract_id
          JOIN docs.main.projects p USING(project_id)
          WHERE n.notice_id IS NOT NULL GROUP BY 1""")
        phases=dicts(db,"""SELECT n.notice_type, count(*) AS rows FROM baseline.silver.notices n
          JOIN docs.main.projects p USING(project_id) GROUP BY 1 ORDER BY 2 DESC""")
        ratings=dicts(db,"""SELECT metric,count(*) AS candidate_claims,count(DISTINCT project_id) AS projects
           FROM docs.main.claims GROUP BY 1 ORDER BY 1""")
        export_csv(out/"pilot-finance-instruments.csv",dicts(db,"""SELECT normalized_project_id, "Credit Number" instrument,
            min(snapshot_period)::VARCHAR AS first_period,max(snapshot_period)::VARCHAR AS last_period,count(*) observations
          FROM finance GROUP BY 1,2 ORDER BY 1,2"""))
    results={"finance":finance,"indicators":exports,"notice_candidate_phases":notice,"notice_public_types":phases,
             "plan_value_candidates":plan,"rating_candidates":ratings,"seconds":round(monotonic()-started,3)}
    write_json(out/"public-data-metrics.json",results)
    return results


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    for name in ("workspace","release","baseline","output"):
        cli.add_argument(name,type=Path)
    args=cli.parse_args()
    print(run(args.workspace,args.release,args.baseline,args.output))
