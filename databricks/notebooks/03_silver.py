# Databricks notebook source
# MAGIC %run ./00_common

# COMMAND ----------

manifest = load_manifest()
stage_tables(manifest,"silver")
# Quality and link tables are inputs of the canonical Gold SQL views.
stage_tables(manifest,"intelligence",prefix="quality_")
stage_tables(manifest,"intelligence",prefix="resolution_")
apply_views(manifest,"silver_core.sql")
print(f"SILVER_READY {manifest['release_id']}")
