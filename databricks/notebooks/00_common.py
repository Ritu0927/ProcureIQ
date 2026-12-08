# Databricks notebook source
"""Shared setup and transfer helpers for the immutable public pilot."""
from hashlib import file_digest, sha256
import json
from pathlib import Path
import re

DEFAULTS = {
    "catalog": "", "bronze": "piq_bronze", "silver": "piq_silver", "gold": "piq_gold",
    "intelligence": "piq_intelligence", "experiment": "piq_experiment", "volume": "public_upload",
    "package": "procureiq_6b", "expected_release": "", "create_catalog": "false",
}
for key, default in DEFAULTS.items():
    dbutils.widgets.text(key, default)

# COMMAND ----------

settings = {key: dbutils.widgets.get(key) for key in DEFAULTS}
settings["catalog"] = settings["catalog"] or spark.sql("SELECT current_catalog()").first()[0]
for key in ("catalog","bronze","silver","gold","intelligence","experiment","volume","package"):
    if not re.fullmatch("[A-Za-z_][A-Za-z0-9_]*",settings[key]):
        raise ValueError(f"Invalid identifier: {key}")
if len({settings[key] for key in ("bronze","silver","gold","intelligence","experiment")})!=5:
    raise ValueError("Layer schemas must have distinct names")
if settings["catalog"] in {"hive_metastore","system","samples"}:
    raise ValueError("Select a writable Unity Catalog catalog")
spark.conf.set("spark.sql.session.timeZone","UTC")
schemas = {stage:f"`{settings['catalog']}`.`{settings[stage]}`"
           for stage in ("bronze","silver","gold","intelligence","experiment")}
volume = f"{schemas['bronze']}.`{settings['volume']}`"
package_dir = Path("/Volumes",settings["catalog"],settings["bronze"],settings["volume"],settings["package"])
ledger = f"{schemas['bronze']}.release_binding"


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream,"sha256").hexdigest()


def load_manifest():
    manifest = json.loads((package_dir/"release-manifest.json").read_text())
    release = manifest.pop("release_id")
    computed = sha256(json.dumps(manifest,sort_keys=True).encode()).hexdigest()
    if release != computed or release != settings["expected_release"]:
        raise ValueError("Manifest mismatch. Set expected_release to the local exporter result.")
    manifest["release_id"] = release
    current = [row.release_id for row in spark.table(ledger).select("release_id").limit(2).collect()]
    if current and current != [release]:
        raise ValueError("This schema set is bound to a different release. Use a separate schema prefix.")
    return manifest


def checked_file(item):
    name = item["file"]
    if Path(name).name != name:
        raise ValueError("Invalid package filename")
    path = package_dir/name
    if path.stat().st_size != item["bytes"] or digest(path) != item["sha256"]:
        raise ValueError(f"File integrity check failed: {name}")
    return path


def row_count(table):
    return spark.table(table).count()


def load_snapshot(item, release):
    """Materialize a validated immutable processed table, once per schema-set release."""
    from pyspark.sql import functions as F

    file = checked_file(item)
    table = f"{schemas[item['stage']]}.`{item['table']}`"
    frame = spark.read.parquet(str(file))
    if frame.columns != item["columns"] or frame.count() != item["rows"]:
        raise ValueError(f"Schema or row count changed for {file.name}")
    metadata = (frame.withColumn("_migration_release",F.lit(release))
                .withColumn("_upload_file_sha256",F.lit(item["sha256"]))
                .withColumn("_delta_ingested_at",F.current_timestamp()))
    metadata.createOrReplaceTempView("piq_staging")
    spark.sql(f"""CREATE TABLE IF NOT EXISTS {table} USING DELTA
              TBLPROPERTIES ('delta.columnMapping.mode'='name') AS SELECT * FROM piq_staging""")
    if row_count(table) != item["rows"]:
        raise ValueError(f"Delta target count differs for {table}")
    mismatch = spark.table(table).where(
        ~F.col("_migration_release").eqNullSafe(F.lit(release)) |
        ~F.col("_upload_file_sha256").eqNullSafe(F.lit(item["sha256"]))).limit(1).count()
    if mismatch:
        raise ValueError(f"Unexpected snapshot identity in {table}")


def stage_tables(manifest, stage, *, prefix=None):
    for item in manifest["files"]:
        if item["stage"] == stage and (prefix is None or item["table"].startswith(prefix)):
            load_snapshot(item,manifest["release_id"])


def apply_views(manifest, filename, *, evidence_only=False):
    item = next(item for item in manifest["files"] if item["file"]==filename)
    from decimal import Decimal

    tolerance = Decimal(str(manifest["configuration"]["quality"]["allocation_tolerance_usd"]))
    if not tolerance.is_finite() or tolerance < 0:
        raise ValueError("Invalid allocation tolerance")
    sql = checked_file(item).read_text().format(**schemas,allocation_tolerance=tolerance)
    for statement in sql.split(";"):
        if statement.strip() and ("institutional_evidence_coverage" in statement) == evidence_only:
            spark.sql(statement)


def metrics_module(manifest):
    import runpy

    item = next(row for row in manifest["files"] if row["file"]=="lakehouse_metrics.py")
    return runpy.run_path(str(checked_file(item)))
