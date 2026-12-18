"""Phase 9A local checks. Live model and warehouse runs have separate reports."""
import json
from pathlib import Path

import pytest

from procureiq.api import generation
from procureiq.api.local_model import model_name
from procureiq.copilot.lakehouse import DatabricksAnalytics
from procureiq.integration.parity import run


def test_local_parity_reference_is_not_marked_remote():
    if not Path("reports/phase3-metrics.json").is_file():
        pytest.skip("requires the privately retained frozen releases")
    checks=run(Path.cwd(),False)
    assert checks["local_queries_executed"]==7
    assert checks["remote_queries_executed"]==0
    assert checks["local"]["contracts"]==[[287003]]
    assert checks["local"]["projects"]==[[28270]]
    assert checks["local"]["allocation_totals"]==[["USD",285181,"134303597682.270000"]]


def test_unavailable_warehouse_does_not_claim_readiness(monkeypatch, tmp_path):
    sql = pytest.importorskip("databricks.sql")
    for key,value in {"DATABRICKS_SERVER_HOSTNAME":"unused.example.test",
                      "DATABRICKS_HTTP_PATH":"/sql/1.0/warehouses/synthetic",
                      "PROCUREIQ_DATABRICKS_CATALOG":"workspace"}.items():
        monkeypatch.setenv(key,value)
    manifest = tmp_path / "data/databricks/procureiq_6b/release-manifest.json"
    manifest.parent.mkdir(parents=True)
    manifest.write_text(json.dumps({"release_id":"synthetic","warehouse_release":"synthetic"}))
    parity = tmp_path / "synthetic-parity.json"
    parity.write_text(json.dumps({"release": "synthetic-history"}))
    monkeypatch.setattr("procureiq.copilot.lakehouse.PARITY", parity)
    backend=DatabricksAnalytics(tmp_path)
    assert "unverified" in backend.status
    def reject(**kwargs):
        raise ConnectionError("Synthetic connection failure")
    monkeypatch.setattr(sql,"connect",reject, raising=False)
    with pytest.raises(ConnectionError), backend.connection():
        pass
    assert backend.status.startswith("Databricks SQL failed")


def test_local_model_config_rejects_cloud_names(monkeypatch):
    monkeypatch.setenv("PROCUREIQ_GENERATION","ollama")
    monkeypatch.setenv("PROCUREIQ_OLLAMA_MODEL","qwen-synthetic-cloud")
    assert generation.provider() is None
    monkeypatch.setenv("PROCUREIQ_OLLAMA_MODEL","qwen2.5:0.5b-instruct")
    assert model_name()=="qwen2.5:0.5b-instruct"
    assert generation.provider()=="Ollama"


def test_databricks_snapshot_timestamp_uses_session_utc():
    from datetime import datetime
    from procureiq.copilot.schema import Request
    from procureiq.copilot.tools import ProcurementTools

    class SourceSnapshot:
        def execute(self, query, params):
            return self

        def fetchone(self):
            return (datetime(2026, 11, 26, 12),)

    tools = ProcurementTools.__new__(ProcurementTools)
    before = Request(question="Count contracts", as_of="2026-11-26T11:00:00Z")
    after = Request(question="Count contracts", as_of="2026-11-26T13:00:00Z")
    assert not tools.snapshot_available(SourceSnapshot(), before, "awards")
    assert tools.snapshot_available(SourceSnapshot(), after, "awards")
