"""Synthetic controls for package checks and quantified schedule assumptions."""
import pytest
from fastapi import HTTPException
from procureiq.api.twin_drafts import Proposal, preview

from procureiq.api import preventive_checks as checks
from procureiq.copilot.schema import Package, Simulation
from procureiq.intelligence.evaluate import PACKAGE, SCENARIO
from procureiq.intelligence.schedule import analyze


def simulate(notes, confirm=True):
    model = Simulation.model_validate(SCENARIO)
    model.scenarios[1].mitigation_assumptions = notes
    if confirm:
        model.scenarios[1] = preview(Proposal(plan=model.scenarios[1], notes=notes))["plan"]
    before = model.model_dump()
    result = analyze(model)
    assert model.model_dump() == before
    return result["results"]


def test_mitigation_affects_only_proposal_and_propagates():
    original = simulate("Additional staff available", False)
    assert simulate("Reduce equipment delivery by 3 days", False) == original
    changed = simulate("Reduce equipment delivery by 3 days; shorten design consultancy by 2 days")
    assert original["baseline"] == changed["baseline"]
    a, b = original["mitigation"], changed["mitigation"]
    for key, value in a["completion_days"].items():
        assert b["completion_days"][key] == pytest.approx(value - 5)
    assert b["activity_finish_days"]["implementation milestone"]["p50"] == pytest.approx(
        a["activity_finish_days"]["implementation milestone"]["p50"] - 5)
    assert simulate("Extend equipment delivery by 15 days")["mitigation"]["probability_exceeding_deadline"] > 0


@pytest.mark.parametrize("note", ["Reduce missing activity by 5 days", "Reduce design consultancy by 13 days",
                                   "Extend equipment delivery by 10%", "Reduce equipment delivery by 2 days; extend equipment delivery by 1 day"])
def test_invalid_changes(note):
    with pytest.raises(HTTPException):
        simulate(note)


def test_reject_unsupported_checks():
    package = Package.model_validate(PACKAGE)
    common = {"permit", "approval"}
    quote = "Slow permit approvals delayed project implementation."
    why = "Permit approvals could delay municipal wastewater works."
    assert checks.supported("Verify the permit approval process.", why, common, package, quote)
    for action in ["Verify insurance before permit approval.", "Review supplier contracts for compliance.",
                   "Guarantee permit approval in 30 days.", "Verify the ARF for permit approvals."]:
        assert not checks.supported(action, why, common, package, quote)


def test_no_model_and_no_evidence_are_distinct(monkeypatch):
    monkeypatch.setattr(checks, "provider", lambda: None)
    assert checks.generate(None, [], None) == []
    assert checks.generate(None, [object()], None) is None


def test_preview_buffer_and_link_changes_are_isolated():
    original = simulate("No changes", False)
    for note, delta in [("Add equipment delivery buffer by 4 days", 4),
                        ("Run equipment delivery in parallel with construction procurement", -19)]:
        result = simulate(note)
        assert result["baseline"] == original["baseline"]
        assert result["mitigation"]["completion_days"]["p50"] == pytest.approx(
            original["mitigation"]["completion_days"]["p50"] + delta)


def test_qualitative_change_uses_model_for_target_only(monkeypatch):
    from procureiq.api import twin_drafts
    monkeypatch.setattr(twin_drafts, "suggest", lambda *_: {"milestone": "equipment delivery", "change": "buffer"})
    result = simulate("Allow extra contingency for shipping")
    assert result["mitigation"]["completion_days"]["p50"] == pytest.approx(85.358)
    monkeypatch.setattr(twin_drafts, "suggest", lambda *_: {"milestone": "equipment delivery", "change": "none"})
    with pytest.raises(HTTPException):
        simulate("Nothing to change")
