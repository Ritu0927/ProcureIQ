"""Capture an extra dated public ISR per pilot project from verified WDS metadata."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from time import monotonic

from procureiq.documents.ingest import PublicCache, discover, download_one, project_ids, write_json


def run(root,out):
    start=monotonic()
    cache=PublicCache(root)
    projects=json.loads((root/"cohort.json").read_text())
    present={r["document_id"] for r in json.loads((root/"catalog.json").read_text())}
    picked=[]
    for project in projects:
        pid=project["project_id"]
        candidates,_,_=discover(cache,pid)
        eligible=sorted((row for row in candidates if row.get("docty")=="Implementation Status and Results Report"
                         and "WDS:"+str(row["id"]) not in present and row.get("pdfurl") and row.get("docdt")),
                         key=lambda row:(row["docdt"],str(row["id"])))
        if eligible:
            chosen=eligible[len(eligible)//2]
            picked.append({"document_id":"WDS:"+str(chosen["id"]),"project_ids":project_ids(chosen["projectid"]),
              "title":chosen.get("display_title"),"kind":"ISR","publication_date":chosen.get("disclosure_date"),
              "document_date":chosen["docdt"],"download_url":chosen["pdfurl"].replace("http://","https://",1),
              "source_url":str(chosen.get("url") or chosen["pdfurl"]).replace("http://","https://",1),
              "language":chosen.get("lang"),"selection":"middle remaining dated ISR","metadata":chosen})
    with ThreadPoolExecutor(max_workers=4) as pool:
        results=list(pool.map(lambda row:download_one(cache,row),picked))
    write_json(out/"additional-isr-catalog.json",results)
    report={"projects_eligible":len(picked),"statuses":dict(Counter(row["ingestion_status"] for row in results)),
            "seconds":round(monotonic()-start,3)}
    write_json(out/"additional-isr-metrics.json",report)
    print(report)


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root",type=Path)
    cli.add_argument("output",type=Path)
    args=cli.parse_args()
    run(args.root,args.output)
