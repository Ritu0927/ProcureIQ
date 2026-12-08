# Databricks notebook source
# MAGIC %run ./00_common

# COMMAND ----------

if settings["create_catalog"].lower()=="true":
    spark.sql(f"CREATE CATALOG IF NOT EXISTS `{settings['catalog']}`")
for namespace in schemas.values():
    spark.sql(f"CREATE SCHEMA IF NOT EXISTS {namespace}")
spark.sql(f"CREATE VOLUME IF NOT EXISTS {volume}")
spark.sql(f"""CREATE TABLE IF NOT EXISTS {ledger}
              (release_id STRING NOT NULL, bound_at TIMESTAMP NOT NULL) USING DELTA""")
print(f"SETUP_READY {package_dir}")
