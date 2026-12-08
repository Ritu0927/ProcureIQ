"""Check the real upload files and exercise the Spark SQL logic in DuckDB locally."""
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import re
from time import perf_counter

import duckdb

from procureiq.lakehouse_export import sha
from procureiq.lakehouse_metrics import metric_queries, quality_checks
from procureiq.warehouse.bronze import literal


def compatible(sql):
    """Translate only the Spark expressions used by this release's local check."""
    sql = re.sub(r"`([^`]+)`",r'"\1"',sql)
    sql = re.sub(r"(UPPER\(TRIM\([^\n]+?\)\)|TRIM\([^\n]+?\)) RLIKE ('[^']+')",
                 r"regexp_full_match(\1,\2)",sql)
    sql = re.sub(r"try_to_timestamp\(([a-z_]+),'M/d/yyyy'\)",r"try_strptime(\1,'%m/%d/%Y')",sql)
    sql = re.sub(r"percentile\(", "quantile_cont(", sql)
    return sql.replace("LEFT ANTI JOIN","ANTI JOIN")


def run(root):
    started = perf_counter()
    p = root/"data/databricks/procureiq_6b/release-manifest.json"
    manifest=json.loads(p.read_text())
    release = manifest.pop("release_id")
    if sha256(json.dumps(manifest,sort_keys=True).encode()).hexdigest()!=release:
        raise ValueError("Upload manifest identity changed")
    namespaces={key:key for key in ("bronze","silver","intelligence","gold")}
    checked=0
    table_counts=0
    failures=[]
    with duckdb.connect() as db:
        db.execute("SET TimeZone='UTC'")
        db.execute("SET threads=4")
        for namespace in namespaces:
            db.execute(f"CREATE SCHEMA {namespace}")
        for item in manifest["files"]:
            path=root/item["local_path"]
            if not path.is_file() or path.stat().st_size!=item["bytes"] or sha(path)!=item["sha256"]:
                raise ValueError(f"File integrity mismatch for {path.name}")
            checked+=1
            if item["table"]:
                name=f"{item['stage']}.{item['table']}"
                db.execute(f"CREATE VIEW {name} AS SELECT * FROM read_parquet({literal(str(path))})")
                check=db.execute(f"SELECT * FROM {name} LIMIT 0")
                columns=[field[0] for field in check.description]
                if columns!=item["columns"] or db.execute(f"SELECT count(*) FROM {name}").fetchone()[0]!=item["rows"]:
                    failures.append(name)
                table_counts+=1
        for name in ("silver_core.sql","gold.sql"):
            sql=(p.parent/name).read_text().format(**namespaces,allocation_tolerance=manifest["configuration"]["quality"]["allocation_tolerance_usd"])
            db.execute(compatible(sql))
        metrics=metric_queries(namespaces)
        for name in manifest["baseline_metrics"]:
            if name.startswith("table.gold."):
                metrics[name]=f"SELECT count(*) FROM {name.removeprefix('table.')}"
        values={}
        for name,query in metrics.items():
            value=db.execute(query).fetchone()[0]
            expected=manifest["baseline_metrics"][name]
            values[name]=None if value is None else str(value)
            if (value is None) != (expected is None) or (value is not None and Decimal(str(value))!=Decimal(expected)):
                failures.append(name)
        checks={name:db.execute(compatible(query)).fetchone()[0] for name,query in quality_checks(namespaces).items()}
        failures.extend(name for name,val in checks.items() if val is None or val!=0)
    report={"release":release,"environment":"DuckDB with explicitly adapted Spark expressions",
            "files_integrity_checked":checked,"table_counts_and_schemas":table_counts,"metrics":values,
            "quality_checks":{name:str(val) for name,val in checks.items()},"failures":failures,
            "seconds":round(perf_counter()-started,3)}
    (root/"reports/phase6b/local-sql-validation.json").write_text(json.dumps(report,indent=2)+"\n")
    return report


if __name__=="__main__":
    result=run(Path.cwd())
    print(json.dumps({k:v for k,v in result.items() if k not in {"metrics","quality_checks"}},indent=2))
    raise SystemExit(bool(result["failures"]))
