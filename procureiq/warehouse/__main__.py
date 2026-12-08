"""Build the local Phase 3 warehouse from an existing, verified public snapshot."""
import argparse
import csv
from datetime import datetime, timezone
from decimal import Decimal
import fcntl
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from uuid import uuid4

import duckdb

from procureiq.profile import verify
from procureiq.warehouse.bronze import HERE, materialize, quote, signature


def utc():
    return datetime.now(timezone.utc).isoformat()


def config_tables(db, config):
    db.execute("CREATE SCHEMA audit")
    expected = json.loads((HERE / "config.json").read_text())
    if set(config) != set(expected):
        raise ValueError("Unexpected configuration sections")
    for section, values in config.items():
        defaults = expected[section]
        if set(values) != set(defaults):
            raise ValueError(f"Unexpected {section} configuration keys")
        for key, value in values.items():
            if isinstance(defaults[key], str):
                if not isinstance(value, str) or not value.strip():
                    raise ValueError(f"{key} must be a nonblank string")
            elif isinstance(defaults[key], int):
                if type(value) is not int or value <= 0:
                    raise ValueError(f"{key} must be a positive integer")
            elif type(value) not in (float, int) or not 0 <= value <= 1:
                raise ValueError(f"{key} must be within [0, 1]")
        weights = [value for key, value in values.items() if key.startswith("weight_")]
        if abs(sum(weights) - 1) > 1e-9:
            raise ValueError(f"{section} weights must add to one")
        names = ", ".join(f"? AS {quote(key)}" for key in values)
        db.execute(f"CREATE TABLE audit.{section}_config AS SELECT {names}", list(values.values()))
    link = config["link"]
    if link["high_threshold"] < link["ambiguous_threshold"]:
        raise ValueError("High-confidence threshold must be at least the ambiguous threshold")


def load_reviews(db, path):
    if path is None:
        return
    fields = ["contract_id", "notice_id", "decision", "reviewer", "evidence_reference", "reviewed_at"]
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle, strict=True)
        if reader.fieldnames != fields:
            raise ValueError("Unexpected independent review columns")
        rows = [[record[field] for field in fields] for record in reader]
    for row in rows:
        reviewed_at = datetime.fromisoformat(row[-1])
        if reviewed_at.tzinfo is None or reviewed_at > datetime.now(timezone.utc):
            raise ValueError("Review timestamp must include an offset and be in the past")
        db.execute("INSERT INTO resolution.reviews VALUES (?, ?, ?, ?, ?, ?)", row)
    invalid = db.execute("""
        SELECT count(*) FROM resolution.reviews r LEFT JOIN resolution.candidates c
            ON r.contract_id = c.contract_id AND r.notice_id = c.notice_id
        WHERE c.contract_id IS NULL OR (r.decision = 'verified' AND c.disqualifier)
    """).fetchone()[0]
    if invalid:
        raise ValueError(f"{invalid} reviews reference absent or temporally disqualified candidates")


def safe_cell(value):
    if isinstance(value, str) and (value.lstrip().startswith(("=", "+", "-", "@"))
                                   or value.startswith(("\t", "\r", "\n"))):
        return "'" + value
    return value


def export_review(db, path):
    result = db.execute("""SELECT * FROM resolution.manual_review
        ORDER BY review_stratum, contract_id, candidate_rank NULLS LAST, notice_id""")
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow([field[0] for field in result.description])
        for row in result.fetchall():
            writer.writerow([safe_cell(value) for value in row])


def encode_json(value):
    if isinstance(value, Decimal):
        return str(value)
    return value.isoformat()


def build(snapshot, warehouse, config_path=None, reviews=None):
    snapshot, warehouse = snapshot.resolve(), warehouse.resolve()
    manifest = json.loads((snapshot / "manifest.json").read_text())
    config = json.loads((config_path or HERE / "config.json").read_text())
    implementation = {
        path.name: path.read_text() for path in sorted(HERE.iterdir())
        if path.suffix in (".py", ".sql", ".json")
    }
    key = signature({"manifest": manifest, "config": config, "implementation": implementation,
                     "duckdb": duckdb.__version__, "reviews": reviews.read_text() if reviews else None})
    warehouse.mkdir(parents=True, exist_ok=True)
    release = warehouse / "releases" / key
    release.parent.mkdir(exist_ok=True)
    cache = warehouse / "bronze"
    cache.mkdir(exist_ok=True)
    run_id = uuid4().hex
    started = perf_counter()

    def log(event, **details):
        record = {"event": event, "run_id": run_id, "release_id": key, "at": utc(), **details}
        with (warehouse / "runs.jsonl").open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, default=encode_json) + "\n")
        print(json.dumps(record, default=encode_json), flush=True)

    with (warehouse / ".build.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        stage = "input_verification"
        try:
            log("started")
            if release.exists():
                for meta in manifest.values():
                    verify(snapshot / meta["file"], meta)
                log("reused_release", elapsed_seconds=round(perf_counter() - started, 3))
                return release
            with TemporaryDirectory(dir=release.parent) as folder:
                staging = Path(folder) / "release"
                staging.mkdir()
                stages = {}
                with duckdb.connect(str(staging / "procureiq.duckdb")) as db:
                    db.execute("SET threads = 4")
                    db.execute("SET memory_limit = '4GB'")
                    db.execute("SET TimeZone = 'UTC'")
                    config_tables(db, config)
                    for stage_name in ("bronze", "silver", "linkage", "linkage_publish", "quality", "gold", "graph", "validation"):
                        stage = stage_name
                        mark = perf_counter()
                        if stage == "bronze":
                            bronze = materialize(db, snapshot, manifest, cache, run_id)
                        elif stage == "validation":
                            from procureiq.warehouse.validate import collect
                            metrics = collect(db)
                            export_review(db, staging / "manual-match-review.csv")
                        else:
                            db.execute((HERE / f"{stage}.sql").read_text())
                            if stage == "linkage":
                                load_reviews(db, reviews)
                        stages[stage] = round(perf_counter() - mark, 3)
                        log("stage_completed", stage=stage, elapsed_seconds=stages[stage])
                    db.execute("CHECKPOINT")
                report = {"run_id": run_id, "release_id": key, "completed_at": utc(),
                          "elapsed_seconds": round(perf_counter() - started, 3),
                          "stage_seconds": stages, "bronze": bronze, **metrics}
                (staging / "metrics.json").write_text(json.dumps(report, indent=2, default=encode_json) + "\n")
                staging.rename(release)
            log("published_release", elapsed_seconds=report["elapsed_seconds"])
            return release
        except Exception as error:
            log("failed", stage=stage, error=str(error))
            raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("warehouse", type=Path)
    parser.add_argument("--config", type=Path)
    parser.add_argument("--independent-reviews", type=Path)
    args = parser.parse_args()
    print(build(args.snapshot, args.warehouse, args.config, args.independent_reviews))


if __name__ == "__main__":
    main()
