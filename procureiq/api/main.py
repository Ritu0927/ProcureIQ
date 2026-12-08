"""ProcureIQ local assessment API."""
from contextlib import asynccontextmanager, closing
from datetime import date
import hmac
import json
import logging
import os
import re
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from typing import Annotated, Literal

import duckdb
from fastapi import FastAPI, Header, HTTPException, Query, Request as HTTPRequest
from fastapi.responses import JSONResponse, Response

from procureiq.api import read
from procureiq.api.generation import provider, synthesis
from procureiq.copilot.evidence import document_finding, scoped_ids, source_url
from procureiq.copilot.schema import ProjectID, Request, Simulation, StrictModel, Text
from procureiq.copilot.tools import ProcurementTools
from procureiq.copilot.workflow import compile_workflow
from procureiq.documents.workbench import dicts
from procureiq.intelligence.registry import Intervention, record, summarize, verify_anchors
from procureiq.intelligence.reporting import export
from procureiq.intelligence.schedule import analyze

WORKSPACE=Path(__file__).resolve().parents[2]
DEMO = os.environ.get("PROCUREIQ_DEMO") == "1"
ROOT = WORKSPACE / "data/demo" if DEMO else WORKSPACE
PILOT=ROOT/"reports/phase7"
INTENTS={"investigations":"detective","benchmarks":"benchmark","retrieval":"knowledge","copilot":"auto",
         "prevention":"prevention","attention":"attention","information-requests":"missing","policy":"policy_history",
         "management":"management","twin":"twin"}
LOG=logging.getLogger(__name__)


@asynccontextmanager
async def startup(app):
    app.state.tools=None
    app.state.analytics_status="Local DuckDB"
    try:
        try:
            tools=ProcurementTools.local(ROOT, mode="duckdb" if DEMO else None, demo=DEMO)
        except Exception:
            if os.environ.get("PROCUREIQ_DATA_BACKEND")!="databricks":
                raise
            tools=ProcurementTools.local(ROOT,mode="duckdb")
            app.state.analytics_status="Databricks configuration rejected · local DuckDB active"
        else:
            if tools.analytics_backend:
                app.state.analytics_status="Databricks configured · live connection unverified"
        with duckdb.connect(str(tools.warehouse),read_only=True) as db:
            db.execute("SELECT 1 FROM gold.current_contracts LIMIT 1").fetchone()
        app.state.tools=tools
        app.state.workflow=compile_workflow(tools)
    except Exception:
        LOG.exception("Unable to open ProcureIQ public releases")
    yield


app=FastAPI(title="ProcureIQ",version="0.8.0",lifespan=startup)


@app.exception_handler(duckdb.Error)
def db_error(_, error):
    LOG.error("Procurement data query failed: %s",type(error).__name__)
    return JSONResponse({"detail":"A public data query could not be completed."},status_code=503)


def tools():
    if app.state.tools is None:
        raise HTTPException(503,"Data is unavailable. For the portfolio demo, run python -m demo.build before starting the API.")
    return app.state.tools


@app.get("/api/health")
def health():
    selected=provider()
    remote=app.state.tools.analytics_backend if app.state.tools else None
    return {"status":"ready" if app.state.tools else "unavailable",
            "dataset":"Synthetic demo" if DEMO else "Local snapshot",
            "analytics":remote.status if remote is not None else app.state.analytics_status,
            "generation":f"{selected} configured" if selected else "Extractive mode",
            "registry_writes":bool(os.environ.get("PROCUREIQ_REVIEW_TOKEN"))}


@app.get("/api/transparency")
def transparency():
    if DEMO:
        hybrid = bool(app.state.tools and app.state.tools.retriever.encoder)
        return {"dataset":"Synthetic demo",
                "retrieval":{"recall_at_10":None,"questions":None,"target":None,
                             "labels":"Fictional fixture corpus","architecture":"BM25 + E5 rank fusion" if hybrid else "SQLite FTS5 BM25",
                             "coverage":"Three fictional documents"},
                "databricks":{"artifact":"Disabled in the synthetic demo","matched":None,"failed":None,"quality":None},
                "citations":None,"phase7_tests":None,
                "models":"Forecasting remains proposed. Twin results are conditional simulations.",
                "sources":["Synthetic projects, awards, notices and documents"]}
    phase7=json.loads((PILOT/"evaluation.json").read_text())
    phase5=json.loads((ROOT/"reports/phase5b/final-comparison.json").read_text())
    original=Path(os.environ.get("PROCUREIQ_DATABRICKS_VALIDATION") or str(ROOT/"reports/phase6b/databricks-validation.json"))
    comparison=[r for r in phase5["summary"] if r["method"]=="corrected_rrf"][0]
    checkpoint={"artifact":"Original available locally" if original.is_file() else "Original retained in workspace. Operator summary recorded.",
                "matched":101,"failed":0,"quality":28}
    if original.is_file():
        source=json.loads(original.read_text())
        checkpoint.update({key:source[key] for key in ("matched","failed","release_id","execution_engine")})
    return {"retrieval":{"recall_at_10":comparison["recall@10"],"questions":comparison["n"],"target":0.85,
                        "labels":"Provisional exact anchors","architecture":"BM25 FTS5 + corrected multilingual E5 with rank fusion",
                        "coverage":"20,916 lexical chunks and 881 focused embedding chunks"},
           "citations":phase7["document_citation_checks"],"databricks":checkpoint,
           "models":"Survival analysis, competing risks and calibrated gradient boosting are proposed. Validated outcomes and historical features remain blockers.",
           "phase7_tests":55,"sources":["World Bank projects and operations","IPF contract awards","Public procurement notices",
                                        "World Bank documents and independent evaluation reports"]}


@app.get("/api/portfolio")
def portfolio(filters: Annotated[read.Filters,Query()]):
    result = read.portfolio(tools(),filters)
    if DEMO:
        result["scope"] = "Fictional fixture records. Dashboard totals and results are only for the local demonstration."
    return result


@app.get("/api/search/{kind}")
def search(kind:Literal["projects","contracts","notices"],q:Annotated[str,Query(max_length=200)]="",
           project:ProjectID|None=None,offset:Annotated[int,Query(ge=0,le=100000)]=0,
           limit:Annotated[int,Query(ge=1,le=50)]=20):
    return read.search(tools(),kind,q,project,offset,limit)


@app.get("/api/quality")
def quality(rule:Text|None=None):
    return read.quality(tools(),rule)


@app.get("/api/documents")
def documents(project:ProjectID|None=None,kind:Text|None=None,topic:Text|None=None,
              status:Text|None=None,start:date|None=None,end:date|None=None,
              offset:Annotated[int,Query(ge=0,le=10000)]=0,limit:Annotated[int,Query(ge=1,le=50)]=20):
    with duckdb.connect(str(tools().documents),read_only=True) as db:
        rows=dicts(db,"""SELECT c.version_id,c.document_id,c.title,c.kind,c.publication_date,c.edition,
                   c.download_url,c.parse_status,c.project_ids,c.page_count,
                   count(DISTINCT o.id) AS observations FROM catalog c LEFT JOIN observations o USING(version_id)
                   WHERE (? IS NULL OR list_contains(c.project_ids,?)) AND (? IS NULL OR c.kind=?)
                   AND (? IS NULL OR try_cast(c.publication_date AS DATE)>=?)
                   AND (? IS NULL OR try_cast(c.publication_date AS DATE)<=?)
                   AND (? IS NULL OR o.verification_status=?)
                   AND (? IS NULL OR contains(lower(c.title),lower(?)) OR contains(lower(o.category),lower(?)))
                   GROUP BY ALL ORDER BY c.publication_date DESC NULLS LAST,c.version_id LIMIT ? OFFSET ?""",
                   [project,project,kind,kind,start,start,end,end,status,status,topic,topic,topic,limit+1,offset])
        observations={}
        for row in rows[:limit]:
            row["download_url"]=source_url(row["download_url"])
            candidates=dicts(db,"""SELECT unit_id,project_id,category,verification_status FROM observations
                WHERE version_id=? AND (? IS NULL OR verification_status=?)
                AND (? IS NULL OR project_id=?) ORDER BY id LIMIT 3""",
                [row["version_id"],status,status,project,project])
            context=Request(question="Inspect source",project_id=project)
            units=scoped_ids(db,context,[c["unit_id"] for c in candidates])
            for c in candidates:
                item=document_finding(units.get(c["unit_id"]),c["project_id"],
                        heading=c["category"].replace("_"," ").capitalize(),assertion_status=c["verification_status"])
                if item:
                    observations.setdefault(row["version_id"],[]).append(item)
    return {"items":rows[:limit],"observations":observations,"next_offset":offset+limit if len(rows)>limit else None}


@app.get("/api/comparisons")
def comparisons(project:ProjectID|None=None):
    if DEMO:
        from procureiq.intelligence.evidence import consistency
        context = Request(question="Compare synthetic evidence", project_id=project)
        with closing(duckdb.connect(str(tools().documents), read_only=True)) as db:
            return {"items": consistency(db, context)}
    rows=json.loads((PILOT/"consistency-review.json").read_text())
    return {"items":[r for r in rows if project is None or r["evidence"]["project_id"]==project]}


class Review(StrictModel):
    pair_id: Annotated[str,Query(pattern="^[0-9a-f]{64}$")]
    decision: Literal["needs review","explained by reporting scope","insufficient comparable evidence","documented revision"]
    rationale: Text


def authorize(token):
    configured_token=os.environ.get("PROCUREIQ_REVIEW_TOKEN")
    if not configured_token or not token or not hmac.compare_digest(configured_token.encode(),token.encode()):
        raise HTTPException(403,"A configured local review token is required.")


def storage():
    # The override exists for isolated test and local assessment application storage.
    return Path(os.environ.get("PROCUREIQ_APP_STORAGE",str(ROOT/"data/interventions")))


@app.post("/api/comparisons/review",status_code=201)
def comparison_review(payload:Review,x_review_token:Annotated[str|None,Header()]=None):
    authorize(x_review_token)
    if not any(r["values"]["id"]==payload.pair_id for r in comparisons()["items"]):
        raise HTTPException(404,"Unknown comparison pair")
    directory=storage()
    directory.mkdir(parents=True,exist_ok=True)
    with closing(sqlite3.connect(directory/"comparison-reviews.sqlite")) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS reviews (
                   id INTEGER PRIMARY KEY, pair_id TEXT, decision TEXT,rationale TEXT,recorded_at TEXT DEFAULT CURRENT_TIMESTAMP)""")
        result=db.execute("INSERT INTO reviews(pair_id,decision,rationale) VALUES (?,?,?)",
                          (payload.pair_id,payload.decision,payload.rationale))
    return {"review_id":result.lastrowid,"decision":payload.decision}


def ask(kind,payload):
    tools()
    if kind not in INTENTS:
        raise HTTPException(404,"Unknown procurement workflow")
    intent=INTENTS[kind]
    if kind=="copilot":
        # Preserve explicit inputs and recognize bounded calendar and cohort hints.
        question=payload.question.casefold()
        hints={}
        years=set(re.findall(r"\b20[0-9]{2}\b",question))
        if payload.year is None and len(years)==1:
            hints["year"]=int(next(iter(years)))
        if payload.category is None and re.search(r"\bworks\s+(?:awards?|benchmarks?|contracts?)\b",question):
            hints["category"]="works"
        if payload.metric=="awards" and "notice" in question and "count" in question:
            hints["metric"]="notices"
        if payload.group_by=="total" and re.search(r"\b(?:by year|annual trends?)\b",question):
            hints["group_by"]="year"
        request=payload.model_copy(update=hints)
    else:
        request=payload.model_copy(update={"intent":intent})
    try:
        return app.state.workflow.invoke({"request":request})["result"]
    except (duckdb.Error,HTTPException):
        raise
    except Exception as error:
        LOG.warning("Workflow failed: %s",type(error).__name__)
        raise HTTPException(503,"The workflow or configured analytical backend is unavailable.") from None


@app.post("/api/workflow/{kind}")
def workflow(kind:str,payload:Request,generate:bool=False):
    answer=ask(kind,payload)
    return {"answer":answer,"generation":synthesis(answer,generate and kind=="copilot")}


@app.get("/api/scenarios/demo")
def demo():
    from procureiq.intelligence.evaluate import SCENARIO
    return {"label":"Hypothetical · seeded demonstration","input":SCENARIO}


@app.post("/api/simulation")
def simulation(payload:Simulation):
    try:
        return analyze(payload)
    except ValueError as error:
        raise HTTPException(422,str(error)) from None


@app.get("/api/registry")
def registry():
    return summarize(storage()/"web-interventions.sqlite")


class RegistryWrite(StrictModel):
    event:Intervention
    registry_id:Annotated[str,Query(pattern="^[0-9a-f]{32}$")]|None=None
    expected_version:Annotated[int,Query(ge=0)]=0


@app.post("/api/registry",status_code=201)
def registry_write(payload:RegistryWrite,x_review_token:Annotated[str|None,Header()]=None):
    authorize(x_review_token)
    try:
        verify_anchors(tools().documents,payload.event)
        return record(storage()/"web-interventions.sqlite",payload.event,payload.registry_id,payload.expected_version)
    except ValueError as error:
        raise HTTPException(409 if str(error)=="Stale version" else 422,str(error)) from None


@app.post("/api/export/{kind}/{format}")
def export_report(kind:str,format:Literal["csv","md"],payload:Request):
    answer=ask(kind,payload)
    with TemporaryDirectory() as folder:
        export(answer,Path(folder),"procurement_report")
        content=(Path(folder)/f"procurement_report.{format}").read_bytes()
    mime="text/csv" if format=="csv" else "text/markdown"
    return Response(content,media_type=mime,headers={"Content-Disposition":f'attachment; filename="procurement_report.{format}"'})


@app.get("/api/registry/history")
def registry_history(x_review_token:Annotated[str|None,Header()]=None,
                     offset:Annotated[int,Query(ge=0,le=10000)]=0):
    authorize(x_review_token)
    path=storage()/"web-interventions.sqlite"
    if not path.exists():
        return {"items":[],"next_offset":None}
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)) as db:
        rows=db.execute("""SELECT id,version,recorded_at,event FROM intervention_events
                           ORDER BY recorded_at DESC,id,version DESC LIMIT 21 OFFSET ?""",(offset,)).fetchall()
    return {"items":[{"id":r[0],"version":r[1],"recorded_at":r[2],"event":json.loads(r[3])}
                     for r in rows[:20]],"next_offset":offset+20 if len(rows)>20 else None}


@app.get("/api/portfolio/insights")
def portfolio_insights(region:Text|None=None, project_id:ProjectID|None=None):
    request=Request(question="Prepare a management briefing",region=region,project_id=project_id,limit=3)
    answer=ask("management",request)
    return {"priorities":[f for f in answer.proposed_actions if "review_score" in f.values],
            "concerns":answer.supporting_evidence[:2]}


@app.get("/api/quality/originals")
def quality_originals(entity_type:Text,entity_key:Text,gap:Text,rule:Text|None=None,
                      offset:Annotated[int,Query(ge=0,le=100000)]=0):
    from procureiq.intelligence.followups import originals

    with duckdb.connect(str(tools().warehouse),read_only=True) as db:
        return originals(db,entity_type,entity_key,gap,rule=rule,offset=offset)
