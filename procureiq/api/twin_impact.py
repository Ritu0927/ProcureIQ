"""Editable planning assumptions and three-way comparisons for the Digital Twin."""
from datetime import date
from graphlib import CycleError
from typing import Literal

import numpy as np
from fastapi import HTTPException
from pydantic import Field

from procureiq.copilot.schema import Package, Scenario, Simulation, StrictModel, Text
from procureiq.experiments.twin import schedule
from procureiq.intelligence.schedule import analyze

# Illustrative days only. Each tuple lists a name, a mode or range, and required finishes.
TEMPLATES = {
    "Example": [
        ("Design consultancy", (12, 21, 32)),
        ("Tender preparation", 15, "Design consultancy"),
        ("Bid evaluation", 25, "Tender preparation"),
        ("Contract award", 10, "Bid evaluation"),
    ],
    "Works": [
        ("Design consultancy", (12, 21, 32)),
        ("Site access and permits", 30),
        ("Tender preparation", 15, "Design consultancy"),
        ("Bidding period", 28, "Tender preparation"),
        ("Bid evaluation", 14, "Bidding period"),
        ("Contract award", 10, "Bid evaluation"),
        ("Mobilization", 10, "Contract award", "Site access and permits"),
        ("Construction and handover", 90, "Mobilization"),
    ],
    "Goods": [
        ("Technical specifications", 12),
        ("Delivery site preparation", 24),
        ("Request for quotations", 10, "Technical specifications"),
        ("Quotation evaluation", 7, "Request for quotations"),
        ("Purchase order", 5, "Quotation evaluation"),
        ("Equipment delivery", 19, "Purchase order"),
        ("Inspection and acceptance", 5, "Equipment delivery", "Delivery site preparation"),
    ],
    "Consulting Services": [
        ("Terms of reference", 10),
        ("Expressions of interest", 14, "Terms of reference"),
        ("Shortlisting", 8, "Expressions of interest"),
        ("Prepare proposal documents", 10, "Terms of reference"),
        ("Receive proposals", 21, "Shortlisting", "Prepare proposal documents"),
        ("Technical evaluation", 12, "Receive proposals"),
        ("Financial evaluation", 5, "Technical evaluation"),
        ("Negotiation and signature", 7, "Financial evaluation"),
        ("Inception report", 14, "Negotiation and signature"),
    ],
}


def timeline(plan: Scenario):
    """Use the same dependency scheduler at most likely durations for the Gantt preview."""
    activities = plan.model_dump()["activities"]
    for item in activities.values():
        duration = item["duration"]
        if isinstance(duration, dict):
            if not duration["low"] <= duration["mode"] <= duration["high"]:
                raise HTTPException(422, "Keep the expected duration between the minimum and maximum.")
            item["duration"] = duration["mode"]
    try:
        draws = {name: np.array([.5]) for name in activities}
        report, _, end = schedule(activities, draws, 0, plan.schedule_buffer)
    except (CycleError, ValueError) as exc:
        raise HTTPException(422, "Check Starts After for circular or missing activities.") from exc
    return {"total": round(float(end[0]), 3),
            "starts": {key: times["p50"] for key, times in report["activity_start_days"].items()}}


def template(category: Literal["Example", "Works", "Goods", "Consulting Services"] = "Example",
             package: Package | None = None):
    if package:
        category = {"works": "Works", "goods": "Goods", "consultant services": "Consulting Services",
                    "consulting services": "Consulting Services"}.get(package.category.casefold())
        if not category:
            # Avoid assigning a construction lifecycle to unrelated non-consulting services.
            plan = Scenario(name="Original Plan", activities={
                package.description: {"duration": package.planned_duration_days}})
            return {"plan": plan, "category": "Manual", "days": package.planned_duration_days}
    activities = {}
    for name, estimate, *parents in TEMPLATES[category]:
        low, mode, high = estimate if isinstance(estimate, tuple) else (.8 * estimate, estimate, 1.2 * estimate)
        activities[name] = {"duration": {"low": round(low, 2), "mode": mode, "high": round(high, 2)},
                            "after": dict.fromkeys(parents, 0)}
    plan = Scenario(name="Original Plan", activities=activities)
    length = timeline(plan)["total"]
    if package:
        for item in activities.values():
            for key, days in item["duration"].items():
                item["duration"][key] = round(min(10000, days * package.planned_duration_days / length), 2)
        plan = Scenario(name="Original Plan", activities=activities)
    return {"plan": plan, "category": category, "days": package.planned_duration_days if package else length}


class Impact(StrictModel):
    plan: Scenario
    start: date
    target: date
    activity: Text
    delay: float = Field(ge=0, le=10000)
    strategy: Literal["none", "accelerate", "custom"]
    recovery: float = Field(default=7, ge=0, le=10000)
    confirmed: Scenario | None = None


def impact(request: Impact):
    original = request.plan.model_copy(update={"name": "Original Plan"})
    if request.activity not in original.activities or not 0 <= (request.target - request.start).days <= 10000:
        raise HTTPException(422, "Select an activity and a target within 10,000 days of the start.")
    proposed = original
    recovery = 0
    if request.strategy == "custom":
        proposed = request.confirmed
        if not proposed or proposed.activities.keys() != original.activities.keys() or proposed.activities == original.activities:
            raise HTTPException(422, "Preview a change to this schedule before confirming it.")
    elif request.strategy == "accelerate":
        recovery = min(request.delay, request.recovery)
        if not recovery:
            raise HTTPException(422, "Enter a positive delay and recovery, or select no corrective action.")

    def delayed_copy(source, name, delay):
        copy = source.model_copy(deep=True, update={"name": name})
        # A fixed delay shifts every draw equally, preserving the triangular uncertainty.
        activity = copy.activities[request.activity]
        if activity.buffer + delay > 10000:
            raise HTTPException(422, "Delay and activity buffer together cannot exceed 10,000 days.")
        activity.buffer += delay
        return copy

    late = delayed_copy(original, "Without Mitigation", request.delay)
    revised = delayed_copy(proposed, "With Mitigation", request.delay - recovery)
    if recovery:
        revised.mitigation_assumptions = f"Recover {recovery:g} days on {request.activity}"
    simulation = Simulation(start_date=request.start, deadline_days=(request.target - request.start).days,
                            seed=17, trials=10000, scenarios=[original, late, revised])
    try:
        result = analyze(simulation)
    except (ValueError, OverflowError) as exc:
        raise HTTPException(422, "Check the dates, duration ranges and activity links.") from exc
    base, delayed, mitigated = result["results"].values()
    downstream = base["dependency_analysis"]["downstream"][request.activity]
    moved = {key: delayed["paired_comparison_to_first"]["downstream"][key] for key in downstream
             if delayed["paired_comparison_to_first"]["downstream"][key]["probability_finishes_later"] > 0}
    return {"scenario": simulation, "result": result, "affected": moved,
            "slip": round(delayed["completion_days"]["p50"] - base["completion_days"]["p50"], 3),
            "recovered": round(delayed["completion_days"]["p50"] - mitigated["completion_days"]["p50"], 3)}
