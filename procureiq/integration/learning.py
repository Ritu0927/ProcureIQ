"""Isolated incremental replay on authentic public passages and synthetic feedback."""
import json
from contextlib import closing
from datetime import date
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory

import duckdb

from procureiq.copilot.evidence import document_finding, scoped_ids
from procureiq.copilot.schema import Request
from procureiq.documents.build import create_indexes, graph
from procureiq.documents.embedding import Encoder
from procureiq.documents.ingest import PublicCache, version_id
from procureiq.documents.workbench import dicts
from procureiq.intelligence.registry import Intervention, record, summarize, verify_anchors


def run(root):
    release=json.loads((root/"reports/phase4/phase4-metrics.json").read_text())["release_id"]
    source=root/"data/documents"
    documents=source/"releases"/release/"documents.duckdb"
    project="P146970"
    request=Request(question="Review procurement evidence",project_id=project)
    with duckdb.connect(str(documents),read_only=True) as db, TemporaryDirectory() as workspace:
        temp=Path(workspace)
        catalog=dicts(db,"""SELECT c.* FROM catalog c WHERE list_contains(project_ids,?)
          AND c.kind IN ('PAD','ICRR') AND sha256 IS NOT NULL
          ORDER BY kind,version_id""",[project])
        selected=[next(doc for doc in catalog if doc["kind"]==kind) for kind in ("PAD","ICRR")]
        chunks=[dicts(db,"""SELECT * FROM chunks WHERE version_id=? AND text ILIKE '%procurement%'
                         AND length(text)>=120 ORDER BY length(text),id LIMIT 1""",[doc["version_id"]])[0] for doc in selected]
        # Read the existing cache and preserve its pointers and historical versions.
        cache=PublicCache(source)
        receipts=[cache.get(doc["download_url"],"document")[0] for doc in selected]
        if any(version_id(doc["document_id"],receipt["sha256"])!=doc["version_id"]
               for doc,receipt in zip(selected,receipts)):
            raise RuntimeError("Public cache and frozen catalog disagree")
        encoder=Encoder(root/"data/models/e5")
        rows={"projects":dicts(db,"SELECT * FROM projects WHERE project_id=?",[project]),
              "sections":[],"units":[],"observations":[],"claims":[],"plan_facts":[],"differences":[],"chunks":[]}
        steps=[]
        for name,count in (("initial_public_slice",1),("add_cached_public_document",2),("repeat_same_slice",2)):
            output=temp/"releases"/name
            output.mkdir(parents=True)
            rows.update(catalog=selected[:count],chunks=chunks[:count])
            indexes=create_indexes(rows,output,encoder)
            nodes,edges=graph(rows)
            with closing(sqlite3.connect(output/"keywords.sqlite")) as fts:
                hits=fts.execute("SELECT count(*) FROM chunks WHERE chunks MATCH 'procurement'").fetchone()[0]
            steps.append({"run":name,"document_versions":count,"versions":[d["version_id"] for d in selected[:count]],
                          "fts_hits":hits,"graph_nodes":len(nodes),"graph_edges":len(edges),**indexes})
        hit=dicts(db,"""SELECT unit_id FROM observations WHERE project_id=? AND version_id=?
                      AND page IS NOT NULL ORDER BY id LIMIT 20""",[project,selected[1]["version_id"]])
        units=scoped_ids(db,request,[r["unit_id"] for r in hit])
        finding=next(f for row in units.values() if (f:=document_finding(row,project)))
        trial=Intervention(project_id=project,issue="SYNTHETIC continuous learning test",proposed_action="Check replay history",
             responsible_role="Specialist",reviewer_role="Reviewer",event_date=date(2026,1,1),
             feedback="outcome pending",evidence=[finding.evidence])
        verify_anchors(documents,trial)
        path=temp/"synthetic.sqlite"
        receipt=record(path,trial)
        record(path,trial.model_copy(update={"feedback":"recommendation useful"}),receipt["registry_id"],1)
        feedback=summarize(path)
    return {"steps":steps,"isolated_feedback_fixture":feedback,
            "scope":"Cached public-document addition replay in a temporary release. No live publisher refresh or production index replacement."}


if __name__=="__main__":
    data=run(Path.cwd())
    Path("reports/phase9a/learning-replay.json").write_text(json.dumps(data,indent=2)+"\n")
    print(json.dumps(data,indent=2))
