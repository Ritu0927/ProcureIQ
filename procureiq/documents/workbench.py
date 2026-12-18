"""Read-only project investigation, fingerprints and bounded retrieval evaluation."""
import argparse
from datetime import datetime,timezone
from collections import defaultdict
import json
from pathlib import Path
import re
import sqlite3
from time import monotonic

import duckdb
import numpy as np

from procureiq.documents.embedding import Encoder
from procureiq.documents.ingest import write_json
from procureiq.documents.parse import normalized


def cited_excerpt(text):
    """Return the verbatim passage visible in an evidence card."""
    return text.strip()[:1100]


CURATED = Path(__file__).with_name("reviewed-passages.json")
LOCAL_REVIEWS = Path(__file__).resolve().parents[2] / "data/reviewed/reviewed-passages.json"
QUESTION_SET = Path(__file__).with_name("questions.json")
VALID_PURPOSES = {
    "planning":("PAD","PPSD","PLAN","ISR","ICR","ICRR"),
    "implementation":("ISR","ICRR","ICR","PPAR","PLAN","PAD"),
    "outcome":("PPAR","ICRR","ICR","ISR","PAD"),
    "policy":("POLICY","GUIDANCE","SPD"),
    "transaction":("official_notice","official_signature","PLAN","ISR"),
}


def dicts(db, query, params=()):
    result = db.execute(query,params)
    columns = [column[0] for column in result.description]
    return [dict(zip(columns,row)) for row in result.fetchall()]


def instant(value):
    stamp=datetime.fromisoformat(value)
    return stamp if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)


def reviewed(db, cutoff=None):
    source = json.loads((LOCAL_REVIEWS if LOCAL_REVIEWS.is_file() else CURATED).read_text())
    matches = []
    for row in source:
        found = dicts(db,"""SELECT c.version_id,c.download_url,o.source_kind,o.id AS observation_id,
             o.passage,o.known_at, o.publication_date
            FROM observations o JOIN catalog c USING(version_id)
            WHERE o.document_id=? AND o.project_id=? AND o.page=? AND o.category=?
            ORDER BY o.id""",[row["document_id"],row["project_id"],row["page"],row["category"]])
        for match in found:
            if normalized(row["anchor"]).casefold() not in normalized(match["passage"]).casefold():
                continue
            if cutoff and (instant(match["known_at"]) > instant(cutoff) or not match["publication_date"] or instant(match["publication_date"]) > instant(cutoff)):
                continue
            matches.append({**row,**match,"verification_status":"source_passage_checked"})
            break
    return matches


def investigate(store, warehouse, project, cutoff=None, purpose="implementation"):
    with duckdb.connect(str(store),read_only=True) as docs, duckdb.connect(str(warehouse),read_only=True) as wb:
        project_row = dicts(docs,"SELECT * FROM projects WHERE project_id=?",[project])
        if not project_row:
            raise ValueError("Project is outside the public pilot cohort")
        if cutoff and instant(project_row[0]["project_known_at"]) > instant(cutoff):
            return {"project_id":project,"timeline":[],"reason":"project_snapshot_unavailable_as_of_cutoff"}
        events = dicts(docs,"""SELECT * FROM project_timeline WHERE project_id=? AND event_type='public_document'
           AND (? IS NULL OR try_cast(known_at AS TIMESTAMPTZ)<=?::TIMESTAMPTZ)""",[project,cutoff,cutoff])
        for table, date_field, id_field, note, title, url in [
            ("silver.notices","source_publication_date","notice_id","official_notice","description_raw","n.notice_url"),
            ("silver.contracts","signing_date","contract_id","official_signature","description_raw","s.source_url"),
        ]:
            rows = dicts(wb,f"""SELECT {id_field} reference, {date_field}::VARCHAR event_at,
                {title} title, {url} url, n.known_at::VARCHAR known_at, n.source_row,s.sha256 source_sha256
                FROM {table} n JOIN bronze.sources s USING(source_id)
                WHERE project_id=? AND (? IS NULL OR n.known_at<=?::TIMESTAMPTZ)
                AND (? IS NULL OR {date_field} <= timezone('UTC',?::TIMESTAMPTZ)::DATE)
                ORDER BY {date_field},{id_field}""",[project,cutoff,cutoff,cutoff,cutoff])
            events.extend({**row,"source_role":note,"verification_status":"publisher_record",
                           "event_type":note} for row in rows)
        rank = VALID_PURPOSES[purpose]
        comparisons = dicts(docs,"""SELECT * FROM comparable_claim_differences WHERE project_id=?
          AND (? IS NULL OR try_cast(known_at AS TIMESTAMPTZ)<=?::TIMESTAMPTZ)
          ORDER BY left_report_date,right_report_date,id""",[project,cutoff,cutoff])
        evidence = [row for row in reviewed(docs,cutoff) if row["project_id"]==project]
        evidence.sort(key=lambda row:rank.index(row["source_kind"]) if row["source_kind"] in rank else len(rank))
        candidates = dicts(docs,"""SELECT project_id,category,reporting_purpose,source_kind,report_date,observation_date,
                  page,section,pasSage,download_url,known_at,verification_status
                  FROM observations WHERE project_id=? AND (? IS NULL OR try_cast(known_at AS TIMESTAMPTZ)<=?::TIMESTAMPTZ)
                  AND category IN ('anticipated_risk','reported_delay_cause','implementation_bottleneck',
                                   'intervention','observed_outcome','lesson')
                  QUALIFY row_number() OVER(PARTITION BY source_kind,category ORDER BY page NULLS LAST,id)<=2
                  ORDER BY report_date, source_kind,category,page""",[project,cutoff,cutoff])
        return {"project":project_row[0],"purpose":purpose,"source_order":rank,
                "candidate_observations":candidates,
                "timeline":sorted(events,key=lambda row:(not bool(row["event_at"]),
                                          (row["event_at"] or "")[:10],row["reference"])),
                "reviewed_document_passages":evidence,"rating_differences":comparisons,
                "relationship_scope":"Project context only. Chronology does not establish causality."}


def comparisons(store, warehouse, project, cutoff):
    with duckdb.connect(str(store),read_only=True) as docs, duckdb.connect(str(warehouse),read_only=True) as wb:
        portfolio = {p["project_id"]:p for p in dicts(docs,"SELECT project_id,country,region FROM projects")}
        if project not in portfolio:
            raise ValueError("Project outside the public pilot cohort")
        eligible = {row[0] for row in wb.execute("SELECT project_id FROM silver.known_project_identity(?)",[cutoff]).fetchall()}
        if project not in eligible:
            return {"cutoff":cutoff,"project_id":project,"comparisons":[],"reason":"identity_unavailable_as_of_cutoff"}
        sector_rows = wb.execute("""SELECT project_id,sector FROM silver.project_sectors p JOIN bronze.sources s USING(source_id)
              WHERE s.retrieval_at <= ?::TIMESTAMPTZ""",[cutoff]).fetchall()
        sectors, experience = defaultdict(set), defaultdict(set)
        for pid, sector in sector_rows:
            if pid in portfolio and sector:
                sectors[pid].add(sector)
        for item in reviewed(docs,cutoff):
            if item["role"] == "planning_source":
                experience[item["project_id"]].add(item["category"])
        base = portfolio[project]
        results = []
        for pid,row in portfolio.items():
            if pid==project or pid not in eligible:
                continue
            parts, details = {}, {}
            for field in ("country","region"):
                if base[field] and row[field]:
                    parts[field] = float(base[field]==row[field])
            for field, values in (("sectors",sectors),("reviewed_planning_experience",experience)):
                if values[project] and values[pid]:
                    parts[field] = len(values[project]&values[pid])/len(values[project]|values[pid])
                    details[field] = sorted(values[project]&values[pid])
            results.append({"project_id":pid,"similarity":round(sum(parts.values())/len(parts),5) if parts else None,
                            "components":parts,"shared_evidence_features":details,
                            "missing_components":sorted({"country","region","sectors","reviewed_planning_experience"}-set(parts))})
        return {"project_id":project,"cutoff":cutoff,"comparisons":sorted(results,key=lambda x:(-(x["similarity"] or 0),x["project_id"]))}


class Search:
    def __init__(self, release, model):
        self.release=release
        self.db=duckdb.connect(str(release/"documents.duckdb"),read_only=True)
        self.terms=sqlite3.connect(f"{(release/'keywords.sqlite').resolve().as_uri()}?mode=ro",uri=True)
        with np.load(release/"vectors.npz",allow_pickle=False) as index:
            self.ids=index["ids"]
            self.vectors=index["vectors"]
        self.encoder=Encoder(model)
        self.positions={value:i for i,value in enumerate(self.ids)}

    def close(self):
        self.db.close()
        self.terms.close()

    def query(self, question, project_id=None, limit=10, purpose=None):
        docs = dicts(self.db,"""SELECT ch.id,ch.pages,ch.text,ch.version_id,c.document_id,c.kind,c.download_url
            FROM chunks ch JOIN catalog c USING(version_id)
            WHERE (? IS NULL OR list_contains(c.project_ids,?))""",[project_id,project_id])
        index = {r["id"]:r for r in docs}
        if not index:
            return {kind:[] for kind in ("keyword","vector","hybrid")}
        words = list(dict.fromkeys(re.findall(r"[^\W_]{3,}",question.lower())))[:30]
        expression = " OR ".join('"' + word + '"' for word in words)
        versions = sorted({r["version_id"] for r in docs})
        if expression:
            placeholders=",".join("?" for _ in versions)
            lexical=[row[0] for row in self.terms.execute(f"""SELECT chunk_id FROM chunks
              WHERE chunks MATCH ? AND version_id IN ({placeholders}) ORDER BY bm25(chunks),chunk_id LIMIT 60""",
              (expression,*versions))]
        else:
            lexical=[]
        candidates = np.array([self.positions[u] for u in index if u in self.positions], dtype=int)
        vector = self.encoder.vectorize([question],"query")[0]
        similarity = self.vectors[candidates] @ vector
        order = np.argsort(-similarity,kind="stable")[:60]
        semantic=[str(self.ids[candidates[i]]) for i in order]
        scores=defaultdict(float)
        for ranking in (lexical,semantic):
            for pos,uid in enumerate(ranking,1):
                scores[uid]+=1/(50+pos)
        if purpose:
            preferences = VALID_PURPOSES[purpose]
            for uid in scores:
                kind = index[uid]["kind"]
                if kind in preferences:
                    scores[uid]+=.002/(preferences.index(kind)+1)
        blended=sorted(scores,key=lambda uid:(-scores[uid],uid))
        return {name:[index[uid] for uid in ranking[:limit]]
                for name,ranking in (("keyword",lexical),("vector",semantic),("hybrid",blended))}


def evaluate(release, model):
    search=Search(release,model)
    ran=[]
    try:
        for item in json.loads(QUESTION_SET.read_text()):
            anchor = normalized(item["anchor"]).casefold()
            expected = dicts(search.db,"""SELECT u.text FROM units u JOIN catalog c USING(version_id)
                 WHERE c.document_id=? AND u.page=?""",[item["doc"],item["page"]])
            if not any(anchor in normalized(row["text"]).casefold() for row in expected):
                raise ValueError(f"Unverified evaluation anchor: {item['id']}")
            start=monotonic()
            results=search.query(item["question"],item["project_id"],10)
            elapsed=round(1000*(monotonic()-start),3)
            scores={name: next((i for i,r in enumerate(rows,1)
                      if r["document_id"]==item["doc"] and item["page"] in r["pages"]
                      and anchor in normalized(r["text"]).casefold()),None) for name,rows in results.items()}
            ran.append({**item,"rank":scores,"elapsed_ms":elapsed})
    finally:
        search.close()
    return {"questions":ran,"evaluation":"Manually located source anchors; exact document, page and passage match",
            "summary":{name:{"hits_at_5":sum(item["rank"][name] is not None and item["rank"][name]<=5 for item in ran),
                    "hits_at_10":sum(item["rank"][name] is not None for item in ran),
                    "mrr_at_10":round(sum(1/item["rank"][name] for item in ran if item["rank"][name])/len(ran),4)}
                for name in ("keyword","vector","hybrid")}}


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("release",type=Path)
    commands=cli.add_subparsers(dest="action",required=True)
    ev=commands.add_parser("evaluate")
    ev.add_argument("model",type=Path)
    for action in ("investigate","compare"):
        sub=commands.add_parser(action)
        sub.add_argument("warehouse",type=Path)
        sub.add_argument("project")
        sub.add_argument("--cutoff",required=action=="compare")
        if action=="investigate":
            sub.add_argument("--purpose",choices=sorted(VALID_PURPOSES),default="implementation")
    cli.add_argument("--output",type=Path)
    args=cli.parse_args()
    db=args.release/"documents.duckdb"
    if args.action=="evaluate":
        output=evaluate(args.release,args.model)
    elif args.action=="investigate":
        output=investigate(db,args.warehouse,args.project,args.cutoff,args.purpose)
    else:
        output=comparisons(db,args.warehouse,args.project,args.cutoff)
    if args.output:
        write_json(args.output,output)
    else:
        print(json.dumps(output,indent=2,default=str))
