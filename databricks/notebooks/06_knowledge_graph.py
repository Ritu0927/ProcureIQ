# Databricks notebook source
# MAGIC %run ./00_common

# COMMAND ----------

manifest = load_manifest()
for prefix in ("graph_","doc_","explicit_reference_"):
    stage_tables(manifest,"intelligence",prefix=prefix)
apply_views(manifest,"gold.sql",evidence_only=True)
print(f"EVIDENCE_READY {manifest['release_id']}")
