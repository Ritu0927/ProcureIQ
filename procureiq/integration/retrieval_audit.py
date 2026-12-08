"""Audit corpus coverage and compare bounded retrieval behavior on fresh diagnostics."""
import json
from pathlib import Path
from time import perf_counter

import duckdb

from procureiq.copilot.evidence import document_finding, scoped_ids
from procureiq.copilot.schema import Request
from procureiq.copilot.tools import ProcurementTools

QUESTIONS=(
 ("works contracts and bid eligibility requirements",None,True),
 ("What procurement management issues were identified in the Montenegro tax administration project?",None,False),
 ("Which contractor selection problems occurred in project P146970?","P146970",False),
 ("Which implementation arrangements are stated for project P163592?","P163592",False),
)


def run(root):
    tools=ProcurementTools.local(root,mode="duckdb")
    with duckdb.connect(str(tools.documents),read_only=True) as db:
        counts=db.execute("""SELECT count(*),count(DISTINCT text),count(DISTINCT version_id),
            min(tokens),median(tokens),max(tokens),count_if(tokens>760) FROM chunks""").fetchone()
        by_kind=db.execute("""SELECT catalog.kind,count(*),count_if(ch.id IN (SELECT unnest(?)))
            FROM chunks ch JOIN catalog USING(version_id) GROUP BY catalog.kind ORDER BY catalog.kind""",[tools.retriever.ids]).fetchall()
        diagnostic=[]
        for question,project,policy in QUESTIONS:
            request=Request(question=question,project_id=project,limit=5,as_of="2026-12-01T00:00:00Z")
            for mode in ("bm25","focused_e5","fusion"):
                start=perf_counter()
                ids=tools.retriever.retrieve(request,policy=policy,configuration=mode)
                scoped=scoped_ids(db,request,ids)
                elapsed=round(perf_counter()-start,4)
                passed=sum(document_finding(scoped.get(uid),None if policy else project) is not None for uid in ids)
                diagnostic.append({"question":question,"mode":mode,"ids":ids,"seconds":elapsed,"valid_citations":passed})
    return {"chunk_statistics":{"rows":counts[0],"distinct_texts":counts[1],"document_versions":counts[2],
        "min_tokens":counts[3],"median_tokens":counts[4],"max_tokens":counts[5],"over_760":counts[6]},
        "by_kind":by_kind,"diagnostic":diagnostic,
        "method":"Fresh unlabeled diagnostics. Citation validity measures provenance, not relevance."}


if __name__=="__main__":
    import sys
    result=run(Path.cwd())
    Path(sys.argv[1]).write_text(json.dumps(result,indent=2)+"\n")
