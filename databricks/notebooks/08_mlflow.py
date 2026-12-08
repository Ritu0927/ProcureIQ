# Databricks notebook source
# MAGIC %run ./00_common

# COMMAND ----------

import runpy

manifest = load_manifest()
files = {Path(row["source"]).name:row for row in manifest["files"] if row["stage"]=="reference"}
required = ("experiment-registry.jsonl", "final-comparison.json", "final-questions.json",
            "selection-lock.json", "index-execution.json", "twin-input.json", "twin-results.json")
paths = {name:checked_file(files[name]) for name in required}
module = next(item for item in manifest["files"] if item["file"]=="lakehouse_experiments.py")
dbutils.widgets.text("experiment_path","")
experiment_path = dbutils.widgets.get("experiment_path")
runs = runpy.run_path(str(checked_file(module)))["track"](paths,manifest["release_id"],experiment_path)
for result in runs:
    print(f"IMPORTED_LOCAL_RUN {result['run_id']} {result['experiment']}")
