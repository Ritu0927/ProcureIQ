"""Procurement scenario analysis using NetworkX and the existing paired Monte Carlo twin."""
from datetime import timedelta

import networkx as nx
import numpy as np

from procureiq.experiments.twin import schedule, simulate


def analyze(simulation):
    config = simulation.model_dump(exclude={"start_date","shock_activity","shock_days"})
    summaries = {}
    for case in config["scenarios"]:
        activities = case["activities"]
        graph = nx.DiGraph()
        graph.add_nodes_from(activities)
        for name, activity in activities.items():
            for predecessor, lag in activity["after"].items():
                if predecessor not in activities:
                    raise ValueError("Unknown predecessor")
                graph.add_edge(predecessor,name,lag=lag)
        if not nx.is_directed_acyclic_graph(graph):
            raise ValueError("Dependency cycle")
        # Split nodes to express activity durations as edge weights for NetworkX.
        weighted = nx.DiGraph()
        modes = {}
        for name, activity in activities.items():
            value=activity["duration"]
            modes[name]=(value if isinstance(value,(float,int)) else value["mode"])+activity["buffer"]
            weighted.add_edge((name,"start"),(name,"finish"),weight=modes[name])
        for a,b,data in graph.edges(data=True):
            weighted.add_edge((a,"finish"),(b,"start"),weight=data["lag"])
        details = {
            "dependency_origin":"user-supplied hypothetical",
            "critical_path_at_mode":[name for name,part in nx.dag_longest_path(weighted) if part=="finish"],
            "dependencies":[{"from":a,"to":b,"lag_days":d["lag"]} for a,b,d in graph.edges(data=True)],
            "upstream":{n:sorted(nx.ancestors(graph,n)) for n in graph},
            "downstream":{n:sorted(nx.descendants(graph,n)) for n in graph},
        }
        shock = simulation.shock_activity
        if shock:
            if shock not in graph:
                raise ValueError("Shock activity must be present in each scenario")
            mode = {name:{"duration":modes[name],"after":item["after"]} for name,item in activities.items()}
            draws = {name:np.array([0.5]) for name in mode}
            _,before,baseline = schedule(mode,draws,config["deadline_days"],case["schedule_buffer"])
            mode[shock]["duration"]+=simulation.shock_days
            _,after,changed = schedule(mode,draws,config["deadline_days"],case["schedule_buffer"])
            details["shock"]={"activity":shock,"added_days":simulation.shock_days,
                "completion_delta_days":float(changed[0]-baseline[0]),
                "downstream_finish_delta_days":{n:float(after[n][0]-before[n][0])
                                                  for n in sorted(nx.descendants(graph,shock))}}
        summaries[case["name"]]=details
    result=simulate(config)
    for name,details in summaries.items():
        scenario=result["results"][name]
        scenario["dependency_analysis"]=details
        if simulation.start_date:
            scenario["completion_dates"]={key:(simulation.start_date+timedelta(days=int(np.ceil(days)))).isoformat()
                                          for key,days in scenario["completion_days"].items()}
    result["schedule_start_assumption"]=str(simulation.start_date) if simulation.start_date else None
    return result
