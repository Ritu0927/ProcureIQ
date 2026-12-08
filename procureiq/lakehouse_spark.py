"""Execute the unchanged lakehouse SQL against public Parquet in local Apache Spark."""
from decimal import Decimal
import json
from pathlib import Path
from time import perf_counter

from pyspark.sql import SparkSession

from procureiq.lakehouse_metrics import metric_queries, quality_checks


def run(root):
    started=perf_counter()
    package=root/"data/databricks/procureiq_6b"
    manifest=json.loads((package/"release-manifest.json").read_text())
    scope={key:key for key in ("bronze","silver","gold","intelligence")}
    spark=(SparkSession.builder.master("local[4]").appName("ProcureIQ migration parity")
           .config("spark.ui.enabled","false").config("spark.sql.session.timeZone","UTC")
           .config("spark.sql.shuffle.partitions","8")
           .config("spark.sql.warehouse.dir",str(package.parent/"spark-warehouse"))
           .getOrCreate())
    spark.sparkContext.setLogLevel("ERROR")

    try:
        for schema in scope.values():
            spark.sql(f"CREATE DATABASE IF NOT EXISTS {schema}")
        for item in manifest["files"]:
            if item["table"]:
                path=package/item["file"]
                spark.sql(f"CREATE TABLE {item['stage']}.`{item['table']}` USING PARQUET LOCATION '{path.as_uri()}'")
        for name in ("silver_core.sql","gold.sql"):
            template=(package/name).read_text().format(**scope,
                allocation_tolerance=manifest["configuration"]["quality"]["allocation_tolerance_usd"])
            for statement in template.split(";"):
                if statement.strip():
                    spark.sql(statement)
        queries=metric_queries(scope)
        for key in manifest["baseline_metrics"]:
            if key.startswith("table.gold."):
                queries[key]=f"SELECT count(*) FROM {key.removeprefix('table.')}"
        comparison={}
        failures=[]
        for name,query in queries.items():
            value=spark.sql(query).first()[0]
            baseline=manifest["baseline_metrics"][name]
            comparison[name]=str(value) if value is not None else None
            if (value is None)!=(baseline is None) or (value is not None and Decimal(str(value))!=Decimal(baseline)):
                failures.append(name)
        checks={name:str(spark.sql(query).first()[0]) for name,query in quality_checks(scope).items()}
        failures.extend(name for name,count in checks.items() if count=="None" or Decimal(count)!=0)
        report={"engine":f"Apache Spark {spark.version} local mode","release":manifest["release_id"],"failures":failures,
                "metrics":comparison,"quality_results":checks,"seconds":round(perf_counter()-started,3)}
        (root/"reports/phase6b/local-spark-validation.json").write_text(json.dumps(report,indent=2)+"\n")
        return report
    finally:
        spark.stop()


if __name__=="__main__":
    result=run(Path.cwd())
    print(json.dumps({k:v for k,v in result.items() if k not in {"metrics","quality_results"}},indent=2))
    raise SystemExit(bool(result["failures"]))
