# Databricks notebook source
# MAGIC %run ./00_common

# COMMAND ----------

from datetime import datetime, timezone

manifest = load_manifest()
checks = metrics_module(manifest)["quality_checks"](schemas)
quality_table = f"{schemas['gold']}.release_quality_results"
spark.sql(f"""CREATE TABLE IF NOT EXISTS {quality_table}
    (release_id STRING, rule STRING, observed STRING, violation BOOLEAN, checked_at TIMESTAMP)
    USING DELTA""")
results = []
for name, query in checks.items():
    value = spark.sql(query).first()[0]
    results.append((manifest["release_id"],name,str(value),value is None or value!=0,datetime.now(timezone.utc)))
spark.createDataFrame(results,spark.table(quality_table).schema).createOrReplaceTempView("piq_quality_results")
spark.sql(f"""MERGE INTO {quality_table} t USING piq_quality_results s
    ON t.release_id=s.release_id AND t.rule=s.rule
    WHEN MATCHED THEN UPDATE SET * WHEN NOT MATCHED THEN INSERT *""")
failures = [row[1] for row in results if row[3]]
if failures:
    raise ValueError(f"QUALITY_FAILED {failures}")
print(f"QUALITY_READY {len(results)} zero-violation checks")
