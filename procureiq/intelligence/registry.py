"""Controlled append-only local intervention events, separate from source evidence."""
import argparse
from contextlib import closing
from datetime import date, datetime, timezone
import json
from pathlib import Path
import sqlite3
from typing import Literal
from uuid import uuid4

from pydantic import Field, model_validator

from procureiq.copilot.evidence import source_url
from procureiq.copilot.schema import Package, Passport, ProjectID, StrictModel, Text


class Intervention(StrictModel):
    project_id: ProjectID
    package_reference: Text | None = None
    subject_reference: Text | None = None
    package_context: Package | None = None
    issue: Text
    proposed_action: Text
    responsible_role: Text | None = None
    reviewer_role: Text | None = None
    review_status: Literal["submitted","specialist reviewed","returned for clarification"] = "submitted"
    event_date: date
    feedback: Literal["recommendation useful","recommendation partially useful","recommendation not applicable","evidence insufficient",
        "evidence incorrect","intervention adopted","intervention declined","outcome pending","outcome observed"]
    action_taken: Text | None = None
    observed_outcome: Text | None = None
    specialist_feedback: Text | None = None
    lesson: Text | None = None
    evidence: list[Passport] = Field(min_length=1,max_length=10)

    @model_validator(mode="after")
    def check_outcome(self):
        if self.feedback in {"intervention adopted","intervention declined","outcome pending","outcome observed"} and not (
            self.responsible_role and self.reviewer_role
        ):
            raise ValueError("Intervention records require responsible and reviewer roles")
        if self.event_date>datetime.now(timezone.utc).date():
            raise ValueError("Intervention events must already have occurred")
        if self.feedback=="outcome observed" and not (self.observed_outcome and self.action_taken):
            raise ValueError("An observed outcome requires a recorded action and a description of the outcome")
        if self.feedback=="intervention adopted" and not self.action_taken:
            raise ValueError("Adoption requires a recorded action")
        if any(e.project_id!=self.project_id or not source_url(e.source_url) for e in self.evidence):
            raise ValueError("Feedback requires public evidence scoped to the same project")
        return self


def verify_anchors(documents, event):
    import duckdb
    from procureiq.copilot.evidence import document_finding, scoped_ids
    from procureiq.copilot.schema import Request

    request=Request(question="Review intervention evidence",project_id=event.project_id)
    with duckdb.connect(str(documents),read_only=True) as db:
        known=scoped_ids(db,request,[item.record_reference for item in event.evidence])
        for item in event.evidence:
            source=document_finding(known.get(item.record_reference),event.project_id)
            if not source or item.evidence_type!="document" or any(
                getattr(item,field)!=getattr(source.evidence,field) for field in
                ("document_id","document_version","page","source_url","original_passage")
            ):
                raise ValueError("The intervention anchor does not match a public document passage")


def record(path, event, registry_id=None, expected_version=0):
    path.parent.mkdir(parents=True,exist_ok=True)
    registry_id=registry_id or uuid4().hex
    with closing(sqlite3.connect(path,isolation_level=None)) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS intervention_events
                    (id TEXT, version INTEGER, project_id TEXT, recorded_at TEXT, event TEXT,
                     PRIMARY KEY(id,version))""")
        db.execute("BEGIN IMMEDIATE")
        try:
            previous=db.execute("""SELECT version,project_id,event FROM intervention_events WHERE id=?
                                 ORDER BY version DESC LIMIT 1""",(registry_id,)).fetchone()
            if expected_version!=(previous[0] if previous else 0):
                raise ValueError("Stale version")
            if previous and (previous[1]!=event.project_id or json.loads(previous[2])["event_date"]>event.event_date.isoformat()):
                raise ValueError("Project scope and disclosed event ordering must be maintained")
            version=expected_version+1
            db.execute("INSERT INTO intervention_events VALUES (?,?,?,?,?)",
                       (registry_id,version,event.project_id,datetime.now(timezone.utc).isoformat(),event.model_dump_json()))
            db.execute("COMMIT")
        except BaseException:
            db.execute("ROLLBACK")
            raise
    return {"registry_id":registry_id,"version":version}


def summarize(path):
    if not path.exists():
        return {"registered_events":0,"latest_feedback":{}}
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)) as db:
        total=db.execute("SELECT count(*) FROM intervention_events").fetchone()[0]
        rows=db.execute("""SELECT json_extract(e.event,'$.feedback'),count(*) FROM intervention_events e
             JOIN (SELECT id,max(version) version FROM intervention_events GROUP BY id) l USING(id,version)
             GROUP BY 1""").fetchall()
    return {"registered_events":total,"latest_feedback":dict(rows),"causal_estimate":None}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database",type=Path)
    parser.add_argument("--event",type=Path)
    parser.add_argument("--id")
    parser.add_argument("--expected-version",type=int,default=0)
    args=parser.parse_args()
    protected=(Path.cwd()/"data/interventions").resolve()
    if args.database.resolve().parent!=protected or args.database.suffix!=".sqlite":
        parser.error("Use a dedicated .sqlite file under data/interventions")
    if args.event:
        root=Path.cwd()
        release=json.loads((root/"reports/phase4/phase4-metrics.json").read_text())["release_id"]
        event=Intervention.model_validate_json(args.event.read_text())
        verify_anchors(root/"data/documents/releases"/release/"documents.duckdb",event)
        result=record(args.database,event,args.id,args.expected_version)
    else:
        result=summarize(args.database)
    print(json.dumps(result,indent=2))
