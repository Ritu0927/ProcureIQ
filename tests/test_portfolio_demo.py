"""Checks against new fictional data, independent of the frozen evaluation."""
from contextlib import closing

import duckdb
from fastapi.testclient import TestClient
import pytest

from demo.build import build


@pytest.fixture
def client(tmp_path, monkeypatch):
    from procureiq.api import main

    runtime = tmp_path / "snapshot"
    build(runtime)
    monkeypatch.setenv("PROCUREIQ_DEMO", "1")
    monkeypatch.delenv("PROCUREIQ_GENERATION", raising=False)
    monkeypatch.delenv("PROCUREIQ_REVIEW_TOKEN", raising=False)
    monkeypatch.setattr(main, "DEMO", True)
    monkeypatch.setattr(main, "ROOT", runtime)
    monkeypatch.setattr(main, "PILOT", runtime / "reports/phase7")
    with TestClient(main.app) as api:
        yield api


def test_counts_search_and_provenance(client):
    from procureiq.api import main

    assert client.get("/api/health").json()["dataset"] == "Synthetic demo"
    totals = client.get("/api/portfolio").json()["summary"]
    with closing(duckdb.connect(str(main.app.state.tools.warehouse), read_only=True)) as db:
        count, total = db.execute("SELECT count(*), sum(eligible_reported_amount_usd) FROM silver.contracts").fetchone()
    assert totals["projects"] == 3
    assert totals["contracts"] == count == 9
    assert totals["eligible_usd"] == str(total)
    assert client.get("/api/search/projects?q=Harborview").json()["items"][0]["project_id"] == "P900001"


def test_evidence_retrieval_graph_and_compared_passages(client):
    retrieval = client.post("/api/workflow/retrieval", json={"question": "What delayed utility procurement?"}).json()["answer"]
    excerpts = retrieval["relevant_historical_precedents"]
    assert excerpts and excerpts[0]["evidence"]["source_url"].startswith("/demo/")
    answer = client.post("/api/workflow/investigations", json={"question": "Investigate project P900001"}).json()["answer"]
    assert any(item["evidence"]["evidence_type"] == "graph" for item in answer["supporting_evidence"])
    assert len(client.get("/api/comparisons?project=P900001").json()["items"]) == 2
    pair = client.get("/api/comparisons?project=P900001&include_display=true").json()
    assert len(pair["items"]) == 2 and pair["display"]


def test_review_gate_quality_simulation_and_export(client):
    quality = client.get("/api/quality").json()
    assert quality["totals"]["source_flags"] == 3
    assert client.post("/api/comparisons/review", json={
        "pair_id": "a"*64, "decision":"needs review", "rationale":"Fictional test"}).status_code == 403
    scenario = client.get("/api/scenarios/demo").json()["input"]
    result = client.post("/api/simulation", json=scenario).json()
    assert sum(bucket["count"] for bucket in result["results"]["baseline"]["completion_distribution"]) == scenario["trials"]
    report = client.post("/api/export/management/csv", json={"question": "Management briefing", "project_id": "P900001"})
    assert report.status_code == 200
    assert "eligible_reported_amount_usd" in report.text


def test_prevention_and_unknown_outcomes(client):
    package = {"country":"Fictional coast","sector":"watershed","category":"works","method":"request for bids",
               "estimated_value":10000,"currency":"USD","planned_duration_days":150,
               "description":"Utility locations and works procurement delay","project_characteristics":"Water project",
               "risk_information":"Tender utility clearance"}
    answer = client.post("/api/workflow/prevention", json={"question":"Prepare a preventive checklist","package":package}).json()["answer"]
    assert answer["execution_status"] == "answered" and answer["proposed_actions"]
    unknown = client.post("/api/workflow/copilot", json={"question":"What was the actual spend?"}).json()["answer"]
    assert unknown["execution_status"] == "abstained"
