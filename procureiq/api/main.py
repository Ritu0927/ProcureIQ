"""ProcureIQ local assessment API."""
import csv
from io import StringIO
from contextlib import asynccontextmanager, closing
from datetime import date
from ipaddress import ip_address
import hmac
import json
import logging
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from typing import Annotated, Literal

import duckdb
from fastapi import FastAPI, Header, HTTPException, Query, Request as HTTPRequest
from fastapi.responses import JSONResponse, Response
from pydantic import Field

from procureiq.api import management_review, project_findings, quality_review, read, twin_drafts, twin_impact
from procureiq.award_scope import AwardSeries
from procureiq.api.generation import provider, synthesis
from procureiq.copilot.evidence import document_finding, scoped_ids, source_url
from procureiq.copilot.schema import ProjectID, Request, Response as CopilotResponse, Simulation, StrictModel, Text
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
        raise HTTPException(503,"Public data releases are unavailable. Check the backend data directory.")
    return app.state.tools


@app.get("/api/health")
def health(request:HTTPRequest):
    selected=provider()
    remote=app.state.tools.analytics_backend if app.state.tools else None
    return {"dataset":"Synthetic demo" if DEMO else "Local snapshot", "status":"ready" if app.state.tools else "unavailable",
            "analytics":remote.status if remote is not None else app.state.analytics_status,
            "generation":f"{selected} configured" if selected else "Extractive mode",
            "registry_writes":bool(os.environ.get("PROCUREIQ_REVIEW_TOKEN") or local_review(request)),
            "local_review":local_review(request)}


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
    service = tools()
    try:
        result = read.portfolio(service, filters)
        if DEMO:
            result["synthetic"] = True
            for option in result["geography_options"]:
                option["label"] = option["key"].replace("-", " ").capitalize()
            result["scope"] = "Fictional projects, awards and documents."
        return result
    except Exception:
        if service.analytics_backend is None:
            raise
        LOG.warning("Databricks portfolio query failed")
        raise HTTPException(503, "The configured Databricks portfolio is unavailable.") from None


@app.get("/api/sectors")
def sectors():
    return read.sectors(tools())


@app.get("/api/geography")
def geography(award_series:AwardSeries="all_step"):
    return read.geography_catalog(tools(),award_series)


@app.get("/api/search/{kind}")
def search(kind:Literal["projects","contracts","notices"],q:Annotated[str,Query(max_length=200)]="",
           project:ProjectID|None=None,offset:Annotated[int,Query(ge=0,le=100000)]=0,
           limit:Annotated[int,Query(ge=1,le=50)]=20):
    return read.search(tools(),kind,q,project,offset,limit)


@app.get("/api/projects/{project}/record-counts")
def project_record_counts(project:ProjectID):
    return read.project_record_counts(tools(),project)


@app.get("/api/projects/{project}/findings")
def documented_findings(project:ProjectID):
    if provider() != "Ollama":
        return []
    answer = ask("retrieval", Request(project_id=project, question=project_findings.QUESTION, limit=10))
    return project_findings.generate(project, answer.relevant_historical_precedents)


@app.get("/api/quality")
def quality(rule:Text|None=None, offset:Annotated[int,Query(ge=0)]=0):
    return read.quality(tools(),rule,offset)


@app.get("/api/quality/review")
def actionable_quality(filters: Annotated[quality_review.ReviewFilters, Query()]):
    return quality_review.review(tools(),filters)


@app.get("/api/documents/feedback-context")
def feedback_context(project:ProjectID, version:Text):
    with duckdb.connect(str(tools().documents),read_only=True) as db:
        row=db.execute("""SELECT p.project_name,c.kind FROM catalog c
                          LEFT JOIN projects p ON p.project_id=?
                          WHERE c.version_id=? AND list_contains(c.project_ids,?) LIMIT 1""",
                       [project,version,project]).fetchone()
    if row is None:
        raise HTTPException(404,"Document details are unavailable.")
    return {"project_name":row[0],"kind":row[1]}


@app.get("/api/documents")
def documents(project:ProjectID|None=None,kind:Text|None=None,topic:Text|None=None,
              status:Text|None=None,start:date|None=None,end:date|None=None,
              offset:Annotated[int,Query(ge=0,le=10000)]=0,limit:Annotated[int,Query(ge=1,le=50)]=20):
    if start and end and start > end:
        raise HTTPException(422, "Published from must be on or before Published to.")
    # Count document versions across the complete result set, before pagination.
    # Scope observation matches to the selected project for multi-project documents.
    source = """FROM catalog c LEFT JOIN observations o
                    ON c.version_id=o.version_id AND (? IS NULL OR o.project_id=?)
                WHERE c.version_id IS NOT NULL AND (? IS NULL OR list_contains(c.project_ids,?)) AND (? IS NULL OR c.kind=?)
                AND (? IS NULL OR try_cast(c.publication_date AS DATE)>=?)
                AND (? IS NULL OR try_cast(c.publication_date AS DATE)<=?)
                AND (? IS NULL OR o.verification_status=?)
                AND (? IS NULL OR contains(lower(c.title),lower(?))
                     OR contains(replace(lower(o.category),'_',' '),?))"""
    params = [project,project,project,project,kind,kind,start,start,end,end,status,status,
              topic,topic,topic.lower().replace("_"," ") if topic else None]
    with duckdb.connect(str(tools().documents),read_only=True) as db:
        total=db.execute("SELECT count(DISTINCT c.version_id) "+source,params).fetchone()[0]
        has_project_documents=True
        if project and not total:
            has_project_documents=db.execute(
                "SELECT EXISTS (SELECT 1 FROM catalog WHERE version_id IS NOT NULL AND list_contains(project_ids,?))",[project],
            ).fetchone()[0]
        rows=dicts(db,"""SELECT c.version_id,c.document_id,c.title,c.kind,c.publication_date,c.edition,
                   c.download_url,c.parse_status,c.project_ids,c.page_count,count(DISTINCT o.id) AS observations """
                   +source+" GROUP BY ALL ORDER BY c.publication_date DESC NULLS LAST,c.version_id LIMIT ? OFFSET ?",
                   [*params,limit,offset])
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
    project_url=None
    if project and not has_project_documents:
        with duckdb.connect(str(tools().warehouse),read_only=True) as db:
            known_project=db.execute("SELECT 1 FROM silver.projects WHERE project_id=? LIMIT 1",[project]).fetchone()
        if known_project:
            project_url=f"https://projects.worldbank.org/en/projects-operations/project-detail/{project}"
    return {"items":rows,"observations":observations,"total":total,
            "project_has_archived_documents":has_project_documents if project else None,
            "project_url":project_url,"next_offset":offset+limit if offset+limit<total else None}


@app.get("/api/comparisons")
def comparisons(project:ProjectID|None=None,include_display:bool=False):
    if DEMO:
        from procureiq.intelligence.evidence import consistency
        context = Request(question="Compare synthetic evidence", project_id=project)
        with closing(duckdb.connect(str(tools().documents), read_only=True)) as db:
            items = [item.model_dump(mode="json") for item in consistency(db, context)]
    else:
        items = read.comparison_items(project)
    response={"items":items}
    if include_display:
        response["display"]=read.comparison_display(tools(),items)
    return response


class Review(StrictModel):
    pair_id: Annotated[str,Query(pattern="^[0-9a-f]{64}$")]
    decision: Literal["needs review","explained by reporting scope","insufficient comparable evidence","documented revision"]
    rationale: Text


def loopback(address):
    try:
        return ip_address(address).is_loopback
    except ValueError:
        return False


def local_review(request):
    """Opt-in demo access for same-origin browsers on a loopback-only deployment."""
    if not (request and os.environ.get("PROCUREIQ_LOCAL_REVIEW")=="1" and os.environ.get("PROCUREIQ_APP_STORAGE")):
        return False
    if not request.client or not loopback(request.client.host) or not loopback(request.scope.get("server", ("",))[0]):
        return False
    trusted_hosts={"127.0.0.1:3000","localhost:3000"}
    headers=request.headers
    host=headers.get("x-forwarded-host",headers.get("host"))
    if host not in trusted_hosts or headers.get("host") not in trusted_hosts|{"127.0.0.1:8000"}:
        return False
    if "forwarded" in headers or any(not loopback(item.strip()) for item in headers.get("x-forwarded-for","127.0.0.1").split(",")):
        return False
    return headers.get("sec-fetch-site")=="same-origin" and (
        request.method=="GET" or headers.get("origin")==f"http://{host}"
    )


def authorize(token, request=None):
    configured_token=os.environ.get("PROCUREIQ_REVIEW_TOKEN")
    if configured_token and token and hmac.compare_digest(configured_token.encode(),token.encode()):
        return
    if not token and local_review(request):
        return
    raise HTTPException(403,"A configured local review token is required.")


def storage():
    # The override exists for isolated test and local assessment application storage.
    return Path(os.environ.get("PROCUREIQ_APP_STORAGE",str(ROOT/"data/interventions")))


def comparison_anchors(items, pair_id):
    sides = {row["values"]["side"]: row for row in items if row["values"]["id"] == pair_id}
    if set(sides) != {"left", "right"}:
        return None
    left, right = sides["left"], sides["right"]
    return {"project_id": left["evidence"]["project_id"], "metric": left["values"]["metric"],
            "sources": [left["evidence"], right["evidence"]]}


@app.post("/api/comparisons/review",status_code=201)
def comparison_review(payload:Review,request:HTTPRequest,x_review_token:Annotated[str|None,Header()]=None):
    authorize(x_review_token,request)
    anchors = comparison_anchors(comparisons()["items"], payload.pair_id)
    if anchors is None:
        raise HTTPException(404,"Unknown comparison pair")
    directory=storage()
    directory.mkdir(parents=True,exist_ok=True)
    with closing(sqlite3.connect(directory/"comparison-reviews.sqlite")) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS reviews (
                   id INTEGER PRIMARY KEY, pair_id TEXT, decision TEXT, rationale TEXT,
                   recorded_at TEXT DEFAULT CURRENT_TIMESTAMP, anchors TEXT)""")
        if "anchors" not in {column[1] for column in db.execute("PRAGMA table_info(reviews)")}:
            db.execute("ALTER TABLE reviews ADD COLUMN anchors TEXT")
        result=db.execute("INSERT INTO reviews(pair_id,decision,rationale,anchors) VALUES (?,?,?,?)",
                          (payload.pair_id,payload.decision,payload.rationale,json.dumps(anchors)))
    return {"review_id":result.lastrowid,"decision":payload.decision}


@app.get("/api/comparisons/reviews")
def comparison_review_history(
    x_review_token:Annotated[str|None,Header()]=None,
    pair_id:Annotated[str|None,Query(pattern="^[0-9a-f]{64}$")]=None,
    offset:Annotated[int,Query(ge=0,le=10000)]=0,
    request:HTTPRequest=None,
):
    authorize(x_review_token,request)
    path=storage()/"comparison-reviews.sqlite"
    if not path.exists():
        return {"items":[],"next_offset":None}
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)) as db:
        db.row_factory=sqlite3.Row
        columns={column[1] for column in db.execute("PRAGMA table_info(reviews)")}
        if not columns:
            return {"items":[],"next_offset":None}
        stored_anchors="anchors" if "anchors" in columns else "NULL AS anchors"
        scope="WHERE pair_id=?" if pair_id else ""
        params=(pair_id,offset) if pair_id else (offset,)
        rows=db.execute(
            f"SELECT id,pair_id,decision,rationale,recorded_at,{stored_anchors} "
            f"FROM reviews {scope} ORDER BY id DESC LIMIT 21 OFFSET ?",params,
        ).fetchall()
    items=[]
    legacy=None
    for row in rows[:20]:
        item=dict(row)
        if item["anchors"]:
            item["anchors"]=json.loads(item["anchors"])
        else:
            if legacy is None:
                legacy=comparisons()["items"]
            item["anchors"]=comparison_anchors(legacy,item["pair_id"])
        items.append(item)
    projects=sorted({item["anchors"]["project_id"] for item in items if item["anchors"]})
    service=app.state.tools
    if projects and service:
        try:
            with duckdb.connect(str(service.documents),read_only=True) as db:
                names=dict(db.execute("SELECT project_id,project_name FROM projects WHERE project_id IN (SELECT unnest(?))",
                                      [projects]).fetchall())
        except duckdb.Error:
            LOG.warning("Comparison review project names are unavailable")
            names={}
        for item in items:
            if item["anchors"]:
                item["project_name"]=names.get(item["anchors"]["project_id"])
    return {"items":items,"next_offset":offset+20 if len(rows)>20 else None}


def ask(kind,payload):
    tools()
    if kind not in INTENTS:
        raise HTTPException(404,"Unknown procurement workflow")
    intent=INTENTS[kind]
    request=payload if kind=="copilot" else payload.model_copy(update={"intent":intent})
    try:
        return app.state.workflow.invoke({"request":request,"interpret_question":kind=="copilot"})["result"]
    except (duckdb.Error,HTTPException):
        raise
    except Exception as error:
        LOG.warning("Workflow failed: %s",type(error).__name__)
        raise HTTPException(503,"The workflow or configured analytical backend is unavailable.") from None


@app.post("/api/workflow/{kind}")
def workflow(kind:str,payload:Request,request:HTTPRequest,generate:bool=False,x_review_token:Annotated[str|None,Header()]=None):
    if kind=="copilot" and payload.workspace and payload.workspace.kind=="history":
        authorize(x_review_token,request)
        if not any(term in payload.question.casefold() for term in ("latest recorded decisions","recent recorded decisions","latest reviews")):
            raise HTTPException(422,"This authorized handoff returns recent stored decisions. Open Review History for the complete audit trail.")
        comparisons=comparison_review_history(x_review_token,request=request)
        events=registry_history(x_review_token,request=request)
        rows=[{"type":"Document comparison","project_id":(item["anchors"] or {}).get("project_id"),
               "date":item["recorded_at"],"decision":item["decision"],"note":item["rationale"]}
              for item in comparisons["items"][:5]]
        rows.extend({"type":"Intervention feedback","project_id":item["event"].get("project_id"),
                     "date":item["recorded_at"],"decision":item["event"].get("feedback"),"note":item["event"].get("issue")}
                    for item in events["items"][:5])
        answer=CopilotResponse(question=payload.question,intent="review_history",mode="deterministic_extractive",
            execution_status="answered",executive_summary="Here are the latest recorded decisions from the authorized local history.",
            workspace_result={"kind":"history","rows":rows},confidence_limitations=[
                "Up to five recent entries are shown from each registry. These are recorded decisions, not independent verification."],
            human_review_requirements=[],tools_called=["authorized_review_history"],provider_status="private read only",validation={})
        return {"answer":answer,"generation":{"status":"extractive","paragraphs":[]}}
    answer=ask(kind,payload)
    if kind == "prevention" and generate and payload.package:
        from procureiq.api.preventive_checks import checklist
        answer, generation = checklist(payload, answer, ask, tools().documents)
        return {"answer": answer, "generation": generation}
    return {"answer":answer,"generation":synthesis(answer,generate and kind=="copilot")}


@app.get("/api/scenarios/demo")
def demo():
    from procureiq.intelligence.evaluate import SCENARIO
    return {"label":"Hypothetical · seeded demonstration","input":SCENARIO}


app.post("/api/scenarios/template")(twin_impact.template)
app.post("/api/scenarios/timeline")(twin_impact.timeline)
app.post("/api/scenarios/impact")(twin_impact.impact)
app.post("/api/scenarios/draft")(twin_drafts.draft)
app.post("/api/scenarios/preview")(twin_drafts.preview)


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
    event: Intervention
    # Preserve existing clients that send revision metadata in the JSON body.
    registry_id: Annotated[str, Field(pattern="^[0-9a-f]{32}$")] | None = None
    expected_version: Annotated[int, Field(ge=0)] = 0


@app.post("/api/registry",status_code=201)
def registry_write(
    payload: RegistryWrite,
    request:HTTPRequest,
    x_review_token: Annotated[str | None, Header()] = None,
    registry_id: Annotated[str | None, Query(pattern="^[0-9a-f]{32}$")] = None,
    expected_version: Annotated[int | None, Query(ge=0)] = None,
):
    authorize(x_review_token,request)
    for key, value in (("registry_id", registry_id), ("expected_version", expected_version)):
        if value is not None and key in payload.model_fields_set and value != getattr(payload, key):
            raise HTTPException(422, f"Conflicting {key} in query and body.")
    resolved_id = registry_id if registry_id is not None else payload.registry_id
    resolved_version = expected_version if expected_version is not None else payload.expected_version
    try:
        verify_anchors(tools().documents,payload.event)
        return record(storage()/"web-interventions.sqlite",payload.event,resolved_id,resolved_version)
    except ValueError as error:
        raise HTTPException(409 if str(error)=="Stale version" else 422,str(error)) from None


@app.post("/api/export/{kind}/{format}")
def export_report(kind:str,format:Literal["csv","md"],payload:Request):
    answer=ask(kind,payload)
    if kind == "prevention" and payload.package and payload.question == "Prepare a preventive procurement checklist":
        from procureiq.api.preventive_checks import checklist
        answer, _ = checklist(payload, answer, ask, tools().documents)
    with TemporaryDirectory() as folder:
        export(answer,Path(folder),"procurement_report")
        content=(Path(folder)/f"procurement_report.{format}").read_bytes()
    mime="text/csv" if format=="csv" else "text/markdown"
    return Response(content,media_type=mime,headers={"Content-Disposition":f'attachment; filename="procurement_report.{format}"'})


@app.get("/api/registry/history")
def registry_history(x_review_token:Annotated[str|None,Header()]=None,
                     offset:Annotated[int,Query(ge=0,le=10000)]=0,
                     project:ProjectID|None=None,document:Text|None=None,
                     version:Text|None=None,passage:Text|None=None,
                     page:Annotated[int|None,Query(ge=1)]=None,
                     subject:Text|None=None,package_reference:Text|None=None,passage_only:bool=False,
                     request:HTTPRequest=None):
    authorize(x_review_token,request)
    anchor=(project,document,version,passage)
    if (any(anchor) or page is not None) and not all(anchor):
        raise HTTPException(422,"Select a complete document passage.")
    path=storage()/"web-interventions.sqlite"
    if not path.exists():
        return {"items":[],"next_offset":None}
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)) as db:
        statement="SELECT id,version,recorded_at,event FROM intervention_events"
        params=[]
        predicates=[]
        if project is not None:
            predicates.append("""project_id=? AND EXISTS (
                SELECT 1 FROM json_each(event,'$.evidence') AS evidence
                WHERE json_extract(evidence.value,'$.document_id')=?
                  AND json_extract(evidence.value,'$.document_version')=?
                  AND json_extract(evidence.value,'$.record_reference')=?
                  AND json_extract(evidence.value,'$.page') IS ?)""")
            params.extend((*anchor,page))
        if passage_only:
            predicates.append("json_extract(event,'$.subject_reference') IS NULL")
        if subject:
            predicates.append("json_extract(event,'$.subject_reference')=? AND json_extract(event,'$.package_reference') IS ?")
            params.extend((subject,package_reference))
        if predicates:
            statement+=" WHERE "+" AND ".join(predicates)
        rows=db.execute(statement+" ORDER BY recorded_at DESC,id,version DESC LIMIT 21 OFFSET ?",[*params,offset]).fetchall()
    items=[{"id":r[0],"version":r[1],"recorded_at":r[2],"event":json.loads(r[3])} for r in rows[:20]]
    if items and app.state.tools:
        with duckdb.connect(str(tools().documents),read_only=True) as db:
            names=dict(db.execute("SELECT project_id,project_name FROM projects WHERE project_id IN (SELECT unnest(?))",
                                  [[item["event"]["project_id"] for item in items]]).fetchall())
        for item in items:
            item["project_name"]=names.get(item["event"]["project_id"])
    return {"items":items,"next_offset":offset+20 if len(rows)>20 else None}


@app.get("/api/management-review")
def management_review_queue(filters: Annotated[management_review.ReviewQuery, Query()]):
    result=management_review.queue(tools(),filters,lambda request:ask("attention",request))
    if filters.format in {"csv","md"}:
        fields=["project_id","project_name","country","reported_closing_date","days_to_close",
                "record_update_date","eligible_reported_amount_usd","source_url","source_row"]
        if filters.objective=="combined":
            fields.append("review_score")
        scope=filters.model_dump(mode="json",exclude_none=True,exclude={"format"})
        if result["closing_window"]:
            scope.pop("horizon",None)
        else:
            scope.pop("closing_window",None)
        if filters.format=="csv":
            buffer=StringIO()
            csv_scope={f"scope_{key}":value for key,value in scope.items()}
            writer=csv.DictWriter(buffer,fieldnames=[*csv_scope,*fields],extrasaction="ignore")
            writer.writeheader()
            writer.writerows({**csv_scope,**row} for row in result["rows"])
            content,mime=buffer.getvalue(),"text/csv"
        else:
            def cell(value):
                return "" if value is None else str(value).replace("|",r"\|").replace("\n"," ")
            lines=["# Management Review","",*[f"- {key}: {value}" for key,value in scope.items()],"",
                   "| "+" | ".join(fields)+" |","|"+"---|"*len(fields)]
            lines += ["| "+" | ".join(cell(row.get(field)) for field in fields)+" |" for row in result["rows"]]
            content,mime="\n".join(lines)+"\n","text/markdown"
        return Response(content,media_type=mime,
                        headers={"Content-Disposition":f'attachment; filename="management-review.{filters.format}"'})
    return result


@app.get("/api/portfolio/insights")
def portfolio_insights(region:Text|None=None, project_id:ProjectID|None=None, country_key:Text|None=None,
                       sector:Text|None=None, subsector:Text|None=None):
    request=Request(question="Prepare a management briefing",region=region,project_id=project_id,country_key=country_key,sector=sector,subsector=subsector,limit=3)
    answer=ask("management",request)
    return {"priorities":[f for f in answer.proposed_actions if "review_score" in f.values],
            "concerns":answer.supporting_evidence[:2]}


@app.get("/api/quality/originals")
def quality_originals(entity_type:Text,entity_key:Text,gap:Text,rule:Text|None=None,
                      offset:Annotated[int,Query(ge=0,le=100000)]=0):
    from procureiq.intelligence.followups import originals

    with duckdb.connect(str(tools().warehouse),read_only=True) as db:
        return originals(db,entity_type,entity_key,gap,rule=rule,offset=offset)
