"""Phase 9B checks for nonlossy quality grouping and graceful local-model failure."""
import json
from pathlib import Path

import duckdb
import pytest

from procureiq.api import generation
from procureiq.copilot.schema import Finding, Passport, Response
from procureiq.intelligence.followups import _RULES, groups, originals, summary


def test_grouping_retains_source_flag_multiplicity():
    root=Path.cwd()
    manifest = root/"reports/phase3-metrics.json"
    if not manifest.is_file():
        pytest.skip("requires the privately retained frozen warehouse")
    release=json.loads(manifest.read_text())["release_id"]
    with duckdb.connect(str(root/"data/warehouse/releases"/release/"procureiq.duckdb"),read_only=True) as db:
        total=summary(db)
        count=db.execute("SELECT count(*) FROM quality.issues").fetchone()[0]
        assert total["source_flags"]==count==1509030
        assert total["grouped_requests"]<count
        assert {r[0] for r in db.execute("SELECT DISTINCT rule_id FROM quality.issues").fetchall()} <= _RULES.keys()
        group=groups(db,rule="unresolved_allocation",limit=1)[0]
        records=originals(db,group["entity_type"],group["entity_key"],group["gap"],rule="unresolved_allocation")
        assert records["items"]
        assert records["next_offset"] is None
        assert len(records["items"])==group["flag_count"]


def test_model_unavailability_preserves_extractive_evidence(monkeypatch):
    from procureiq.api import local_model

    def offline(*args):
        raise ConnectionError("Synthetic model outage")

    monkeypatch.setenv("PROCUREIQ_GENERATION","ollama")
    monkeypatch.setenv("PROCUREIQ_OLLAMA_MODEL","qwen2.5:0.5b-instruct")
    monkeypatch.setattr(local_model,"summarize",offline)
    evidence=Passport(claim_id="fixture",evidence_type="document",
        original_passage="Synthetic source passage about public procurement.",
        record_reference="fixture",attribution_scope="project",verification_status="unreviewed_candidate",
        algorithm_version="test")
    response=Response(question="procurement",intent="knowledge",mode="deterministic_extractive",
        execution_status="answered",executive_summary="Fixture",confidence_limitations=[],human_review_requirements=[],
        tools_called=["knowledge"],provider_status="fixture",validation={},
        supporting_evidence=[Finding(claim_id="fixture",text="Fixture",evidence=evidence)])
    generated=generation.synthesis(response,True)
    assert generated=={"status":"extractive · model unavailable","paragraphs":[]}
    assert response.supporting_evidence[0].evidence.original_passage==evidence.original_passage
