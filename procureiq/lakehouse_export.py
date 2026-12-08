"""Prepare the checksum-addressed public ProcureIQ Lakehouse pilot."""
import argparse
import csv
from hashlib import file_digest, sha256
import json
from pathlib import Path
from shutil import copyfile
from time import perf_counter

import duckdb

from procureiq.warehouse.bronze import literal, quote

DOC_TABLES = """catalog pages sections units chunks claims observations nodes edges
project_documents project_document_coverage project_timeline differences
comparable_claim_differences comparable_plan_differences plan_facts fingerprint fingerprint_dimensions""".split()
STRUCTURED = {
    "silver": """projects contracts suppliers contract_suppliers notices countries project_sectors project_themes
              project_locations project_financers procurement_categories procurement_methods legacy_contract_awards
              source_provenance quarantine temporal_metadata""".split(),
    "quality": ["information_reliability", "issues", "risk_input_availability", "rules"],
    "resolution": ["entity_links", "contract_coverage", "notice_coverage", "manual_review", "reviews"],
    "graph": ["nodes", "edges", "node_types"],
}
REPORT_FILES = [
    "data/world-bank-verified/manifest.json", "procureiq/warehouse/schema.json",
    "DATA_DICTIONARY.md", "reports/ANALYTICAL_DATA_DICTIONARY.md",
    "reports/phase5a/DATA_DICTIONARY.md", "reports/phase5a/public-data-metrics.json",
    "reports/phase4/allocation-sensitivity.csv", "reports/phase4/inverted-notice-deadlines.csv",
    "reports/phase5b/experiment-registry.jsonl", "reports/phase5b/selection-lock.json",
    "reports/phase5b/final-comparison.json", "reports/phase5b/final-questions.json",
    "reports/phase5b/index-execution.json", "reports/phase5b/twin-input.json",
    "reports/phase5b/twin-results.json", "reports/phase5b/linkage-adjudication.csv",
]


def sha(path):
    with path.open("rb") as handle:
        return file_digest(handle, "sha256").hexdigest()


def run(root, output):
    start = perf_counter()
    outputs = []
    output.mkdir(parents=True, exist_ok=True)
    release = json.loads((root / "reports/phase3-metrics.json").read_text())["release_id"]
    docs = json.loads((root / "reports/phase4/phase4-metrics.json").read_text())["release_id"]
    phase3 = root / "data/warehouse/releases" / release / "procureiq.duckdb"
    phase4 = root / "data/documents/releases" / docs / "documents.duckdb"
    bronze_schema = json.loads((root / "procureiq/warehouse/schema.json").read_text())
    configuration = json.loads((root / "procureiq/warehouse/config.json").read_text())
    baseline = {}

    def register(path, source, stage, table=None, count=None, columns=None, mode="reference"):
        outputs.append({"file":path.name,"local_path":str(path.relative_to(root)),
                        "source":source,"bytes":path.stat().st_size,"sha256":sha(path),
                        "rows":count,"stage":stage,"table":table,"mode":mode,
                        "target_volume_path":f"/Volumes/{{catalog}}/{{bronze}}/{{volume}}/{output.name}/{path.name}",
                        "columns":columns})

    def parquet(db, query, source, stage, name, mode="processed_snapshot"):
        path = output / f"{stage}__{name}.parquet"
        db.execute(f"COPY ({query}) TO {literal(str(path))} (FORMAT PARQUET, COMPRESSION ZSTD)")
        count = db.execute(f"SELECT count(*) FROM read_parquet({literal(str(path))})").fetchone()[0]
        columns = [row[0] for row in db.execute(f"DESCRIBE {query}").fetchall()]
        register(path,source,stage,name,count,columns,mode)

    def existing(db, source, stage, table, mode):
        path = output / f"{stage}__{table}.parquet"
        if source.resolve() != path.resolve():
            # A hard link stages the immutable local Parquet without creating a second large copy.
            if path.exists() and not path.samefile(source):
                raise ValueError(f"Staged file differs from the immutable source: {path}")
            if not path.exists():
                path.hardlink_to(source)
        query = f"SELECT * FROM read_parquet({literal(str(path))})"
        cols = [r[0] for r in db.execute(f"DESCRIBE {query}").fetchall()]
        count = db.execute(f"SELECT count(*) FROM ({query})").fetchone()[0]
        register(path,str(source.relative_to(root)),stage,table,count,cols,mode)

    with duckdb.connect(str(phase3),read_only=True) as wb, duckdb.connect(str(phase4),read_only=True) as evidence:
        paths = wb.execute("SELECT table_name,parquet_path FROM bronze.table_manifest ORDER BY table_name").fetchall()
        for table, path in paths:
            existing(wb,root / path,"bronze",table,"lossless_source_rows")
        for table in ("sources","table_manifest"):
            query = "SELECT * FROM bronze.sources" if table=="sources" else "SELECT * EXCLUDE(parquet_path) FROM bronze.table_manifest"
            parquet(wb,query,f"bronze.{table}","bronze",table,"source_register")
        for schema,tables in STRUCTURED.items():
            for table in tables:
                stage = "silver" if schema=="silver" else "intelligence"
                name = table if schema=="silver" else f"{schema}_{table}"
                parquet(wb,f"SELECT * FROM {schema}.{table}",f"{schema}.{table}",stage,name)
        for table in DOC_TABLES:
            parquet(evidence,f"SELECT * FROM {table}",f"documents.{table}","intelligence",f"doc_{table}")
        for name in ("ida-pilot","wgi","cpia"):
            existing(wb,root / f"data/phase5a/{name}.parquet","silver",name.replace("-","_"),"processed_snapshot")
        path = root / "reports/phase5b/linkage-candidates.csv"
        parquet(wb,f"SELECT * FROM read_csv({literal(str(path))}, all_varchar=true, header=true)",
                str(path.relative_to(root)),"intelligence","explicit_reference_candidates","public_reference_audit")
        from procureiq.lakehouse_metrics import metric_queries
        local_mapping = {"silver":"silver", "gold":"gold", "intelligence":"intelligence", "bronze":"bronze"}
        for name, query in metric_queries(local_mapping).items():
            for prefix in ("quality","resolution","graph"):
                query = query.replace(f"intelligence.{prefix}_",f"{prefix}.")
            if any(term in query for term in ("intelligence.doc_", "intelligence.explicit_reference_candidates")):
                for item in outputs:
                    if item["stage"]=="intelligence":
                        query = query.replace(f"intelligence.{item['table']}",
                            f"read_parquet({literal(str(root/item['local_path']))})")
            value = wb.execute(query).fetchone()[0]
            baseline[name] = None if value is None else str(value)
        for table in wb.execute("SELECT table_name FROM information_schema.tables WHERE table_schema='gold'").fetchall():
            baseline[f"table.gold.{table[0]}"] = str(wb.execute(f"SELECT count(*) FROM gold.{quote(table[0])}").fetchone()[0])

    for name in REPORT_FILES:
        target=output / name.replace("/","__")
        copyfile(root/name,target)
        register(target,name,"reference")
    commands = ["databricks/sql/gold.sql", "databricks/sql/silver_core.sql", "procureiq/lakehouse_metrics.py", "procureiq/lakehouse_experiments.py"]
    for name in commands:
        target=output / Path(name).name
        copyfile(root/name,target)
        register(target,name,"support")
    config={"warehouse_release":release,"document_release":docs,"files":outputs,
            "baseline_metrics":baseline,"bronze_schema":bronze_schema,"configuration":configuration}
    config["release_id"] = sha256(json.dumps(config,sort_keys=True).encode()).hexdigest()
    (output/"release-manifest.json").write_text(json.dumps(config,indent=2)+"\n")
    fields = ["file","local_path","source","bytes","sha256","rows","stage","table","mode","target_volume_path"]
    with (root/"reports/phase6b/upload-manifest.csv").open("w",newline="") as stream:
        writer=csv.DictWriter(stream,fields,extrasaction="ignore")
        writer.writeheader()
        writer.writerows(outputs)
        path=output/"release-manifest.json"
        writer.writerow({"file":path.name,"local_path":str(path.relative_to(root)), "source":"generated release manifest",
                         "bytes":path.stat().st_size,"sha256":sha(path),"stage":"manifest","mode":"control",
                         "target_volume_path":f"/Volumes/{{catalog}}/{{bronze}}/{{volume}}/{output.name}/{path.name}"})
    result={"release":config["release_id"],"files":len(outputs)+1,
            "upload_bytes":sum(x["bytes"] for x in outputs)+path.stat().st_size,"metrics":baseline,
            "seconds":round(perf_counter()-start,3)}
    (root/"reports/phase6b/local-results.json").write_text(json.dumps(result,indent=2)+"\n")
    return result


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,default=Path("data/databricks/procureiq_6b"))
    options=parser.parse_args()
    print(json.dumps(run(Path.cwd(),options.output.resolve()),indent=2))
