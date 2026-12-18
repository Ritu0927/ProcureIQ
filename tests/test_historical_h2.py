"""Public release regression tests for the isolated historical warehouse."""
import json
import os
from decimal import Decimal
from pathlib import Path

import duckdb
import pytest

from procureiq.historical.build import digest
from procureiq.sectors import predicate


@pytest.fixture(scope="module")
def warehouse():
    configured = os.getenv("PROCUREIQ_H2_TEST_RELEASE")
    if not configured:
        pytest.skip("Set PROCUREIQ_H2_TEST_RELEASE to the staged H2 release directory")
    release = Path(configured)
    with duckdb.connect(str(release / "historical.duckdb"), read_only=True) as db:
        yield release, db


def test_landing_manifest_and_bronze_schema(warehouse):
    release, db = warehouse
    landing = release / "upload"
    manifest = json.loads((landing / "h2-manifest.json").read_text())
    source = next(item for item in manifest["files"] if item["table"] == "bronze.awards")
    assert source["columns"] == manifest["source"]["headers"] + [
        "source_row", "source_id", "bronze_ingestion_run_id", "schema_version"]
    assert digest(landing / source["path"]) == source["sha256"]
    assert db.execute("""SELECT min(source_row), max(source_row), count(DISTINCT source_row)
                         FROM bronze.awards""").fetchone() == (2, 63918, 63917)


def test_historical_review_and_identity_grains(warehouse):
    _, db = warehouse
    assert db.execute("""SELECT review_type, count(*) FROM silver.historical_award_context
                         GROUP BY review_type ORDER BY review_type""").fetchall() == [
        ("Post", 53224), ("Prior", 7533), ("Unknown", 3160)]
    assert db.execute("""SELECT count(*) FROM silver.historical_allocations
                         WHERE NOT starts_with(contract_id, 'DS04691:')
                            OR NOT starts_with(supplier_id, 'DS04691:')""").fetchone() == (0,)
    assert db.execute("""SELECT count(*) FROM silver.step_supplier_id_review
                         WHERE NOT shared_normalized_name AND NOT shared_source_country_key""").fetchone()[0] <= 7


def test_filtered_sector_preserves_award_grain(warehouse):
    _, db = warehouse
    condition, params = predicate(db, "c.project_id", "EX")
    filtered = db.execute(
        "SELECT count(*), sum(eligible_reported_amount_usd) FROM gold.combined_step_awards c WHERE " + condition,
        params).fetchone()
    expected = db.execute("""SELECT count(*), sum(eligible_reported_amount_usd)
        FROM gold.combined_step_awards WHERE project_id IN (
            SELECT DISTINCT s.project_id FROM silver.project_sectors s
            JOIN silver.project_sector_reference m
              ON s.major_sector_raw IS NOT DISTINCT FROM m.major_sector_raw
             AND s.sector_raw IS NOT DISTINCT FROM m.sector_raw
            WHERE m.harmonized_parent = 'EX')""").fetchone()
    assert filtered == expected
    assert 0 < filtered[0] < 348335


def test_unified_search_has_no_cross_cohort_financial_total(warehouse):
    _, db = warehouse
    assert db.execute("""SELECT award_series, record_grain, count(*) FROM gold.contract_search
                         GROUP BY ALL ORDER BY award_series""").fetchall() == [
        ("DS00005", "signed_contract", 287003), ("DS01004", "legacy_source_row", 146802),
        ("DS04691", "signed_contract", 61332)]
    assert not any("amount" in col[0] for col in db.execute("DESCRIBE gold.contract_search").fetchall())
    assert db.execute("SELECT sum(eligible_reported_amount_usd) FROM gold.combined_step_awards").fetchone() == (
        Decimal("175570446902.28"),)
