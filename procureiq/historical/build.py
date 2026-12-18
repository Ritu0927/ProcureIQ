"""Build an isolated H2 warehouse and its Databricks transfer package."""
import csv
from hashlib import file_digest
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb

from procureiq.geography import geography
from procureiq.profile import verify
from procureiq.sectors import catalog
from procureiq.warehouse.bronze import CACHE_FORMAT, check_schema, export_table, literal, signature

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
STAGED = ROOT / "data/historical/h1/snapshot"
RELEASES = ROOT / "data/historical/h2/releases"
CANONICAL = ROOT / "procureiq/warehouse"
FROZEN_ID = "24936275e4b7894f5ff3b335890dc673ff1b6084"
FROZEN_HASH = "cfbedccdbac0f23417afc2f5930a3e8a6d6a9b354b030d15eefda838969489e7"

TABLES = {
    "bronze.awards": ["source_id", "source_row"],
    "bronze.sources": ["source_id"],
    "bronze.reference_sources": ["source_id"],
    "silver.historical_contracts": ["contract_id"],
    "silver.historical_allocations": ["contract_id", "supplier_id"],
    "silver.historical_suppliers": ["supplier_id"],
    "silver.historical_award_context": ["source_id", "source_row"],
    "silver.historical_quarantine": ["source_id", "source_row"],
    "silver.current_contracts": ["contract_id"],
    "silver.current_supplier_keys": ["supplier_id"],
    "silver.legacy_awards": ["source_id", "source_row"],
    "silver.projects": ["project_id"],
    "silver.project_sectors": ["project_id", "source_id", "source_row"],
    "silver.project_sector_reference": ["sector_pair_id"],
    "silver.geography_reference": ["source_key"],
    "silver.step_supplier_id_review": ["raw_supplier_id"],
}


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def result_row(db, sql):
    return [str(value) if value is not None else None for value in db.execute(sql).fetchone()]


def validation_queries():
    queries = json.loads((HERE / "checks.json").read_text())
    for table, keys in TABLES.items():
        schema, name = table.split(".")
        reference = "{" + schema + "}." + name
        columns = ", ".join(keys)
        null_check = " OR ".join(f"{key} IS NULL" for key in keys)
        queries[f"{table}_key_errors"] = (
            f"SELECT COUNT(*) FROM (SELECT {columns} FROM {reference} GROUP BY {columns} "
            f"HAVING COUNT(*) > 1 OR {null_check}) violations"
        )
    return queries


def build(stage, frozen, manifest, release):
    landing = stage / "upload"
    landing.mkdir()
    raw = STAGED / manifest["file"]
    spec = {"headers": manifest["headers"], "sheet": None, "source": "DS04691"}
    with raw.open(encoding="utf-8-sig", newline="") as handle:
        check_schema("DS04691", next(csv.reader(handle, strict=True)), spec["headers"])

    source_id = signature({"dataset": "DS04691", "manifest": manifest})
    with duckdb.connect(str(stage / "historical.duckdb")) as db:
        db.execute(f"ATTACH {literal(frozen)} AS frozen (READ_ONLY)")
        db.execute("SET TimeZone='UTC'")
        db.execute("CREATE SCHEMA bronze; CREATE SCHEMA audit; CREATE SCHEMA gold")
        bronze_path = landing / "bronze_awards.parquet"
        export_table(db, raw, bronze_path, spec, source_id, release, 2)
        db.execute(f"CREATE TABLE bronze.awards AS SELECT * FROM read_parquet({literal(bronze_path)})")
        db.execute("""CREATE TABLE bronze.sources AS SELECT ? AS source_id, 'DS04691' AS dataset,
            ? AS source_url, ? AS landing_url, ?::TIMESTAMPTZ AS retrieval_at, ?::DATE AS publisher_as_of,
            ? AS sha256, ?::BIGINT AS bytes, ? AS source_file, ? AS schema_version""",
            [source_id, manifest["resolved_url"], manifest["landing"], manifest["retrieved_utc"],
             manifest["publisher_metadata"]["catalog_data_as_of"], manifest["sha256"], manifest["bytes"],
             manifest["file"], signature(spec)])
        db.execute("CREATE TABLE audit.quality_config AS SELECT * FROM frozen.audit.quality_config")
        silver = (CANONICAL / "silver.sql").read_text()
        db.execute(silver.split("CREATE TABLE silver.source_provenance")[0])
        db.execute(silver[silver.index("CREATE TEMP TABLE current_award_rows"):
                          silver.index("CREATE TABLE silver.legacy_contract_awards")]
                   .replace("DS00005:", "DS04691:"))
        db.execute((HERE / "silver.sql").read_text())
        load_references(db)
        definitions = (HERE / "gold.sql").read_text()
        db.execute(definitions.format(gold="gold", silver="silver"))
        queries = validation_queries()
        results = {key: result_row(db, sql.format(bronze="bronze", silver="silver", gold="gold"))
                   for key, sql in queries.items()}
        expected = json.loads((HERE / "expected.json").read_text())
        expected.update({key: ["0"] for key in results if key.endswith("_key_errors")})
        if results != expected:
            raise ValueError({key: (expected.get(key), results.get(key)) for key in results.keys() | expected.keys()
                              if results.get(key) != expected.get(key)})
        files = []
        for table, keys in TABLES.items():
            path = landing / (table.replace(".", "_") + ".parquet")
            if path != bronze_path:
                db.execute(f"COPY {table} TO {literal(path)} (FORMAT PARQUET, COMPRESSION ZSTD)")
            files.append({"table": table, "keys": keys, "path": path.name, "bytes": path.stat().st_size,
                          "sha256": digest(path), "rows": db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0],
                          "columns": [cell[0] for cell in db.execute(f"DESCRIBE {table}").fetchall()]})
        db.execute("DETACH frozen")
    verify(raw, manifest)
    if digest(frozen) != FROZEN_HASH:
        raise ValueError("Frozen warehouse checksum changed")
    upload_manifest = {"release": release, "freeze_commit": FROZEN_ID, "source": manifest, "files": files,
                       "gold_sql": definitions, "queries": queries, "duckdb_results": results}
    manifest_path = landing / "h2-manifest.json"
    manifest_path.write_text(json.dumps(upload_manifest, indent=2) + "\n")
    (stage / "validation.json").write_text(json.dumps({"release": release, "duckdb_results": results,
        "upload_manifest_sha256": digest(manifest_path)}, indent=2) + "\n")


def load_references(db):
    reference = catalog(db)
    db.execute("""CREATE TABLE silver.project_sector_reference (
        sector_pair_id VARCHAR, major_sector_raw VARCHAR, sector_raw VARCHAR, sector VARCHAR, subsector VARCHAR,
        sector_name VARCHAR, subsector_name VARCHAR, harmonized_parent VARCHAR, taxonomy_version VARCHAR,
        mapping_status VARCHAR, curated_version VARCHAR, mapping_provenance VARCHAR, reference_codes VARCHAR)""")
    db.executemany("INSERT INTO silver.project_sector_reference VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", [
        (signature([row["major_sector_raw"], row["sector_raw"]]), row["major_sector_raw"], row["sector_raw"],
         row["sector"], row["subsector"], row["sector_name"], row["subsector_name"], row["harmonized_parent"],
         row["version"], row["status"], row["curated_version"], row["mapping_provenance"],
         json.dumps(row["reference_codes"])) for row in reference])
    db.execute("""CREATE TABLE silver.geography_reference (
        source_key VARCHAR, example_raw_label VARCHAR, geography_key VARCHAR, display_name VARCHAR,
        geography_kind VARCHAR)""")
    labels = db.execute("""SELECT source_key, MIN(raw_label) FROM (
        SELECT country_key AS source_key, country_raw AS raw_label FROM silver.historical_contracts
        UNION ALL SELECT supplier_country_key, supplier_country_raw FROM silver.historical_allocations
        UNION ALL SELECT country_key, country_raw FROM silver.current_contracts
        UNION ALL SELECT country_key, country_raw FROM silver.legacy_awards
        ) labels WHERE source_key IS NOT NULL GROUP BY source_key""").fetchall()
    values = []
    for key, label in labels:
        item = geography(key, label)
        values.append((key, label, item.key, item.label, item.kind))
    db.executemany("INSERT INTO silver.geography_reference VALUES (?, ?, ?, ?, ?)", values)


def main():
    manifest = json.loads((STAGED / "manifest.json").read_text())
    if manifest["dataset_id"] != "DS04691":
        raise ValueError("H2 requires the H1 DS04691 snapshot")
    verify(STAGED / manifest["file"], manifest)
    release_id = json.loads((ROOT / "reports/phase3-metrics.json").read_text())["release_id"]
    frozen = ROOT / "data/warehouse/releases" / release_id / "procureiq.duckdb"
    if digest(frozen) != FROZEN_HASH:
        raise ValueError("Frozen warehouse is not the H1 reference snapshot")
    inputs = [*sorted(HERE.glob("*.*")), CANONICAL / "silver.sql", CANONICAL / "bronze.py",
              ROOT / "procureiq/geography.py", ROOT / "procureiq/sectors.py", ROOT / "procureiq/sector_reference.json"]
    release = signature({"snapshot": manifest, "frozen": FROZEN_HASH, "bronze_format": CACHE_FORMAT,
                         "code": {path.name: digest(path) for path in inputs}})
    RELEASES.mkdir(parents=True, exist_ok=True)
    target = RELEASES / release
    if target.exists():
        landing = target / "upload"
        validation = json.loads((target / "validation.json").read_text())
        if validation["release"] != release or digest(landing / "h2-manifest.json") != validation["upload_manifest_sha256"]:
            raise ValueError("Existing H2 release does not match its manifest")
        for item in json.loads((landing / "h2-manifest.json").read_text())["files"]:
            verify(landing / item["path"], item)
        with duckdb.connect(str(target / "historical.duckdb"), read_only=True) as db:
            for key, query in validation_queries().items():
                if result_row(db, query.format(bronze="bronze", silver="silver", gold="gold")) != validation["duckdb_results"][key]:
                    raise ValueError(f"Existing DuckDB release drift: {key}")
        print(f"H2_REUSED {target}")
        return
    with TemporaryDirectory(dir=RELEASES) as folder:
        stage = Path(folder) / "release"
        stage.mkdir()
        build(stage, frozen, manifest, release)
        stage.rename(target)
    print(f"H2_READY {target}")


if __name__ == "__main__":
    main()
