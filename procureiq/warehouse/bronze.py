"""Validated snapshot-to-Parquet conversion with reusable artifact provenance."""
import csv
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import openpyxl

from procureiq.profile import verify

HERE = Path(__file__).parent
SCHEMA = json.loads((HERE / "schema.json").read_text())
NULL_TOKEN = "__PROCUREIQ_XLSX_NULL_8ad792bc__"
CACHE_FORMAT = 2


def signature(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def literal(value):
    return "'" + str(value).replace("'", "''") + "'"


def quote(name):
    return '"' + name.replace('"', '""') + '"'


def check_schema(name, actual, expected):
    if list(actual) != expected:
        raise ValueError(f"Schema change in {name}: expected {expected!r}, got {list(actual)!r}")


def csv_query(path, headers, from_workbook):
    columns = ", ".join(f"{literal(header)}: 'VARCHAR'" for header in headers)
    nonnull = ", ".join(literal(header) for header in headers)
    null_handling = (f"nullstr={literal(NULL_TOKEN)}" if from_workbook
                     else f"force_not_null=[{nonnull}]")
    return (f"read_csv({literal(path)}, columns={{{columns}}}, auto_detect=false, header=true, "
            f"delim=',', quote='\"', escape='\"', {null_handling}, "
            "strict_mode=true, parallel=false, max_line_size=10000000)")


def export_table(db, input_path, output_path, spec, source_id, run_id, start_row):
    fields = ", ".join(quote(header) for header in spec["headers"])
    version = signature(spec)
    db.execute(f"""
        COPY (SELECT {fields}, row_number() over () + {start_row - 1} AS source_row,
              {literal(source_id)} AS source_id, {literal(run_id)} AS bronze_ingestion_run_id,
              {literal(version)} AS schema_version
              FROM {csv_query(input_path, spec['headers'], spec['sheet'] is not None)})
        TO {literal(output_path)} (FORMAT PARQUET, COMPRESSION ZSTD)
    """)


def write_sheet(sheet, name, spec, temp_csv):
    records = iter(sheet.values)
    banner = next(records)[0]
    check_schema(name, next(records), spec["headers"])
    if "publisher_fields" in spec:
        check_schema(f"{name} publisher fields", next(records), spec["publisher_fields"])
    with temp_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(spec["headers"])
        for row in records:
            if NULL_TOKEN in row:
                raise ValueError(f"Unexpected reserved null marker in {name}")
            # Retain workbook row coordinates even when a row is blank.
            writer.writerow([NULL_TOKEN if value is None else value for value in row])
    return banner


def materialize(db, snapshot, manifest, cache, run_id):
    db.execute("CREATE SCHEMA bronze")
    db.execute("""CREATE TABLE bronze.sources (
        source_id VARCHAR PRIMARY KEY, dataset VARCHAR, source_url VARCHAR, landing_url VARCHAR,
        retrieval_at TIMESTAMPTZ, sha256 VARCHAR, bytes BIGINT, source_file VARCHAR
    )""")
    db.execute("""CREATE TABLE bronze.table_manifest (
        table_name VARCHAR PRIMARY KEY, source_id VARCHAR, sheet VARCHAR, publisher_banner VARCHAR,
        schema_version VARCHAR, bronze_ingestion_run_id VARCHAR, row_count BIGINT, parquet_path VARCHAR
    )""")
    if set(manifest) != {spec["source"] for spec in SCHEMA.values()}:
        raise ValueError("Source manifest dataset names differ from the approved schema")
    results = {}
    for source, meta in manifest.items():
        path = snapshot / meta["file"]
        verify(path, meta)
        source_id = signature({"dataset": source, "manifest": meta})
        db.execute("INSERT INTO bronze.sources VALUES (?, ?, ?, ?, ?, ?, ?, ?)", [
            source_id, source, meta["resolved_url"], meta["landing"], meta["retrieved_utc"],
            meta["sha256"], meta["bytes"], meta["file"],
        ])
        specs = {name: spec for name, spec in SCHEMA.items() if spec["source"] == source}
        artifact = cache / signature({"source": source_id, "schema": specs, "bronze_format": CACHE_FORMAT})
        reused = artifact.exists()
        if not reused:
            with TemporaryDirectory(dir=cache) as folder:
                staging = Path(folder) / "artifact"
                staging.mkdir()
                banners = {}
                if meta["format"] == "csv":
                    name, spec = next(iter(specs.items()))
                    with path.open(encoding="utf-8-sig", newline="") as handle:
                        check_schema(name, next(csv.reader(handle, strict=True)), spec["headers"])
                    export_table(db, path, staging / f"{name}.parquet", spec, source_id, run_id, 2)
                elif meta["format"] == "xlsx":
                    workbook = openpyxl.load_workbook(path, read_only=True, data_only=True)
                    try:
                        check_schema("workbook sheets", workbook.sheetnames,
                                     [spec["sheet"] for spec in specs.values()])
                        for name, spec in specs.items():
                            intermediate = Path(folder) / f"{name}.csv"
                            banners[name] = write_sheet(workbook[spec["sheet"]], name, spec, intermediate)
                            export_table(db, intermediate, staging / f"{name}.parquet", spec,
                                         source_id, run_id, 4 if "publisher_fields" in spec else 3)
                            intermediate.unlink()
                    finally:
                        workbook.close()
                else:
                    raise ValueError(f"Unsupported source format: {meta['format']}")
                (staging / "artifact.json").write_text(json.dumps({"run_id": run_id, "banners": banners}))
                staging.rename(artifact)
        artifact_meta = json.loads((artifact / "artifact.json").read_text())
        for name, spec in specs.items():
            parquet = artifact / f"{name}.parquet"
            db.execute(f"CREATE VIEW bronze.{name} AS SELECT * FROM read_parquet({literal(parquet)})")
            count = db.execute(f"SELECT count(*) FROM bronze.{name}").fetchone()[0]
            db.execute("INSERT INTO bronze.table_manifest VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                       [name, source_id, spec["sheet"], artifact_meta["banners"].get(name),
                        signature(spec), artifact_meta["run_id"], count, str(parquet)])
            results[name] = {"rows": count, "reused": reused}
    return results
