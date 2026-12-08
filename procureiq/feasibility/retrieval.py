"""Full-coverage latent retrieval and a frozen, provisional source-anchor evaluation."""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
import math
from pathlib import Path
import re
import resource
from time import monotonic

import joblib
import numpy as np
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.preprocessing import normalize

from procureiq.documents.ingest import write_json
from procureiq.documents.parse import normalized
from procureiq.documents.workbench import Search, dicts


def signature(rows):
    return hashlib.sha256("\n".join(row["id"]+row["sha256"] for row in rows).encode()).hexdigest()


def full_index(db, directory, rows):
    stamp=signature(rows)
    path=directory/f"lsa-{stamp[:16]}.joblib"
    started=monotonic()
    if path.exists():
        payload=joblib.load(path)
        return payload, {"seconds":round(monotonic()-started,3),"reused":True}
    vectorizer=TfidfVectorizer(max_features=40000,min_df=2,ngram_range=(1,2),sublinear_tf=True,dtype=np.float32)
    document_matrix=vectorizer.fit_transform(row["text"] for row in rows)
    projection=TruncatedSVD(n_components=96,n_iter=4,random_state=19)
    vectors=normalize(projection.fit_transform(document_matrix))
    payload=(vectorizer,projection,vectors,stamp)
    temporary=path.with_suffix(".tmp")
    joblib.dump(payload,temporary)
    temporary.replace(path)
    return payload, {"seconds":round(monotonic()-started,3),"reused":False,
                     "max_rss_platform_units":resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}


def build_questions(db):
    projects=dict(db.execute("SELECT project_id,project_name FROM projects").fetchall())
    items=[]
    categories={
        "reported_delay_cause":"Which passage reports an explanation for procurement delays",
        "intervention":"Which passage discusses a procurement-related intervention",
        "lesson":"Which passage discusses a lesson or recommendation",
        "planning_problem":"Which passage discusses procurement planning",
        "specification_readiness":"Which passage discusses technical specifications or design readiness",
        "financial_execution":"Which passage discusses financial execution in procurement context",
        "capacity":"Which passage describes institutional capacity for procurement",
        "anticipated_risk":"Which passage discusses an anticipated procurement risk",
        "contract_management":"Which passage concerns contract management or supervision",
    }
    for category,prompt in categories.items():
        rows=dicts(db,"""SELECT project_id,document_id,page,passage,source_kind,report_date,known_at,trigger
          FROM observations WHERE category=? AND page IS NOT NULL
          QUALIFY row_number() OVER (PARTITION BY project_id ORDER BY sha256(id))=1
          ORDER BY sha256(project_id || category) LIMIT 6""",[category])
        for n,row in enumerate(rows):
            scope=row["project_id"] if n%3 else None
            locator = f"for {projects[row['project_id']]} in its {row['source_kind']} dated {(row['report_date'] or '')[:10]}"
            items.append({"question":f"{prompt} {locator}?", "project_filter":scope,
                          "projects":[row["project_id"]],"category":category if scope else "unknown_project_"+category,
                          "evidence":[{"document":row["document_id"],"page":row["page"],"anchor":normalized(row["passage"])[:115]}],
                          "acceptable_answer":normalized(row["passage"])[:650],"answerable":True})
    ratings=dicts(db,"""SELECT project_id, metric, left_page,right_page, left_passage,right_passage,l.document_id ld,r.document_id rd
      FROM comparable_claim_differences x JOIN claims l ON l.id=x.left_id JOIN claims r ON r.id=x.right_id
      WHERE left_page IS NOT NULL AND right_page IS NOT NULL
      QUALIFY row_number() OVER(PARTITION BY x.project_id,x.metric ORDER BY sha256(x.id))=1
      ORDER BY sha256(x.id) LIMIT 7""".replace("SELECT project_id, metric","SELECT x.project_id, x.metric"))
    for row in ratings:
        items.append({"question":f"Compare the published reports for {projects[row['project_id']]} on {row['metric'].replace('_',' ')}. How do they differ?",
          "project_filter":row["project_id"],"projects":[row["project_id"]],"category":"multi_document_rating_difference",
          "evidence":[{"document":row[first],"page":row[page],"anchor":normalized(row[text])[:100]} for first,page,text in
                      (("ld","left_page","left_passage"),("rd","right_page","right_passage"))],
          "acceptable_answer":[normalized(row[x])[:300] for x in ("left_passage","right_passage")],"answerable":True})
    # Compound question using explicitly located public records for two distinct projects.
    for a,b in [("P146970","P163592"),("P093775","P147521")]:
        precedent=dicts(db,"""SELECT project_id,document_id,page,passage FROM observations
          WHERE project_id IN (?,?) AND category IN ('reported_delay_cause','implementation_bottleneck') AND page IS NOT NULL
          QUALIFY row_number() OVER(PARTITION BY project_id ORDER BY sha256(id))=1""",[a,b])
        if len(precedent)==2:
            items.append({"question":f"Compare historical implementation issues for {projects[a]} and {projects[b]} using evidence from both projects.",
                "project_filter":None,"projects":[a,b],"category":"cross_project_comparison",
                "evidence":[{"document":r["document_id"],"page":r["page"],"anchor":normalized(r["passage"])[:100]} for r in precedent],
                "acceptable_answer":[normalized(r["passage"])[:350] for r in precedent],"answerable":True})
    for source,topic,phrase in [
        ("POLICY","What rules or considerations discuss value for money in the 2025 procurement regulations?","Value for Money"),
        ("GUIDANCE","What guidance discusses market analysis when preparing a PPSD?","market analysis"),
        ("POLICY","Find the requirements discussing procurement planning in the 2025 regulations.","Procurement Plan"),
    ]:
        row=dicts(db,"""SELECT c.document_id,u.page,u.text FROM units u JOIN catalog c USING(version_id)
            WHERE c.kind=? AND u.page IS NOT NULL AND contains(lower(u.text),lower(?)) AND length(u.text)>120
            ORDER BY u.page,u.id LIMIT 1""",[source,phrase])[0]
        items.append({"question":topic,"project_filter":None,"projects":[],"category":"policy","evidence":[
            {"document":row["document_id"],"page":row["page"],"anchor":normalized(row["text"])[:100]}],
            "acceptable_answer":normalized(row["text"])[:450],"answerable":True})
    nums=dicts(db,"""SELECT project_id,document_id,page,passage FROM observations
         WHERE len(amount_mentions)>0 AND page IS NOT NULL AND source_kind IN ('ICR','ICRR')
         QUALIFY row_number() OVER(PARTITION BY project_id ORDER BY sha256(id))=1
         ORDER BY sha256(project_id) LIMIT 5""")
    for row in nums:
        items.append({"question":f"Find a reported monetary figure discussed in the completion evidence for {projects[row['project_id']]}. What does the passage say?",
            "project_filter":row["project_id"],"projects":[row["project_id"]],"category":"numerical",
            "evidence":[{"document":row["document_id"],"page":row["page"],"anchor":normalized(row["passage"])[:100]}],
            "acceptable_answer":normalized(row["passage"])[:650],"answerable":True})
    for n,topic in enumerate(("the exact payment made to the second-ranked bidder","the signed amendment register for every contract",
                              "the final physical completion date for every works contract","the private evaluator scoring sheets",
                              "the independently audited expenditures for each package","the full package cancellation denominator")):
        pid=sorted(projects)[n]
        items.append({"question":f"What is {topic} for {projects[pid]}?","project_filter":pid,"projects":[pid],
                      "category":"insufficient_evidence","evidence":[],"acceptable_answer":"Abstain; corpus adequacy requires independent review.",
                      "answerable":False})
    sources={r["document_id"]:r for r in dicts(db,"""SELECT document_id,version_id,download_url
                  FROM catalog WHERE version_id IS NOT NULL ORDER BY retrieved_at,version_id""")}
    for i,item in enumerate(items):
        for ref in item["evidence"]:
            source=sources[ref["document"]]
            ref.update({"source_url":f"{source['download_url']}#page={ref['page']}",
                        "version_id":source["version_id"]})
        holdout=not item["projects"] or all(int(hashlib.sha256(x.encode()).hexdigest(),16)%4!=0 for x in item["projects"])
        item.update({"id":f"P5A-{i+1:03d}","split":"held_out" if holdout else "development",
                     "reference_status":"provisional_source_anchor"})
    return items


def relevant(row, reference):
    return (row["document_id"]==reference["document"] and reference["page"] in row["pages"]
            and reference["anchor"].casefold() in normalized(row["text"]).casefold())


def scores(ranked, references,k):
    found=set()
    gain=0.0
    first=0.0
    right=0
    for rank,row in enumerate(ranked[:k],1):
        matched={i for i,ref in enumerate(references) if relevant(row,ref)}
        if matched:
            right+=1
        new=matched-found
        if new:
            found.update(new)
            gain+=1/math.log2(rank+1)
            if not first:
                first=1/rank
    ideal=sum(1/math.log2(rank+1) for rank in range(1,min(k,len(references))+1))
    return {"recall":len(found)/len(references),"precision":right/k,"mrr":first,"ndcg":min(1,gain/ideal)}


def evaluate(release,model,root,out):
    search=Search(release,model)
    try:
        rows=dicts(search.db,"""SELECT ch.id,ch.pages,ch.text,ch.sha256,ch.unit_ids,ch.section_id,
            c.document_id,c.project_ids,c.kind,c.download_url,c.document_date FROM chunks ch JOIN catalog c USING(version_id) ORDER BY ch.id""")
        payload, index_runtime = full_index(search.db,root,rows)
        vectorizer,projector,vectors,stamp=payload
        index_stats={"chunks":len(rows),"vector_dimensions":vectors.shape[1],"sha256":stamp,**index_runtime}
        originals={x["id"] for x in rows if x["id"] in search.positions}
        questions=build_questions(search.db)
        write_json(out/"retrieval-questions.json",questions)
        graph_sections={x[0] for x in search.db.execute("""SELECT DISTINCT from_id FROM edges
              WHERE predicate='SECTION_CONTAINS_EVIDENCE'""").fetchall()}
        metrics=defaultdict(list)
        excluded=0
        issue={}
        for q in questions:
            started=monotonic()
            ref=q["evidence"]
            if any(not any(relevant(row,r) for row in rows) for r in ref):
                issue[q["id"]]="anchor_missing_from_chunk_index"
                continue
            excluded+=sum(not any(row["id"] in originals and relevant(row,r) for row in rows) for r in ref)
            baseline=search.query(q["question"],q["project_filter"],60)
            eligible=np.array([i for i,row in enumerate(rows) if not q["project_filter"] or q["project_filter"] in row["project_ids"]])
            query=normalize(projector.transform(vectorizer.transform([q["question"]])))[0]
            sims=vectors[eligible]@query
            ordering=np.argsort(-sims,kind="stable")[:60]
            dense=[rows[eligible[i]] for i in ordering]
            names={"keyword":baseline["keyword"],"focused_vector":baseline["vector"],"full_lsa":dense,
                   "focused_hybrid":baseline["hybrid"]}
            joined={r["id"]:r for r in rows}
            rrf=defaultdict(float)
            for current in (baseline["keyword"],baseline["vector"],dense):
                for position,row in enumerate(current,1):
                    rrf[row["id"]]+=1/(50+position)
            names["hybrid"]=[joined[z] for z in sorted(rrf,key=lambda z:(-rrf[z],z))]
            seed_sections={row["section_id"] for row in names["hybrid"][:8]}
            names["graph_hybrid"]=sorted(names["hybrid"],key=lambda row:(
                -(rrf[row["id"]]+.003*(row["section_id"] in graph_sections)+.002*(row["section_id"] in seed_sections)),row["id"]))
            terms=set(re.findall(r"\w{4,}",q["question"].lower()))
            names["reranked_hybrid"]=sorted(names["graph_hybrid"][:40],key=lambda row:(
                -(rrf[row["id"]]+.025*len(terms & set(re.findall(r"\w{4,}",row["text"].lower())))/max(1,len(terms))),row["id"]))
            # Only use dates and report kinds explicitly written in the user query.
            dates = set(re.findall(r"\d{4}-\d{2}-\d{2}", q["question"]))
            roles = set(re.findall(r"\b(?:PAD|ISR|ICR|ICRR|PLAN|PPSD|PPAR)\b", q["question"]))
            names["metadata_reranked_hybrid"] = sorted(names["graph_hybrid"],key=lambda row:(
                -(rrf[row["id"]] + .03*((row["document_date"] or "")[:10] in dates)
                  + .009*(row["kind"] in roles)),row["id"]))
            if q["answerable"]:
                for method,ranked in names.items():
                    for k in (5,10):
                        metrics[q["split"],method,k].append(scores(ranked,ref,k))
            else:
                issue[q["id"]]="insufficiency is provisional; no abstention metric without pooled judgment"
            q["elapsed_ms"]=round((monotonic()-started)*1000,3)
        report={"sample":len(questions),"splits":dict(Counter(q["split"] for q in questions)),
                "question_families":dict(Counter(q["category"] for q in questions)),
                "focused_excluded_reference_anchors":excluded,"index":index_stats,"issues":issue,
                "independent_labels":0,"citation_integrity":dicts(search.db,"""
                   SELECT (SELECT count(*) FROM chunks) AS chunk_count,
                          (SELECT count(*) FROM chunks c ANTI JOIN catalog d USING(version_id)) AS missing_source,
                          (SELECT count(*) FROM (SELECT version_id,unnest(pages) n FROM chunks) c
                           ANTI JOIN pages p ON c.version_id=p.version_id AND c.n=p.number) AS missing_page""")[0],
                "max_rss_platform_units":resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,"metrics":[{"split":s,"method":m,"k":k,"n":len(items),
                  **{name:round(sum(row[name] for row in items)/len(items),4) for name in items[0]}}
                  for (s,m,k),items in sorted(metrics.items())],
                "median_query_ms":round(float(np.median([q["elapsed_ms"] for q in questions if "elapsed_ms" in q])),3)}
        write_json(out/"retrieval-comparison.json",report)
    finally:
        search.close()


if __name__ == "__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    for name in ("release","model","cache","output"):
        cli.add_argument(name,type=Path)
    args=cli.parse_args()
    args.cache.mkdir(parents=True,exist_ok=True)
    evaluate(args.release,args.model,args.cache,args.output)
