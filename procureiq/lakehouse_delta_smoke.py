"""Exercise the actual Bronze cells against open-source Delta with a local landing path."""
import argparse
from pathlib import Path
import json
from tempfile import TemporaryDirectory
from time import perf_counter

from pyspark.sql import SparkSession


def run(root, jars):
    start=perf_counter()
    package=root/"data/databricks/procureiq_6b"
    manifest=json.loads((package/"release-manifest.json").read_text())
    with TemporaryDirectory(dir=package.parent) as directory:
        spark=(SparkSession.builder.master("local[4]").appName("ProcureIQ Delta merge smoke")
            .config("spark.jars",jars).config("spark.ui.enabled","false")
            .config("spark.sql.extensions","io.delta.sql.DeltaSparkSessionExtension")
            .config("spark.sql.catalog.spark_catalog","org.apache.spark.sql.delta.catalog.DeltaCatalog")
            .config("spark.sql.shuffle.partitions","8").config("spark.databricks.delta.snapshotPartitions","4")
            .config("spark.sql.session.timeZone","UTC").config("spark.sql.warehouse.dir",directory).getOrCreate())
        spark.sparkContext.setLogLevel("ERROR")
        try:
            spark.sql("CREATE SCHEMA bronze")
            spark.sql("CREATE TABLE bronze.release_binding (release_id STRING,bound_at TIMESTAMP) USING DELTA")
            code=(root/"databricks/notebooks/00_common.py").read_text()
            imports=code[:code.index("DEFAULTS")]
            helpers=code[code.index("def digest"):]
            scope={"spark":spark,"schemas":{"bronze":"bronze"},"settings":{"expected_release":manifest["release_id"]},
                   "ledger":"bronze.release_binding","package_dir":package}
            exec(compile(imports+helpers,"00_common.py","exec"),scope)
            task=(root/"databricks/notebooks/02_bronze.py").read_text().split("# COMMAND ----------",1)[1]
            task=compile(task,"02_bronze.py","exec")
            states=[]
            for _ in range(2):
                exec(task,scope)
                states.append({item["table"]:spark.table(f"bronze.`{item['table']}`").count()
                               for item in manifest["files"] if item["stage"]=="bronze"})
            if states[0]!=states[1] or spark.table("bronze.release_binding").count()!=1:
                raise ValueError("Delta replay altered Bronze counts or bound more than one release")
            report={"release":manifest["release_id"],"environment":f"local Spark {spark.version} and Delta Lake 4.0.0",
                    "runs":2,"bronze_table_counts":states[0],"seconds":round(perf_counter()-start,3)}
        finally:
            spark.stop()
    return report


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jars",required=True,help="Comma-delimited local Delta Spark and storage Maven JAR paths")
    args=parser.parse_args()
    result=run(Path.cwd(),args.jars)
    payload=json.dumps(result,indent=2)+"\n"
    Path("reports/phase6b/local-delta-validation.json").write_text(payload)
    print(payload)
