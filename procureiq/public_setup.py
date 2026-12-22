"""Materialize the public review snapshot from projected Parquet and publisher originals."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

import duckdb

from procureiq.documents import build, embedding, merge_layout, ocr, parse, plan_layout
from procureiq.documents.ingest import hash_file, write_json
from procureiq.experiments.prefix import rebuild
from procureiq.historical import build as history
from procureiq.warehouse.__main__ import config_tables, export_review
from procureiq.warehouse.bronze import literal
from procureiq.warehouse.validate import collect

ROOT = Path(__file__).resolve().parents[1]
INPUT = ROOT / "public_snapshot"
DATA = ROOT / "data"
DOCS = DATA / "documents"
MODEL = DATA / "models/e5"
REPORTS = ROOT / "reports"
SQL = ROOT / "procureiq/warehouse"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def load_tables(db, prefix):
    db.execute("SET threads=4; SET TimeZone='UTC'; CREATE SCHEMA bronze")
    for key, digest in read(INPUT / "checksums.json").items():
        if not key.startswith(prefix):
            continue
        table = key.removeprefix(prefix)
        if not re.fullmatch("[a-z_]+", table):
            raise ValueError(key)
        source = INPUT / (key + ".parquet")
        if hash_file(source) != digest:
            raise ValueError(f"Parquet checksum mismatch for {source}")
        # Materialize portable tables. Absolute paths in persistent views break relocation.
        db.execute(f'CREATE TABLE bronze."{table}" AS SELECT * FROM read_parquet(?)', [str(source)])


def structured(stage):
    warehouse = stage / "procureiq.duckdb"
    with duckdb.connect(str(warehouse)) as db:
        load_tables(db, "current_")
        config_tables(db, read(SQL / "config.json"))
        for step in ("silver", "linkage", "linkage_publish", "quality", "gold", "graph"):
            print("Building", step, flush=True)
            db.execute((SQL / f"{step}.sql").read_text())


    parity = read(INPUT / "parity.json")
    with duckdb.connect(str(stage / "historical.duckdb")) as db:
        load_tables(db, "historical_")
        db.execute(f"ATTACH {literal(warehouse)} AS frozen (READ_ONLY)")
        db.execute("CREATE SCHEMA audit; CREATE SCHEMA gold")
        db.execute("CREATE TABLE audit.quality_config AS SELECT * FROM frozen.audit.quality_config")
        sql = (SQL / "silver.sql").read_text()
        db.execute(sql.split("CREATE TABLE silver.source_provenance")[0])
        awards = sql[sql.index("CREATE TEMP TABLE current_award_rows"):
                     sql.index("CREATE TABLE silver.legacy_contract_awards")]
        db.execute(awards.replace("DS00005:", "DS04691:"))
        db.execute((history.HERE / "silver.sql").read_text())
        history.load_references(db)
        db.execute((history.HERE / "gold.sql").read_text().format(gold="gold", silver="silver"))
        results = {name: history.result_row(db, query.format(
            bronze="bronze", silver="silver", gold="gold"))
            for name, query in history.validation_queries().items()}
        if results != parity["databricks_results"]:
            raise ValueError(f"Historical controls diverged: {results}")
    return results


def fetch(row):
    digest = row["sha256"]
    url = row["download_url"]
    host = urlsplit(url).hostname or ""
    if not re.fullmatch("[0-9a-f]{64}", digest) or not host.endswith(".worldbank.org"):
        raise ValueError(f"Unexpected source for {row['document_id']}")
    target = DOCS / "blobs" / digest
    if target.exists():
        if hash_file(target) != digest:
            raise ValueError(f"Invalid cached original: {target}")
        return
    temp = target.with_suffix(".part")
    subprocess.run(["curl", "-fsSL", "--proto", "=https", "--retry", "3",
                    "--max-time", "180", "-o", str(temp), url], check=True)
    if hash_file(temp) != digest:
        raise ValueError(f"Publisher content changed: {url}. Expected {digest}")
    temp.replace(target)


def prepare_documents():
    (DOCS / "blobs").mkdir(parents=True, exist_ok=True)
    catalog = read(INPUT / "catalog.json")
    originals = [row for row in catalog if row.get("sha256")]
    if len({row["sha256"] for row in originals}) != 158:
        raise ValueError("Unexpected document cohort")
    print("Verifying publisher originals and E5 assets", flush=True)
    with ThreadPoolExecutor(max_workers=5) as pool:
        list(pool.map(fetch, originals))
    embedding.download(MODEL)
    write_json(DOCS / "catalog.json", catalog)
    write_json(DOCS / "cohort.json", read(INPUT / "cohort.json"))
    parse.parse_catalog(DOCS)
    native = DOCS / "parse-index.json"
    scanned = DOCS / "ocr-output-index.json"
    repaired = DOCS / "plan-final-index.json"
    ocr.run(DOCS, native, scanned)
    plan_layout.run(DOCS, native, repaired, merge_layout.SAMPLE, 2)
    index = DOCS / "release-parse-index.json"
    merge_layout.merge(DOCS, scanned, repaired, index, merge_layout.SAMPLE)
    return index


def install_tables():
    warehouse = DATA / "warehouse/releases/public-v1/procureiq.duckdb"
    ref = read(INPUT / "parity.json")
    historical = DATA / "historical/h2/releases" / ref["release"] / "historical.duckdb"
    if not warehouse.exists() or not historical.exists():
        with TemporaryDirectory(dir=DATA) as folder:
            stage = Path(folder)
            results = structured(stage)
            write_json(DATA / "public-controls.json", results)
            for target in (warehouse, historical):
                target.parent.mkdir(parents=True, exist_ok=True)
                (stage / target.name).replace(target)
    # The original upload digest identifies the benchmark. No new cloud run is implied.
    write_json(historical.with_name("validation.json"), {
        "release": ref["release"], "upload_manifest_sha256": ref["manifest_sha256"],
        "duckdb_results": read(DATA / "public-controls.json")})
    parity_dir = REPORTS / "historical-h2"
    parity_dir.mkdir(parents=True, exist_ok=True)
    write_json(parity_dir / "databricks-parity-operator-record.json", ref)
    write_json(REPORTS / "phase3-metrics.json", {"release_id": warehouse.parent.name})
    return warehouse


def diagnostics(warehouse):
    """Reconcile the public build against independently recorded source row counts."""
    profile = read(INPUT / "source-counts.json")
    with duckdb.connect(str(warehouse), read_only=True) as db:
        counts = {name: {"rows": db.execute(f'SELECT count(*) FROM bronze."{name}"').fetchone()[0]}
                  for name, in db.execute("SELECT table_name FROM bronze.table_manifest").fetchall()}
        if {name: item["rows"] for name, item in counts.items()} != profile:
            raise ValueError("Source row counts changed")
        metrics = collect(db)
        export_review(db, warehouse.with_name("manual-match-review.csv"))
    write_json(warehouse.with_name("metrics.json"), {"bronze": counts, **metrics})
    write_json(REPORTS / "world-bank-profile.json",
               {"tables": {name: {"row_count": count} for name, count in profile.items()}})


def verify():
    from decimal import Decimal
    from procureiq.api import read as api
    from procureiq.copilot.tools import ProcurementTools
    tools = ProcurementTools.local(ROOT, mode="duckdb")
    summary = api.portfolio(tools, api.Filters())["summary"]
    with duckdb.connect(str(tools.documents), read_only=True) as db:
        documents = db.execute("SELECT count(DISTINCT sha256) FROM catalog").fetchone()[0]
        pages = db.execute("SELECT count(*) FROM pages").fetchone()[0]
    actual = (summary["projects"], summary["contracts"], summary["eligible_contracts"],
              Decimal(str(summary["eligible_usd"])), summary["countries_economies"], documents, pages)
    if actual != (3777, 348335, 346110, Decimal("175570446902.28"), 139, 158, 4823):
        raise ValueError(f"Snapshot controls failed: {actual}")
    print("Verified portfolio and document totals:", actual, flush=True)


def main():
    if os.getenv("PROCUREIQ_DEMO") or os.getenv("PROCUREIQ_DATA_BACKEND", "duckdb") != "duckdb":
        raise SystemExit("Unset PROCUREIQ_DEMO and PROCUREIQ_DATA_BACKEND for local public setup")
    marker = DATA / ".public-build"
    signature = sha256((INPUT / "checksums.json").read_bytes()).hexdigest()
    if not marker.exists():
        if REPORTS.exists() or DATA.exists():
            raise SystemExit("Use a fresh checkout. Existing data and reports are preserved.")
        DATA.mkdir()
        marker.write_text(signature)
    if marker.read_text() != signature:
        raise SystemExit("Snapshot changed. Use a fresh checkout.")
    REPORTS.mkdir(exist_ok=True)
    warehouse = install_tables()
    diagnostics(warehouse)
    index = prepare_documents()
    release = build.build(DOCS, MODEL, warehouse, index)
    rebuild(release, MODEL, DATA / "phase5b")
    finish(release)


def recover_anchors(release):
    """Match public document locations without distributing text or reviewer notes."""
    from procureiq.documents.parse import normalized

    output = []
    with duckdb.connect(str(release / "documents.duckdb"), read_only=True) as db:
        for item in read(INPUT / "anchors.json"):
            rows = db.execute("""SELECT passage FROM observations
                WHERE document_id=? AND project_id=? AND page=? AND category=? ORDER BY id""",
                [item["document_id"], item["project_id"], item["page"], item["category"]]).fetchall()
            start = item["start"]
            for passage, in rows:
                text = normalized(passage).casefold()[start:start + item["length"]]
                if sha256(text.encode()).hexdigest() == item["anchor_sha256"]:
                    fields = ("project_id", "document_id", "page", "category", "role")
                    output.append({**{key: item[key] for key in fields}, "anchor": text})
                    break
            else:
                raise ValueError(f"Missing public evidence anchor in {item['document_id']}")
    directory = DATA / "reviewed"
    directory.mkdir(exist_ok=True)
    path = directory / "reviewed-passages.json"
    if path.exists() and read(path) != output:
        raise ValueError("Preserving existing local annotations. Use a fresh checkout.")
    write_json(path, output)


def finish(release):
    recover_anchors(release)
    for directory in ("phase4", "phase5b", "phase6", "phase7"):
        (REPORTS / directory).mkdir(exist_ok=True)
    write_json(REPORTS / "phase4/phase4-metrics.json", read(release / "metrics.json"))
    write_json(REPORTS / "phase5b/final-comparison.json", read(INPUT / "retrieval.json"))
    write_json(REPORTS / "phase5b/twin-input.json", read(INPUT / "twin-input.json"))
    write_json(REPORTS / "phase6/retrieval-smoke-anchors.json", read(INPUT / "retrieval-smoke-anchors.json"))
    verify()
    from procureiq.intelligence.evaluate import run
    result = run(ROOT)
    if result["failed"]:
        raise ValueError(result["failed"])
    print("Public snapshot ready. Start the API without PROCUREIQ_DEMO.")


if __name__ == "__main__":
    main()
