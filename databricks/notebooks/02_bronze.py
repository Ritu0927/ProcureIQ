# Databricks notebook source
# MAGIC %run ./00_common

# COMMAND ----------

from pyspark.sql import functions as F, types as T

manifest = load_manifest()
release = manifest["release_id"]
spark.sql(f"""MERGE INTO {ledger} t USING (SELECT :release AS release_id) s
           ON t.release_id=s.release_id
           WHEN NOT MATCHED THEN INSERT (release_id,bound_at) VALUES (s.release_id,current_timestamp())""",
          args={"release":release})
items = [item for item in manifest["files"] if item["stage"]=="bronze"]
for item in items:
    checked_file(item)
    if item["mode"]=="lossless_source_rows":
        spec = manifest["bronze_schema"][item["table"]]
        raw_types = [T.StructField(name,T.StringType()) for name in spec["headers"]]
        raw_types.extend([T.StructField("source_row",T.LongType())] +
                         [T.StructField(name,T.StringType()) for name in
                          ("source_id","bronze_ingestion_run_id","schema_version")])
        schema = T.StructType(raw_types)
        path = str(package_dir/item["file"])
        inferred = spark.read.parquet(path)
        if inferred.schema.simpleString() != schema.simpleString() or inferred.columns != item["columns"]:
            raise ValueError(f"Publisher row schema drift: {item['table']}")
        frame = spark.read.schema(schema).parquet(path)
        if (frame.count()!=item["rows"] or
            frame.select("source_id","source_row").distinct().count()!=item["rows"]):
            raise ValueError(f"Source count or key failure: {item['table']}")
        frame = (frame.withColumn("_migration_release",F.lit(release))
                 .withColumn("_upload_file_sha256",F.lit(item["sha256"]))
                 .withColumn("_delta_ingested_at",F.current_timestamp()))
        frame.createOrReplaceTempView("piq_bronze_staging")
        table = f"{schemas['bronze']}.`{item['table']}`"
        spark.sql(f"""CREATE TABLE IF NOT EXISTS {table} USING DELTA
                    TBLPROPERTIES ('delta.columnMapping.mode'='name')
                    AS SELECT * FROM piq_bronze_staging WHERE false""")
        # The archived publisher snapshot key uses original workbook or CSV row coordinates.
        spark.sql(f"""MERGE INTO {table} t USING piq_bronze_staging s
                  ON t._migration_release=s._migration_release AND t.source_id=s.source_id AND t.source_row=s.source_row
                  WHEN NOT MATCHED THEN INSERT *""")
        if spark.table(table).filter(F.col("_migration_release")==release).count()!=item["rows"]:
            raise ValueError(f"Bronze reconciliation failed: {table}")
    else:
        load_snapshot(item,release)

print(f"BRONZE_READY {release} {len(items)} tables")
