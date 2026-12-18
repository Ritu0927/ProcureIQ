"""Geographic presentation and cohort conservation on the frozen public release."""
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
import json

import duckdb
import pytest

from procureiq.api.read import Filters, portfolio
from procureiq.copilot.schema import Request
from procureiq.copilot.tools import ProcurementTools
from procureiq.geography import geography, group_label, predicate, source_keys


def test_reference_and_unknowns():
    congo = geography("wbg-code:CD")
    assert congo.label == "Democratic Republic of the Congo"
    assert congo == geography("wbg-code:ZR") == geography("reported-label:congo, democratic republic of")
    assert geography("wbg-code:CG") != congo
    assert geography("reported-label:somalia, federal republic of") == geography("wbg-code:SO")
    assert geography("wbg-code:3E").label == "Eastern and Southern Africa"
    assert geography("wbg-code:3T").kind == geography("wbg-code:99").kind == "region"
    assert geography("wbg-code:6O").kind == "multi-country"
    assert geography("wbg-code:ZZ").label == "Unmapped source code (ZZ)"
    assert geography("wbg-code:ZZ", "Kenya").kind == "unknown"
    assert source_keys("wbg-code:ZZ") == ("wbg-code:ZZ",)
    assert predicate("country_key", "missing") == ("country_key IS NULL", [])
    assert predicate("country_key", "unrecognized selection") == ("FALSE", [])


@pytest.fixture(scope="module")
def snapshot():
    root = Path.cwd()
    if not (root / "reports/phase3-metrics.json").is_file():
        pytest.skip("Stage the frozen public runtime release")
    warehouse_id = json.loads((root / "reports/phase3-metrics.json").read_text())["release_id"]
    documents_id = json.loads((root / "reports/phase4/phase4-metrics.json").read_text())["release_id"]
    warehouse = root / "data/warehouse/releases" / warehouse_id / "procureiq.duckdb"
    documents = root / "data/documents/releases" / documents_id / "documents.duckdb"
    if not (warehouse.is_file() and documents.is_file()):
        pytest.skip("Stage the frozen public runtime release")
    return SimpleNamespace(warehouse=warehouse, documents=documents)


def test_options_and_filtered_portfolio(snapshot):
    result = portfolio(snapshot, Filters())
    assert result["summary"]["contracts"] == 287003
    assert Decimal(result["summary"]["eligible_usd"]) == Decimal("134303597682.27")
    countries = [item for item in result["geography_options"] if item["kind"] == "country"]
    labels = [item["label"].casefold() for item in countries]
    assert labels == sorted(set(labels))
    assert "world" not in labels
    romania = next(item for item in countries if item["key"] == "country:ROU")
    assert romania["regions"] == ["europe and central asia"]
    scope = {"region": "Europe and Central Asia"}
    assert portfolio(snapshot, Filters(country=romania["key"], **scope))["summary"] == (
        portfolio(snapshot, Filters(country="wbg-code:RO", **scope))["summary"]
    )
    assert portfolio(snapshot, Filters(country=romania["key"], region="South Asia"))["summary"]["contracts"] == 0
    assert portfolio(snapshot, Filters(country="region:eastern and southern africa"))["summary"]["contracts"] == 7971


def test_all_geographies_preserve_amounts_and_copilot(snapshot):
    with duckdb.connect(str(snapshot.warehouse), read_only=True) as db:
        query = f"""SELECT count(*),sum(eligible_reported_amount_usd)
                    FROM gold.current_contracts GROUP BY {group_label("country_key")}"""
        groups = db.execute(query).fetchall()
    assert sum(n for n, _ in groups) == 287003
    assert sum(a for _, a in groups if a is not None) == Decimal("134303597682.27")
    tools = ProcurementTools(snapshot.warehouse, snapshot.documents, None)
    grouped = tools.analytics(Request(question="How many contracts were signed?", country_key="country:SOM", group_by="country"))
    assert grouped[0]["cohort"] == "Somalia"
    assert grouped[0]["signed_contract_count"] == 2815
    grouped = tools.analytics(Request(question="Show notices", metric="notices", country_key="country:TLS", group_by="country"))
    assert grouped[0]["cohort"] == "Timor-Leste"
    assert grouped[0]["notice_count"] > 0


def test_geographic_sql_retains_apostrophes():
    key = "reported-label:cote d'ivoire"
    with duckdb.connect() as db:
        result = db.execute(f"SELECT {group_label('country_key')} FROM (SELECT ? AS country_key)", [key]).fetchone()[0]
    assert result == geography(key).label
    assert "'" in result
