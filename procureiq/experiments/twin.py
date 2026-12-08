"""Schedule simulation with explicit assumptions, a DAG, and paired comparisons."""
import argparse
from collections import defaultdict
from graphlib import TopologicalSorter
import json
import math
from pathlib import Path

import numpy as np

from procureiq.documents.ingest import write_json


def nonnegative(value):
    if type(value) not in (int,float) or not math.isfinite(value) or value<0:
        raise ValueError("Durations and buffers must be finite nonnegative numbers")
    return float(value)


def duration(definition, draws):
    if isinstance(definition,(int,float)):
        return np.full(len(draws),nonnegative(definition))
    if set(definition)!={"low","mode","high"}:
        raise ValueError("Use a fixed duration or triangular low/mode/high")
    low,mode,high=map(nonnegative,(definition["low"],definition["mode"],definition["high"]))
    if not low<=mode<=high:
        raise ValueError("Triangular duration requires low <= mode <= high")
    if low==high:
        return np.full(len(draws),low)
    fraction=(mode-low)/(high-low)
    return np.where(draws<=fraction,low+np.sqrt(draws*(high-low)*(mode-low)),
                    high-np.sqrt((1-draws)*(high-low)*(high-mode)))


def schedule(activities, random, deadline, project_buffer):
    if not activities:
        raise ValueError("At least one activity is required")
    dependencies={name:item.get("after",{}) for name,item in activities.items()}
    if any(parent not in activities for arcs in dependencies.values() for parent in arcs):
        raise ValueError("Unknown predecessor")
    order=list(TopologicalSorter(dependencies).static_order())
    samples=len(next(iter(random.values())))
    starts,ends,durations={}, {}, {}
    for name in order:
        starts[name]=np.zeros(samples)
        for parent, lag in dependencies[name].items():
            starts[name]=np.maximum(starts[name],ends[parent]+nonnegative(lag))
        item=activities[name]
        durations[name]=duration(item["duration"],random[name])+nonnegative(item.get("buffer",0))
        ends[name]=starts[name]+durations[name]
    completion=np.maximum.reduce(list(ends.values()))+nonnegative(project_buffer)
    links={}
    on_path=defaultdict(lambda:np.zeros(samples,dtype=bool))
    terminal=completion-project_buffer
    for name in reversed(order):
        # A zero-lag tie can produce more than one critical path in one trial.
        active=on_path[name] | np.isclose(ends[name],terminal,rtol=0,atol=1e-9)
        on_path[name]=active
        for parent,lag in dependencies[name].items():
            binds=active & np.isclose(ends[parent]+lag,starts[name],rtol=0,atol=1e-9)
            on_path[parent]|=binds
            links[f"{parent} -> {name}"]=round(float(np.mean(binds)),4)

    def quantiles(data):
        return {f"p{p}":round(float(np.percentile(data,p)),3) for p in (50,80,90)}

    sensitivity={}
    for name,values in durations.items():
        sensitivity[name]=round(float(np.corrcoef(values,completion)[0,1]),4) if np.std(values)>1e-12 and np.std(completion)>1e-12 else None
    probability=float(np.mean(completion>deadline))
    frequencies, boundaries=np.histogram(completion,bins=12)
    report={"completion_distribution":[{"start":round(float(a),3),"end":round(float(b),3),"count":int(n)}
                for a,b,n in zip(boundaries[:-1],boundaries[1:],frequencies)],
            "activity_start_days":{name:quantiles(starts[name]) for name in order},
            "completion_days":quantiles(completion),"probability_exceeding_deadline":round(probability,6),
            "monte_carlo_standard_error":round(math.sqrt(probability*(1-probability)/samples),6),
            "activity_criticality":{name:round(float(np.mean(on_path[name])),4) for name in order},
            "critical_dependencies":dict(sorted(links.items(),key=lambda row:(-row[1],row[0]))),
            "duration_completion_pearson":sensitivity,
            "activity_finish_days":{name:quantiles(ends[name]) for name in order}}
    return report,ends,completion


def simulate(config):
    count=config["trials"]
    if type(count) is not int or not 1<=count<=100000:
        raise ValueError("Use 1–100000 trials")
    deadline=nonnegative(config["deadline_days"])
    scenarios=config["scenarios"]
    if not scenarios or len({row["name"] for row in scenarios})!=len(scenarios):
        raise ValueError("Scenarios must have distinct names")
    names=sorted(set().union(*(s["activities"] for s in scenarios)))
    rng=np.random.default_rng(config["seed"])
    random={name:rng.random(count) for name in names}
    results={}
    base_ends=None
    base_finish=None
    for s in scenarios:
        report,ends,finish=schedule(s["activities"],random,deadline,nonnegative(s.get("schedule_buffer",0)))
        if base_ends is None:
            base_ends=ends
            base_finish=finish
        else:
            shared=sorted(set(base_ends)&set(ends))
            report["paired_comparison_to_first"]={
                "median_completion_delta_days":round(float(np.median(finish-base_finish)),3),
                "downstream":{name:{"median_finish_delta_days":round(float(np.median(ends[name]-base_ends[name])),3),
                    "probability_finishes_later":round(float(np.mean(ends[name]>base_ends[name])),4)} for name in shared}}
        results[s["name"]]=report
    return {"evidence_type":"user assumptions and conditional simulation","historical_evidence_used":[],
            "deadline_days":deadline,"trials":count,"seed":config["seed"],"input":config,"results":results}


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("input",type=Path)
    cli.add_argument("output",type=Path)
    a=cli.parse_args()
    write_json(a.output,simulate(json.loads(a.input.read_text())))
