"""Build the Phase 4 document store, evidence graph, and local retrieval indexes."""
import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
import json
import re
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from time import monotonic

import duckdb
import numpy as np

from procureiq.documents.chunk import hierarchy, key
from procureiq.documents.embedding import Encoder, VERSION as MODEL_VERSION
from procureiq.documents.ingest import hash_file, write_json
from procureiq.documents.memory import compare_claims, compare_plans, extract, plan_facts, purpose
from procureiq.warehouse.bronze import literal

SCHEMA = {
    "projects": "project_id project_name country status region board_date closing_date stratum works_contracts:BIGINT project_source_url project_known_at project_source_row:BIGINT project_source_sha256 development_objective wds_total:BIGINT explicit_project_records:BIGINT available_types:JSON selected_types:JSON discovery_incomplete:BOOLEAN selection_reason",
    "catalog": "document_id version_id kind raw_type title project_ids:VARCHAR[] publication_date document_date reporting_period_candidate language report_number source_url download_url resolved_url retrieved_at sha256 bytes:BIGINT edition ingestion_status ingestion_error format parse_status page_count:BIGINT parse_warnings:JSON outline:JSON metadata:JSON",
    "project_documents": "project_id version_id document_id relation source_url known_at",
    "pages": "version_id number:INTEGER width:DOUBLE height:DOUBLE scanned:BOOLEAN ocr:BOOLEAN units:INTEGER",
    "sections": "id version_id parent_id title level:INTEGER page:INTEGER",
    "units": "id version_id section_id page:INTEGER bbox:DOUBLE[] text kind extraction cells:JSON original_cells:JSON original_text ocr_confidence:DOUBLE order:INTEGER",
    "chunks": "id version_id section_id unit_ids:VARCHAR[] pages:INTEGER[] text tokens:INTEGER sha256 kind model_version vector_processed_at",
    "observations": "id project_id document_id version_id unit_id page:INTEGER section_id section publication_date report_date source_kind reporting_purpose source_url download_url known_at category procurement_stage evidence_scope claim_class package_id contract_id observation_date passage verification_status trigger date_mentions:VARCHAR[] amount_mentions:VARCHAR[] extraction_confidence",
    "claims": "id project_id document_id version_id unit_id page:INTEGER section_id section publication_date report_date source_kind reporting_purpose source_url download_url known_at metric value rating_mentions:VARCHAR[] scope passage verification_status",
    "plan_facts": "id project_id version_id unit_id page:INTEGER section reference metric column_label value document_date publication_date known_at source_url verification_status",
    "differences": "id project_id metric left_id right_id classification verification_status known_at source_table",
    "nodes": "type id label",
    "edges": "id from_type from_id predicate to_type to_id version_id unit_id source_url event_date publication_date known_at confidence verification_status comparison_id",
}
def table(db, name, records, root):
    path = root / (name + ".jsonl")
    fields = {}
    for field in SCHEMA[name].split():
        column, _, dtype = field.partition(":")
        fields[column] = dtype or "VARCHAR"
    with path.open("w") as output:
        for record in records:
            output.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
    db.execute(f'CREATE TABLE "{name}" AS SELECT * FROM read_json(?, format=\'newline_delimited\', columns=?)',
               [str(path), fields])


def graph(rows):
    nodes, edges = {}, []
    project_ids = {p["project_id"] for p in rows["projects"]}

    def node(kind, uid, label):
        nodes[kind,uid] = {"type":kind,"id":uid,"label":label}

    def edge(types, predicate, document, unit=None, status="source_backed_structure", event=None):
        a, b, c, d = types
        version = document["version_id"]
        edges.append({"id":key(a,b,predicate,c,d,version,unit),"from_type":a,"from_id":b,"predicate":predicate,
                      "to_type":c,"to_id":d,"version_id":version,"unit_id":unit,
                      "source_url":document["source_url"],"event_date":event,
                      "publication_date":document.get("publication_date"),"known_at":document["retrieved_at"],
                      "confidence":"heuristic" if status=="unreviewed_candidate" else "publisher_or_extraction",
                      "verification_status":status})

    docs = {r["version_id"]:r for r in rows["catalog"] if r.get("version_id")}
    for p in rows["projects"]:
        project=p["project_id"]
        node("project",project,p["project_name"])
        source={"version_id":None,"source_url":p["project_source_url"],"retrieved_at":p["project_known_at"]}
        for entity, value, predicate in (
            ("development_objective",p.get("development_objective"),"PROJECT_HAS_REPORTED_DEVELOPMENT_OBJECTIVE"),
            ("milestone",p.get("board_date"),"PROJECT_HAS_REPORTED_BOARD_MILESTONE"),
        ):
            if value:
                uid=key(project,entity,value,p["project_source_sha256"],p["project_source_row"])
                node(entity,uid,str(value))
                edge(("project",project,entity,uid),predicate,source,status="publisher_project_workbook",
                     event=value if entity=="milestone" else None)
    for version, doc in docs.items():
        uid = doc["document_id"]
        node("document",uid,doc["title"])
        node("document_version",version,doc.get("edition") or doc["title"])
        edge(("document",uid,"document_version",version),"DOCUMENT_HAS_VERSION",doc,event=doc.get("document_date"))
        for project in doc["project_ids"]:
            if project in project_ids:
                edge(("project",project,"document",uid),"PROJECT_HAS_DOCUMENT",doc,status="publisher_project_id")
        if doc["kind"] == "POLICY":
            node("policy_version",version,doc.get("edition") or doc["title"])
            edge(("document_version",version,"policy_version",version),"PUBLISHES_POLICY_TEXT",doc)
    for section in rows["sections"]:
        doc = docs[section["version_id"]]
        uid = section["id"]
        node("document_section",uid,section["title"])
        if section["parent_id"]:
            edge(("document_section",section["parent_id"],"document_section",uid),"SECTION_CONTAINS_SUBSECTION",doc)
        else:
            edge(("document_version",doc["version_id"],"document_section",uid),"DOCUMENT_CONTAINS_SECTION",doc)
    evidence = {o["unit_id"] for o in rows["observations"]+rows["claims"]+rows["plan_facts"]}
    for unit in rows["units"]:
        if unit["id"] not in evidence:
            continue
        uid = unit["id"]
        doc = docs[unit["version_id"]]
        node("evidence_passage",uid,unit["kind"])
        edge(("document_section",unit["section_id"],"evidence_passage",uid),"SECTION_CONTAINS_EVIDENCE",doc,uid)
    for obs in rows["observations"]:
        if obs["project_id"] not in project_ids:
            continue
        cat, uid = obs["category"],obs["id"]
        project, passage = obs["project_id"],obs["unit_id"]
        doc = docs[obs["version_id"]]
        kind, predicate = {
            "anticipated_risk":("risk_observation","PROJECT_HAS_RISK_OBSERVATION"),
            "intervention":("intervention","PROJECT_HAS_DOCUMENTED_INTERVENTION"),
            "observed_outcome":("outcome","PROJECT_HAS_OBSERVED_OUTCOME"),
            "mitigation":("mitigation_action","PROJECT_HAS_MITIGATION_CANDIDATE"),
            "lesson":("institutional_lesson","PROJECT_HAS_LESSON"),
        }.get(cat,("procurement_observation","PROJECT_HAS_OBSERVATION"))
        # Source purpose rules prevent plans from being promoted to actual outcomes or actions.
        if obs["claim_class"] == "reported_expectation":
            kind,predicate = "procurement_observation","PROJECT_HAS_PLANNING_OBSERVATION"
        node(kind,uid,cat)
        edge(("project",project,kind,uid),predicate,doc,passage,"unreviewed_candidate")
        edge(("evidence_passage",passage,kind,uid),"EVIDENCE_SUPPORTS_OBSERVATION",doc,passage,"unreviewed_candidate")
        if kind == "institutional_lesson":
            stage = obs["procurement_stage"]
            node("procurement_stage",stage,stage)
            edge((kind,uid,"procurement_stage",stage),"LESSON_APPLIES_TO_PROCUREMENT_STAGE",doc,passage,"unreviewed_candidate")
    for fact in rows["plan_facts"]:
        project = fact["project_id"]
        if project not in project_ids:
            continue
        doc = docs[fact["version_id"]]
        uid = f"{project}:{fact['reference']}"
        node("procurement_package",uid,fact["reference"])
        edge(("project",project,"procurement_package",uid),"PROJECT_HAS_PLAN_ACTIVITY_REFERENCE",
             doc,fact["unit_id"],"unreviewed_candidate",fact.get("document_date"))
    for source_table, kind in (("claims","reported_rating"),("plan_facts","reported_plan_value")):
        facts={fact["id"]:fact for fact in rows[source_table] if fact["project_id"] in project_ids}
        for uid,fact in facts.items():
            node(kind,uid,f"{fact['metric']}: {fact['value']}")
            source=docs[fact["version_id"]]
            edge(("evidence_passage",fact["unit_id"],kind,uid),"EVIDENCE_SUPPORTS_REPORTED_VALUE",
                 source,fact["unit_id"],"unreviewed_candidate")
        for relation in rows["differences"]:
            if relation["source_table"] != source_table or relation["left_id"] not in facts or relation["right_id"] not in facts:
                continue
            left,right=facts[relation["left_id"]],facts[relation["right_id"]]
            edge((kind,left["id"],kind,right["id"]),"REPORTS_COMPARABLE_DIFFERENCE_CANDIDATE",
                 docs[right["version_id"]],right["unit_id"],"unreviewed_candidate")
            edges[-1]["comparison_id"]=relation["id"]
            edges[-1]["known_at"]=relation["known_at"]
    unique_edges = {edge["id"]:edge for edge in edges}
    return list(nodes.values()),list(unique_edges.values())


def create_indexes(rows, target, encoder):
    chunks = rows["chunks"]
    with sqlite3.connect(target/"keywords.sqlite") as db:
        db.execute("CREATE VIRTUAL TABLE chunks USING fts5(chunk_id UNINDEXED, version_id UNINDEXED, text, tokenize='unicode61')")
        db.executemany("INSERT INTO chunks VALUES (?,?,?)",[(x["id"],x["version_id"],x["text"]) for x in chunks])
    by_version = defaultdict(list)
    for chunk in chunks:
        by_version[chunk["version_id"]].append(chunk)
    markers = re.compile(r"procurement|tender|bid evaluation|contract management|implementation progress|"
                         r"outcome rating|procurement risk|lessons learned|passation|appels? d.offres", re.I)
    vector_chunks = []
    for group in by_version.values():
        ranked = sorted(group,key=lambda row:(-(len(markers.findall(row["text"])) / max(40,row["tokens"])**.55),row["id"]))
        selected = [row for row in ranked if markers.search(row["text"]) and row["tokens"]>=18][:8]
        if not selected:
            selected = [next((row for row in group if row["tokens"]>=30),group[0])]
        vector_chunks.extend(selected)
    texts = {chunk["sha256"]:chunk["text"] for chunk in vector_chunks}
    hashes = sorted(texts)
    cache = target.parent.parent / "embedding-cache-v1.npz"
    prior = {}
    if cache.exists():
        with np.load(cache, allow_pickle=False) as data:
            if str(data["version"]) == MODEL_VERSION:
                prior = dict(zip(data["hashes"],zip(data["vectors"],data["processed_at"])))
    new = [digest for digest in hashes if digest not in prior]
    indexed_at = datetime.now(timezone.utc).isoformat()
    for start in range(0,len(new),160):
        if start % 1600 == 0:
            print(f"Embedding {start} of {len(new)} new chunk texts", flush=True)
        batch = new[start:start+160]
        vectors = encoder.vectorize([texts[digest] for digest in batch])
        prior.update({digest:(vector,indexed_at) for digest,vector in zip(batch,vectors)})
    np.savez(cache.with_suffix(".tmp.npz"), version=MODEL_VERSION, hashes=hashes,
             vectors=np.array([prior[digest][0] for digest in hashes]),
             processed_at=np.array([prior[digest][1] for digest in hashes]))
    cache.with_suffix(".tmp.npz").replace(cache)
    for chunk in vector_chunks:
        chunk["model_version"] = MODEL_VERSION
        chunk["vector_processed_at"] = prior[chunk["sha256"]][1]
    np.savez(target/"vectors.npz", ids=np.array([x["id"] for x in vector_chunks]),
             vectors=np.array([prior[x["sha256"]][0] for x in vector_chunks]))
    return {"keyword_chunks":len(chunks),"vector_chunks":len(vector_chunks),"unique_vector_texts":len(hashes),
            "new_embeddings":len(new),"model_version":MODEL_VERSION}


def build(root, model, warehouse, parse_index=None):
    start = monotonic()
    projects = json.loads((root/"cohort.json").read_text())
    catalog = json.loads((root/"catalog.json").read_text())
    parsed = json.loads((parse_index or root/"parse-index.json").read_text())
    original_sha = hash_file(warehouse)
    implementation=("build.py","chunk.py","embedding.py","memory.py","analytics.sql")
    config_digest = key(*(hash_file(Path(__file__).with_name(name)) for name in implementation),
                        *(hash_file(root/name) for name in ("catalog.json","cohort.json")),
                        *(hash_file(root/"parsed"/r["file"]) for r in parsed), MODEL_VERSION, original_sha)
    releases = root/"releases"
    releases.mkdir(exist_ok=True)
    release = releases/config_digest
    if release.exists():
        print(f"Reused {release} in {monotonic()-start:.3f}s",flush=True)
        return release
    index = {r["sha256"]:r["file"] for r in parsed}
    rows = {name:[] for name in SCHEMA}
    with duckdb.connect(str(warehouse),read_only=True) as baseline:
        evidence = baseline.execute("""SELECT p.project_id,b."Project Development Objective ",
              s.source_url,s.retrieval_at::VARCHAR,p.source_row,s.sha256 FROM silver.projects p
              JOIN bronze.projects b USING(source_id,source_row) JOIN bronze.sources s USING(source_id)""").fetchall()
    known={r[0]:r[1:] for r in evidence}
    for item in projects:
        item.update(dict(zip(("development_objective","project_source_url","project_known_at",
                              "project_source_row","project_source_sha256"),known[item["project_id"]])))
    rows["projects"] = projects
    rows["catalog"] = catalog
    encoder = Encoder(model)
    project_ids = {p["project_id"] for p in projects}
    for doc in catalog:
        if not doc.get("sha256"):
            doc["parse_status"] = "unavailable"
            continue
        data = json.loads((root/"parsed"/index[doc["sha256"]]).read_text())
        version = doc["version_id"]
        doc.update({"format":data["format"],"parse_status":data["status"],"page_count":len(data["pages"]) if data["format"]=="pdf" else None,
                    "parse_warnings":data["warnings"],"outline":data["outline"]})
        for unit in data["units"]:
            if unit["page"] not in (1,2,3):
                continue
            period = re.search(r"(?:reporting period|procurement plan period|period covered by this procurement plan)"
                               r"\s*[:–-]\s*([^\n]{5,100})", unit["text"], re.I)
            if period:
                doc["reporting_period_candidate"] = period.group(0)
                break
        for project in doc["project_ids"]:
            if project in project_ids:
                rows["project_documents"].append({"project_id":project,"version_id":version,"document_id":doc["document_id"],
                    "relation":"publisher_projectid","source_url":doc["source_url"],"known_at":doc["retrieved_at"]})
        if not data["units"]:
            continue
        sections, units, chunks = hierarchy(version,data["units"],encoder.tokenizer)
        for name, records in (("sections",sections),("units",units),("chunks",chunks),("pages",data["pages"])):
            rows[name].extend({**r,"version_id":version} for r in records)
        if not project_ids.intersection(doc["project_ids"]):
            continue
        observations, claims = extract(doc,units,sections)
        rows["observations"].extend(observations)
        rows["claims"].extend(claims)
        rows["plan_facts"].extend(plan_facts(doc,units,sections))
    rows["differences"] = [{**r,"source_table":name} for name, facts, compare in (
        ("claims",rows["claims"],compare_claims),("plan_facts",rows["plan_facts"],compare_plans)) for r in compare(facts)]
    rows["nodes"],rows["edges"] = graph(rows)
    prepared = monotonic()
    print(f"Prepared {len(rows['chunks'])} chunks; embedding locally",flush=True)
    with TemporaryDirectory(dir=releases) as name:
        stage = Path(name)/"release"
        stage.mkdir()
        embedding = create_indexes(rows,stage,encoder)
        embedded = monotonic()
        with duckdb.connect(str(stage/"documents.duckdb")) as db:
            for table_name, records in rows.items():
                table(db,table_name,records,Path(name))
            db.execute((Path(__file__).parent/"analytics.sql").read_text())
            db.execute("CHECKPOINT")
            checks = validate(db)
            export_review(db, stage/"evidence-review.csv")
        metrics = {"release_id":config_digest,"warehouse_sha256":original_sha,"counts":{k:len(v) for k,v in rows.items()},
                   "documents_by_kind":dict(Counter(d["kind"] for d in catalog if d.get("sha256"))),
                   "parse_status":dict(Counter(d["parse_status"] for d in catalog)),
                   "format":dict(Counter(d["format"] for d in catalog if d.get("format"))),
                   "scanned_pages":sum(p["scanned"] for p in rows["pages"]),
                   "unextracted_pages":sum(not p["units"] for p in rows["pages"]),
                   "tables":sum(u["kind"]=="table" for u in rows["units"]),
                   "observation_status":dict(Counter(r["verification_status"] for r in rows["observations"])),
                   "edge_status":dict(Counter(r["verification_status"] for r in rows["edges"])),
                   "linked_projects":len({r["project_id"] for r in rows["project_documents"]}),
                   "chunk_length_bands":dict(Counter("400_to_800" if 400<=r["tokens"]<=800 else
                         "below_400" if r["tokens"]<400 else "above_800" for r in rows["chunks"])),
                   "seconds":{"preparation":round(prepared-start,3),"embedding":round(embedded-prepared,3),
                              "database_and_checks":round(monotonic()-embedded,3),"total":round(monotonic()-start,3)},
                   "index":embedding,"checks":checks}
        write_json(stage/"metrics.json",metrics)
        stage.rename(release)
    print(release,flush=True)
    return release


def validate(db):
    queries = {
        "duplicate_versions":"SELECT count(*) FROM (SELECT version_id FROM catalog WHERE version_id IS NOT NULL GROUP BY 1 HAVING count(*)>1)",
        "duplicate_nodes":"SELECT count(*) FROM (SELECT type,id FROM nodes GROUP BY ALL HAVING count(*)>1)",
        "dangling_from":"SELECT count(*) FROM edges e ANTI JOIN nodes n ON n.type=e.from_type AND n.id=e.from_id",
        "dangling_to":"SELECT count(*) FROM edges e ANTI JOIN nodes n ON n.type=e.to_type AND n.id=e.to_id",
        "edge_provenance_missing":"SELECT count(*) FROM edges WHERE (version_id IS NULL AND verification_status <> 'publisher_project_workbook') OR source_url IS NULL OR known_at IS NULL OR confidence IS NULL OR verification_status IS NULL",
        "unsupported_attribution":"SELECT count(*) FROM observations WHERE contract_id IS NOT NULL OR package_id IS NOT NULL OR evidence_scope<>'project'",
        "citation_text_mismatch":"SELECT count(*) FROM observations o LEFT JOIN units u ON u.id=o.unit_id WHERE u.id IS NULL OR u.page IS DISTINCT FROM o.page OR u.version_id<>o.version_id OR u.text<>o.passage",
        "citation_page_missing":"SELECT count(*) FROM units u ANTI JOIN pages p ON p.version_id=u.version_id AND p.number=u.page WHERE u.page IS NOT NULL",
        "section_parent_missing":"SELECT count(*) FROM sections s ANTI JOIN sections p ON s.parent_id=p.id AND s.version_id=p.version_id WHERE s.parent_id IS NOT NULL",
        "chunk_unit_missing":"SELECT count(*) FROM (SELECT version_id, unnest(unit_ids) unit_id FROM chunks) c ANTI JOIN units u ON u.id=c.unit_id AND u.version_id=c.version_id",
        "missing_metadata":"SELECT count(*) FROM catalog WHERE ingestion_status='downloaded' AND (version_id IS NULL OR sha256 IS NULL OR language IS NULL OR source_url IS NULL)",
        "metadata_attachment":"SELECT count(*) FROM project_documents j JOIN catalog c USING(version_id) WHERE NOT list_contains(c.project_ids,j.project_id)",
        "invalid_project_link_time":"SELECT count(*) FROM project_documents WHERE try_cast(known_at AS TIMESTAMPTZ) IS NULL",
        "difference_approval_bug":"SELECT count(*) FROM differences WHERE verification_status<>'unreviewed_candidate'",
        "edge_comparison_provenance":"SELECT count(*) FROM (SELECT comparison_id FROM edges WHERE comparison_id IS NOT NULL) e ANTI JOIN differences d ON e.comparison_id=d.id",
        "doc_false_success":"SELECT count(*) FROM catalog c WHERE parse_status IN ('success','partial') AND NOT EXISTS (SELECT 1 FROM units u WHERE u.version_id=c.version_id)",
    }
    output = {name:db.execute(sql).fetchone()[0] for name,sql in queries.items()}
    if any(output.values()):
        raise ValueError(f"Document warehouse gates failed: {output}")
    return output


def export_review(db, path):
    result = db.execute("""
      WITH ord AS (
        SELECT o.*, row_number() OVER(PARTITION BY o.category ORDER BY sha256(o.id)) AS rank
        FROM observations o
      )
      SELECT o.id,o.project_id,o.category,o.procurement_stage,o.claim_class,o.verification_status,
             o.document_id,o.version_id,o.source_url,o.download_url,o.page,o.section,o.publication_date,o.report_date,
             o.passage,u.bbox, e.predicate AS review_edge_type, e.id AS review_edge_id,
             NULL::VARCHAR AS reviewer_decision, NULL::VARCHAR AS reviewer_notes
      FROM ord o JOIN units u ON u.id=o.unit_id
      LEFT JOIN edges e ON e.to_id=o.id AND e.predicate LIKE 'PROJECT_HAS%'
      WHERE rank<=4 ORDER BY category,rank
    """)
    from procureiq.warehouse.__main__ import safe_cell
    with path.open("w",newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow([x[0] for x in result.description])
        writer.writerows([safe_cell(v) for v in row] for row in result.fetchall())


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("workspace",type=Path)
    cli.add_argument("model",type=Path)
    cli.add_argument("warehouse",type=Path)
    cli.add_argument("--parse-index",type=Path)
    args = cli.parse_args()
    build(args.workspace,args.model,args.warehouse,args.parse_index)
