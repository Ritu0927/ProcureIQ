"""Read-only access to the validated H2 release and its award-series scopes."""
from contextlib import contextmanager
import json
from pathlib import Path
from typing import Literal

import duckdb

from procureiq.warehouse.bronze import literal

AwardSeries = Literal["all_step", "current_step", "historical_step"]
SERIES = {"all_step": ("DS04691", "DS00005"), "current_step": ("DS00005",),
          "historical_step": ("DS04691",)}
LABELS = {"all_step": "All STEP awards (FY2017 onward)", "current_step": "Current STEP awards (FY2020 onward)",
          "historical_step": "Historical STEP awards (FY2017–FY2019)"}
PARITY = Path(__file__).resolve().parents[1] / "reports/historical-h2/databricks-parity-operator-record.json"
NAMESPACE = "piq_history_h2_15933447"


def release_path(root):
    reference = json.loads(PARITY.read_text())
    path = root / "data/historical/h2/releases" / reference["release"]
    recorded = json.loads((path / "validation.json").read_text())
    if (recorded["release"] != reference["release"] or
        recorded["upload_manifest_sha256"] != reference["manifest_sha256"] or
        recorded["duckdb_results"] != reference["databricks_results"]):
        raise ValueError("Local H2 release metadata does not match the validated Databricks deployment")
    return path / "historical.duckdb"


def series_filter(series, alias="c"):
    return (f"{alias}.award_series IN (" + ", ".join("?" for _ in SERIES[series]) + ")", list(SERIES[series]))


@contextmanager
def connection(tools, *, remote=True):
    backend = getattr(tools, "analytics_backend", None)
    if remote and backend:
        with backend.connection() as db:
            yield db
    else:
        with duckdb.connect() as db:
            db.execute(f"ATTACH {literal(tools.warehouse)} AS certified (READ_ONLY)")
            db.execute("USE certified")
            db.execute(f"ATTACH {literal(tools.historical)} AS history (READ_ONLY)")
            yield db


def sources(tools, series):
    """Return pinned source metadata, without conflating event and retrieval dates."""
    from procureiq.documents.workbench import dicts

    with connection(tools, remote=False) as db:
        return [row for row in dicts(db, """SELECT dataset,source_id,source_url,retrieval_at,sha256 FROM (
            SELECT 'DS00005' AS dataset,source_id,source_url,retrieval_at,sha256
              FROM bronze.sources WHERE dataset='awards'
            UNION ALL
            SELECT dataset,source_id,source_url,retrieval_at,sha256 FROM history.bronze.sources
            ) ORDER BY dataset""") if row["dataset"] in SERIES[series]]
