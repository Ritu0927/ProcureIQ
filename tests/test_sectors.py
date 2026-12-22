"""Official taxonomy matches and idempotent filtering at contract grain."""
import json
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import duckdb
import pytest

from procureiq.api.read import Filters, portfolio
from procureiq.copilot.schema import Request
from procureiq.copilot.tools import ProcurementTools
from procureiq.sectors import classify, original_keys, predicate


def test_official_taxonomy_and_remap():
    assert classify("FY17 - Education", "FY17 - Secondary Education")["subsector"] == "ES"
    assert classify("Education", "Vocational training")["subsector"] == "EW"
    assert classify("Financial Sector", "Housing finance")["status"] == "Ambiguous official remap"
    assert classify("Financial Sector", "Housing finance")["reference_codes"] == ["FA", "FL"]
    assert classify("Digital Development", "Cybersecurity")["status"] == "FY25 family, subsector crosswalk unavailable"
    assert classify("Education", "(Historic)Other education")["status"] == "Historical source"
    assert classify("Education", "Adult, Basic and Continuing Education")["subsector"] == "EL"


def test_multiple_sector_rows_do_not_duplicate_contracts():
    with duckdb.connect() as db:
        db.execute("CREATE SCHEMA silver")
        db.execute("""CREATE TABLE silver.project_sectors AS SELECT * FROM (VALUES
          ('P1','FY17 - Education','FY17 - Secondary Education'),
          ('P1','Education','Secondary Education'), ('P1','Education','Primary Education'),
          ('P2','Education','Primary Education')) t(project_id,major_sector_raw,sector_raw)""")
        query = "SELECT count(*),sum(usd) FROM (VALUES ('P1',10),('P1',5),('P2',1)) c(project_id,usd) WHERE "
        parent,args = predicate(db,"c.project_id","EX")
        child,child_args = predicate(db,"c.project_id","EX","ES")
        original,old_args = predicate(db,"c.project_id",*original_keys("FY17 - Education","FY17 - Secondary Education"))
        assert db.execute(query+parent,args).fetchone() == (3,16)
        assert db.execute(query+child,child_args).fetchone() == (2,15)
        assert db.execute(query+original,old_args).fetchone() == (2,15)
        assert predicate(db,"c.project_id","EX","AH") == ("FALSE", [])


def test_public_dashboard_and_copilot_match():
    warehouse_report = Path("reports/phase3-metrics.json")
    document_report = Path("reports/phase4/phase4-metrics.json")
    if warehouse_report.is_file() and document_report.is_file():
        base = json.loads(warehouse_report.read_text())["release_id"]
        release = json.loads(document_report.read_text())["release_id"]
        paths = SimpleNamespace(
            warehouse=Path("data/warehouse/releases") / base / "procureiq.duckdb",
            documents=Path("data/documents/releases") / release / "documents.duckdb",
        )
    else:
        warehouses = list(Path("data/warehouse/releases").glob("47ff*/procureiq.duckdb"))
        documents = list(Path("data/documents/releases").glob("418b*/documents.duckdb"))
        if not warehouses or not documents:
            pytest.skip("Stage the audited runtime release")
        paths = SimpleNamespace(warehouse=warehouses[0], documents=documents[0])
    unfiltered = portfolio(paths,Filters())["summary"]
    assert unfiltered["contracts"] == 287003
    assert Decimal(unfiltered["eligible_usd"]) == Decimal("134303597682.27")
    dashboard = portfolio(paths,Filters(sector="EX",subsector="ES"))["summary"]
    with duckdb.connect(str(paths.warehouse),read_only=True) as db:
        expected = db.execute("""SELECT count(*),sum(c.eligible_reported_amount_usd)
            FROM gold.current_contracts c
            WHERE c.project_id IN (SELECT DISTINCT s.project_id FROM silver.project_sectors s
              WHERE (s.major_sector_raw,s.sector_raw) IN (
                ('FY17 - Education','FY17 - Secondary Education'),
                ('Education','Secondary Education')))""").fetchone()
    assert (dashboard["contracts"],Decimal(dashboard["eligible_usd"])) == expected
    service = ProcurementTools(paths.warehouse,paths.documents,None)
    request = Request(question="Show signed contract counts",sector="EX",subsector="ES")
    result = service.analytics(request)[0]
    assert (result["signed_contract_count"], result["eligible_reported_amount_usd"]) == expected


def test_unverified_lookalike_classifications_remain_distinct():
    historical = classify("Transportation", "(Historic)Other transportation")
    unmapped = classify("Transportation", "Roads and highways")
    verified = classify("FY17 - Transportation", "FY17 - Other Transportation")
    assert len({historical["sector"], unmapped["sector"], verified["sector"]}) == 3
    assert historical["subsector"] != verified["subsector"]
    assert classify("Transportation", "Other Transportation")["subsector"] == verified["subsector"]
    with duckdb.connect() as db:
        db.execute("CREATE SCHEMA silver")
        db.execute("""CREATE TABLE silver.project_sectors AS SELECT * FROM (VALUES
            ('P1','FY17 - Transportation','FY17 - Other Transportation'),
            ('P1','Transportation','Other Transportation'),
            ('P2','Transportation','(Historic)Other transportation'),
            ('P3','Transportation','Roads and highways')) s(project_id,major_sector_raw,sector_raw)""")
        for sector, subsector, count in [
            ("TX", "TZ", 1), (historical["sector"], historical["subsector"], 1),
            (unmapped["sector"], None, 1), ("reported:transportation", None, 2),
        ]:
            condition, bindings = predicate(db, "p.project_id", sector, subsector)
            assert db.execute("SELECT count(*) FROM (VALUES ('P1'),('P2'),('P3')) p(project_id) WHERE "+condition,
                              bindings).fetchone() == (count,)


def test_parent_only_crosswalk_never_assigns_a_subsector():
    assignment = classify("Financial Sector", "Housing finance")
    assert assignment["harmonized_parent"] == "FX"
    assert assignment["sector"].startswith("source:ambiguous:")
    native = classify("Digital Development", "Digital Economy - Digital Industry")
    assert (native["native_major_code"], native["native_subsector_code"]) == ("DDX", "DDE")
    assert native["harmonized_parent"] is None
    assert classify("Transportation", "(Historic)Urban transport")["harmonized_parent"] is None
    assert classify("Water, Sanitation and Waste Management", "Flood protection")["harmonized_parent"] is None
    with duckdb.connect() as db:
        db.execute("CREATE SCHEMA silver")
        db.execute("""CREATE TABLE silver.project_sectors AS SELECT * FROM (VALUES
            ('P1','Financial Sector','Housing finance'),
            ('P1','FY17 - Financial Sector','FY17 - Banking Institutions'),
            ('P2','Financial Sector','Housing finance')) s(project_id,major_sector_raw,sector_raw)""")
        for sector, subsector, expected in [
            ("FX",None,2),("FX","FA",1),(assignment["sector"],assignment["subsector"],2),
        ]:
            condition, params = predicate(db,"p.project_id",sector,subsector)
            result = db.execute("SELECT count(*) FROM (VALUES ('P1'),('P2')) p(project_id) WHERE "+condition,params)
            assert result.fetchone() == (expected,)
