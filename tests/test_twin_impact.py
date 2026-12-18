"""Synthetic planning examples, with no asserted historical durations."""
from datetime import date, timedelta

import pytest
from fastapi import HTTPException

from procureiq.api.twin_drafts import Proposal, preview
from procureiq.api.twin_impact import Impact, impact, template, timeline
from procureiq.copilot.schema import Package
from procureiq.intelligence.evaluate import PACKAGE
from procureiq.intelligence.schedule import analyze


def sample(category="Example", **options):
    data = template(category)
    start = date(2027, 1, 1)
    values = dict(plan=data["plan"], activity=next(iter(data["plan"].activities)),
                  start=start, target=start + timedelta(days=data["days"]), delay=14, strategy="accelerate")
    return Impact(**(values | options))


@pytest.mark.parametrize("category", ["Example", "Works", "Goods", "Consulting Services"])
def test_paired_replay(category):
    request = sample(category)
    before = request.model_dump()
    run = impact(request)
    assert before == request.model_dump()
    assert analyze(run["scenario"]) == run["result"]
    original, late, mitigated = run["scenario"].scenarios
    assert original.activities[request.activity].buffer == 0
    assert late.activities[request.activity].buffer == 14
    assert mitigated.activities[request.activity].buffer == 7
    assert run["affected"]
    for stats in run["result"]["results"].values():
        assert stats["dependency_analysis"]["critical_path_at_mode"]
        assert sum(b["count"] for b in stats["completion_distribution"]) == 10000
    if category == "Example":
        assert timeline(original)["total"] == 71
        assert run["slip"] == 14 and run["recovered"] == 7
        assert set(run["affected"]) == {"Tender preparation", "Bid evaluation", "Contract award"}
    else:
        assert len(original.activities) > 4
        assert any(len(item.after) > 1 for item in original.activities.values())


def test_parallel_slack_and_recovery_cap():
    run = impact(sample("Works", activity="Site access and permits", delay=2))
    assert not run["affected"] and run["slip"] == run["recovered"] == 0
    assert run["scenario"].scenarios[2].activities == run["scenario"].scenarios[0].activities
    no_action = impact(sample(strategy="none"))
    assert no_action["recovered"] == 0
    assert no_action["scenario"].scenarios[1].activities == no_action["scenario"].scenarios[2].activities


def test_optional_changes_require_preview_and_modify_the_distributions():
    request = sample(strategy="custom")
    with pytest.raises(HTTPException):
        impact(request)
    plan = request.plan.model_copy(update={"name":"mitigation"})
    for note, recovered in [("Reduce Bid evaluation by 2 days", 2), ("Add Tender preparation buffer by 3 days", -3)]:
        request.confirmed = preview(Proposal(plan=plan, notes=note))["plan"]
        result = impact(request)
        assert result["recovered"] == pytest.approx(recovered)
        assert result["result"]["results"]["Without Mitigation"]["completion_distribution"] != (
            result["result"]["results"]["With Mitigation"]["completion_distribution"])


def test_import_and_cycle():
    data = template(package=Package(**(PACKAGE | {"category": "consultant services"})))
    assert data["category"] == "Consulting Services"
    assert timeline(data["plan"])["total"] == pytest.approx(PACKAGE["planned_duration_days"], abs=.05)
    data["plan"].activities["Terms of reference"].after["Inception report"] = 0
    with pytest.raises(HTTPException):
        timeline(data["plan"])


def test_unmatched_package_uses_its_own_description_instead_of_construction():
    package = Package(**(PACKAGE | {"category": "non-consulting services", "description": "Fleet servicing"}))
    data = template(package=package)
    assert list(data["plan"].activities) == ["Fleet servicing"]
    assert timeline(data["plan"])["total"] == package.planned_duration_days
