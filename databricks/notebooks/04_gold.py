# Databricks notebook source
# MAGIC %run ./00_common

# COMMAND ----------

manifest = load_manifest()
apply_views(manifest,"gold.sql")
print(f"GOLD_READY {manifest['release_id']}")
