"""Export compact audit artifacts from the built public evidence release."""
import argparse
import csv
import json
from pathlib import Path

import duckdb

from procureiq.documents.graph_view import connect
from procureiq.documents.ingest import write_json
from procureiq.documents.workbench import comparisons, dicts, investigate, reviewed
from procureiq.warehouse.__main__ import safe_cell


def export_csv(db, path, query):
    result=db.execute(query)
    with path.open("w",newline="",encoding="utf-8") as handle:
        writer=csv.writer(handle)
        writer.writerow([field[0] for field in result.description])
        for row in result.fetchall():
            writer.writerow([safe_cell(value) for value in row])


def export(release, workspace, warehouse, output):
    from shutil import copyfile

    output.mkdir(parents=True,exist_ok=True)
    store=release/"documents.duckdb"
    combined=json.loads((release/"metrics.json").read_text())
    with duckdb.connect(str(store),read_only=True) as db:
        export_csv(db,output/"document-catalog.csv","""
            SELECT document_id,version_id,kind,raw_type,title,array_to_string(project_ids,'|') AS project_ids,
              publication_date,document_date,reporting_period_candidate,source_url,download_url,resolved_url,
              retrieved_at,language,page_count,sha256,edition,ingestion_status,ingestion_error,parse_status,format
            FROM catalog ORDER BY document_id,version_id""")
        export_csv(db,output/"project-document-coverage.csv",
                   "SELECT * FROM project_document_coverage ORDER BY project_id,kind")
        export_csv(db,output/"consistency-candidates.csv","""
            SELECT project_id,metric,classification,left_value,right_value,left_source_kind,right_source_kind,
                   left_report_date,right_report_date,left_url,right_url,left_page,right_page,verification_status
            FROM comparable_claim_differences
            UNION ALL
            SELECT project_id,metric,classification,left_value,right_value,'PLAN','PLAN',
                   left_report_date,right_report_date,left_url,right_url,left_page,right_page,verification_status
            FROM comparable_plan_differences ORDER BY 1,2,8,9""")
        export_csv(db,output/"experience-fingerprints.csv","""
            SELECT project_id,dimension,time_role,candidate_evidence_count,information_status,earliest_known_at
            FROM fingerprint ORDER BY project_id,dimension,time_role""")
        checked=reviewed(db)
        write_json(output/"source-checked-passages.json",checked)
        combined.update({
            "checked_passages":len(checked),
            "projects_by_stratum":dict(db.execute("SELECT stratum,count(*) FROM projects GROUP BY 1 ORDER BY 1").fetchall()),
            "coverage_by_kind":dict(db.execute("""SELECT kind,count(DISTINCT j.project_id)
                FROM project_documents j JOIN catalog c USING(version_id) GROUP BY 1""").fetchall()),
            "evidence_categories":dict(db.execute("SELECT category,count(*) FROM observations GROUP BY 1 ORDER BY 1").fetchall()),
            "differences_by_type":dict(db.execute("SELECT classification,count(*) FROM differences GROUP BY 1 ORDER BY 1").fetchall()),
            "ocr_pages_with_text":db.execute("SELECT count(*) FROM pages WHERE ocr").fetchone()[0],
            "longest_pdf_pages":db.execute("SELECT max(page_count) FROM catalog").fetchone()[0],
            "clipped_tables":db.execute("SELECT count(*) FROM units WHERE extraction='native_table_cell_clip'").fetchone()[0],
            "available_disclosure_dates":db.execute("SELECT count(*) FROM catalog WHERE publication_date IS NOT NULL").fetchone()[0],
        })
    for report in ("ingestion-metrics.json","parse-metrics.json","ocr-metrics.json"):
        if (workspace/report).exists():
            combined[report.split(".")[0]]=json.loads((workspace/report).read_text())
    with connect(warehouse,store) as graph:
        combined["combined_graph"]={table:graph.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
                                    for table in ("nodes","edges")}
    cases=[]
    for project in ("P146970","P163592","P093775","P170178"):
        case=investigate(store,warehouse,project)
        cases.append({"project_id":project,"events":len(case["timeline"]),"candidates":len(case["candidate_observations"]),
                      "source_checked_passages":len(case["reviewed_document_passages"]),
                      "rating_differences":len(case["rating_differences"])})
    combined["detective_runs"]=cases
    comparison=comparisons(store,warehouse,"P146970","2026-12-01T00:00:00Z")
    write_json(output/"experience-comparison-example.json",comparison)
    copyfile(workspace/"cohort.json",output/"pilot-cohort.json")
    copyfile(release/"evidence-review.csv",output/"evidence-review.csv")
    write_json(output/"phase4-metrics.json",combined)


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("release",type=Path)
    cli.add_argument("workspace",type=Path)
    cli.add_argument("warehouse",type=Path)
    cli.add_argument("output",type=Path)
    args=cli.parse_args()
    export(args.release,args.workspace,args.warehouse,args.output)
