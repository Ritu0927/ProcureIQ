# Databricks notebook source
# MAGIC %run ./00_common

# COMMAND ----------

from decimal import Decimal

manifest = load_manifest()
base = manifest["baseline_metrics"]
expected_rules = set(metrics_module(manifest)["quality_checks"](schemas))
quality = spark.sql(f"""SELECT rule,violation FROM {schemas['gold']}.release_quality_results
                     WHERE release_id=:release""",args={"release":manifest["release_id"]}).collect()
if len(quality)!=len(expected_rules) or {row.rule for row in quality}!=expected_rules or any(row.violation is not False for row in quality):
    raise ValueError("Run 05_data_quality successfully on the same release before certification")
queries = metrics_module(manifest)["metric_queries"](schemas)
for name in base:
    if name.startswith("table.gold."):
        queries[name] = f"SELECT count(*) FROM {schemas['gold']}.`{name.split('.')[-1]}`"
comparisons = []
for name, query in queries.items():
    value = spark.sql(query).first()[0]
    expected = base[name]
    matched = (value is None and expected is None) or (
        value is not None and expected is not None and Decimal(str(value))==Decimal(expected))
    comparisons.append({"metric":name,"local":expected,"databricks":str(value) if value is not None else None,"matched":matched})
for item in manifest["files"]:
    if item["table"] is not None:
        name = f"{item['stage']}.{item['table']}"
        value = row_count(f"{schemas[item['stage']]}.`{item['table']}`")
        comparisons.append({"metric":f"table.{name}","local":str(item["rows"]),"databricks":str(value),"matched":value==item["rows"]})

report={"release_id":manifest["release_id"],"execution_engine":"databricks","comparisons":comparisons}
report["matched"] = sum(result["matched"] for result in comparisons)
report["failed"] = len(comparisons)-report["matched"]
result_path = package_dir/"databricks-validation.json"
result_path.write_text(json.dumps(report,indent=2)+"\n")
if report["failed"]:
    print(f"RELEASE_VALIDATION {report['matched']} matched {report['failed']} failed {result_path}")
    raise ValueError("Release parity checks failed. Download databricks-validation.json for diagnosis.")

certified = f"{schemas['gold']}.validated_release"
spark.sql(f"CREATE TABLE IF NOT EXISTS {certified} (release_id STRING, validated_at TIMESTAMP) USING DELTA")
spark.sql(f"""MERGE INTO {certified} t USING (SELECT :release AS release_id) s
  ON t.release_id=s.release_id WHEN NOT MATCHED THEN INSERT VALUES (s.release_id,current_timestamp())""",
  args={"release":manifest["release_id"]})

print(f"RELEASE_VALIDATION {report['matched']} matched {report['failed']} failed {result_path}")
