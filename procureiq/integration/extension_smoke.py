"""Exercise the Phase 7 notebook against local Spark and frozen public Parquet."""
import argparse
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from pyspark.sql import SparkSession


def run(root,jars):
    package=root/"data/databricks/procureiq_6b"
    release=json.loads((package/"release-manifest.json").read_text())["release_id"]
    with TemporaryDirectory() as destination:
        spark=(SparkSession.builder.master("local[2]").appName("ProcureIQ Phase 7 extension acceptance")
            .config("spark.jars",jars).config("spark.ui.enabled","false")
            .config("spark.sql.extensions","io.delta.sql.DeltaSparkSessionExtension")
            .config("spark.sql.catalog.spark_catalog","org.apache.spark.sql.delta.catalog.DeltaCatalog")
            .config("spark.sql.warehouse.dir",destination).getOrCreate())
        try:
            spark.sparkContext.setLogLevel("ERROR")
            spark.sql("CREATE SCHEMA piq_gold")
            spark.sql("CREATE SCHEMA piq_intelligence")
            spark.sql("CREATE TABLE piq_gold.validated_release (release_id STRING) USING PARQUET")
            spark.sql("INSERT INTO piq_gold.validated_release VALUES (:release)",args={"release":release})
            for table in ("doc_units","doc_catalog","doc_observations","quality_issues"):
                path=package/f"intelligence__{table}.parquet"
                spark.sql(f"CREATE TABLE piq_intelligence.{table} USING PARQUET LOCATION '{path.as_uri()}'")
            widgets={"catalog":"spark_catalog"}
            dbutils=SimpleNamespace(widgets=SimpleNamespace(text=widgets.setdefault,get=widgets.__getitem__))
            scope={"spark":spark,"dbutils":dbutils}
            with redirect_stdout(io.StringIO()):
                for name in ("01_intelligence_extensions","02_validate_extensions"):
                    path=root/f"databricks/phase7/{name}.py"
                    exec(compile(path.read_text(),str(path),"exec"),scope)
            return {"environment":f"local Spark {spark.version} with Delta jars","remote_executed":False,
                    "certification":"local fixture populated from frozen release ID",**scope["report"]}
        finally:
            spark.stop()


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jars",required=True)
    args=parser.parse_args()
    report=run(Path.cwd(),args.jars)
    text=json.dumps(report,indent=2)+"\n"
    Path("reports/phase9a/extension-local.json").write_text(text)
    print(text)
