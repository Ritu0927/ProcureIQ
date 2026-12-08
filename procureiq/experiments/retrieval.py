"""Compare retrieval on frozen development questions, then a separate provisional test."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
import resource
from statistics import median
from time import monotonic

import numpy as np
from sklearn.preprocessing import normalize

from procureiq.documents.embedding import CorrectedEncoder
from procureiq.documents.ingest import write_json
from procureiq.documents.parse import normalized
from procureiq.documents.workbench import Search, dicts
from procureiq.experiments.semantic import LocalModel
from procureiq.feasibility.retrieval import full_index, relevant, scores

EXPANSIONS = {
    "delay": "slippage bottleneck deferred",
    "capacity": "staffing expertise implementing agency",
    "amendment": "variation change order addendum",
    "retender": "rebidding retendering replacement tender",
    "competition": "market response bidders qualification",
    "disbursement": "financial execution undisbursed",
    "planning": "procurement plan PPSD schedule",
}
STOP = set("which for the from what how report passage discuss describes and its dated does this using that about were was with compare public published".split())


def words(text):
    return [token for token in re.findall(r"[^\W_]{2,}",text.casefold()) if token not in STOP]


def expanded(text):
    return text+" "+" ".join(value for key,value in EXPANSIONS.items() if key in words(text))


def rrf(*rankings):
    weights=defaultdict(float)
    for ranked in rankings:
        for position,index in enumerate(ranked,1):
            weights[index]+=1/(45+position)
    return weights


class Retrieval:
    def __init__(self, release, e5, cache, options):
        self.search=Search(release,e5)
        self.rows=dicts(self.search.db,"""SELECT c.id,c.text,c.pages,c.sha256,c.tokens,c.section_id,c.version_id,
              d.document_id,d.project_ids,d.kind,d.download_url,d.document_date,s.title AS section_title
              FROM chunks c JOIN catalog d USING(version_id)
              LEFT JOIN sections s ON s.id=c.section_id ORDER BY c.id""")
        self.ids={row["id"]:i for i,row in enumerate(self.rows)}
        self.texts=[row["text"] for row in self.rows]
        (self.vectorizer,self.projection,self.latent,_),self.latent_time=full_index(self.search.db,cache,self.rows)
        self.tfidf=self.vectorizer.transform(self.texts)
        self.graph={row[0] for row in self.search.db.execute("""SELECT DISTINCT from_id FROM edges
            WHERE predicate='SECTION_CONTAINS_EVIDENCE'""").fetchall()}
        self.neural={}
        for name, root in (("minilm",options/"mini-index"),("full_e5",options/"e5-index")):
            met=root/"metrics.json"
            if met.exists() and json.loads(met.read_text())["complete"]:
                with np.load(root/"index.npz",allow_pickle=False) as data:
                    indices=np.array([self.ids[x] for x in data["ids"]])
                    self.neural[name]=(indices,data["vectors"])
        self.mini=LocalModel(options/"mini") if "minilm" in self.neural else None
        self.cross=LocalModel(options/"rerank",cross=True) if (options/"rerank"/"model_qint8_arm64.onnx").exists() else None
        self.corrected=None
        corrected_index=options/"corrected-focused.npz"
        if corrected_index.exists():
            with np.load(corrected_index,allow_pickle=False) as data:
                indices=np.array([self.ids[x] for x in data["ids"]])
                self.corrected=(indices,data["vectors"],CorrectedEncoder(e5))

    def lexical(self,text,versions):
        expression=" OR ".join('"'+token+'"' for token in list(dict.fromkeys(words(text)))[:45])
        if not expression:
            return []
        placeholders=",".join("?" for _ in versions)
        return [self.ids[row[0]] for row in self.search.terms.execute(
            f"""SELECT chunk_id FROM chunks WHERE chunks MATCH ? AND version_id IN ({placeholders})
                ORDER BY bm25(chunks),chunk_id LIMIT 80""",(expression,*versions))]

    @staticmethod
    def rank(indices, values):
        order=np.argsort(-values,kind="stable")[:80]
        return [int(indices[i]) for i in order if np.isfinite(values[i])]

    def query(self,text,project=None):
        eligible=np.array([i for i,row in enumerate(self.rows) if not project or project in row["project_ids"]])
        if not len(eligible):
            return {},{}
        versions=sorted({self.rows[i]["version_id"] for i in eligible})
        started_suite=monotonic()
        timings={}
        results={}

        def timed(name,call):
            start=monotonic()
            results[name]=call()
            timings[name]=round((monotonic()-start)*1000,3)

        timed("bm25",lambda:self.lexical(text,versions))
        timed("expanded_bm25",lambda:self.lexical(expanded(text),versions))
        sparse=self.vectorizer.transform([text])
        timed("tfidf",lambda:self.rank(eligible,(self.tfidf[eligible]@sparse.T).toarray().ravel()))
        timed("latent",lambda:self.rank(eligible,self.latent[eligible]@normalize(self.projection.transform(sparse))[0]))
        allowed=set(eligible.tolist())
        indexed=np.array([self.ids[x] for x in self.search.ids],dtype=int)
        valid=np.array([i in allowed for i in indexed])
        started=monotonic()
        e5_query=self.search.encoder.vectorize([text],"query")[0]
        results["focused_e5"]=self.rank(indexed[valid],self.search.vectors[valid]@e5_query)
        timings["focused_e5"]=round((monotonic()-started)*1000,3)
        for name,(indices,vectors) in self.neural.items():
            mask=np.array([i in allowed for i in indices])
            timed(name,lambda name=name,indices=indices,vectors=vectors,mask=mask:
                  self.rank(indices[mask],vectors[mask]@(self.mini.encode([text])[0] if name=="minilm" else e5_query)))
        if self.corrected:
            indices,vectors,encoder=self.corrected
            mask=np.array([i in allowed for i in indices])
            timed("focused_e5_corrected",lambda:self.rank(indices[mask],vectors[mask]@encoder.vectorize([text],"query")[0]))
            corrected_ranking=rrf(results["bm25"],results["focused_e5_corrected"])
            timed("corrected_rrf",lambda:sorted(corrected_ranking,key=lambda i:(-corrected_ranking[i],i)))
        base=rrf(results["bm25"],results["focused_e5"])
        timed("focused_rrf",lambda:sorted(base,key=lambda idx:(-base[idx],idx)))
        combined=rrf(results["expanded_bm25"],results["tfidf"],results["focused_e5"],results.get("minilm",[]))
        dates=set(re.findall(r"\d{4}-\d{2}-\d{2}",text))
        roles=set(re.findall(r"\b(?:PAD|ISR|ICR|ICRR|PLAN|PPSD|PPAR)\b",text))
        for i in list(combined):
            row=self.rows[i]
            combined[i]+=.025*((row["document_date"] or "")[:10] in dates)+.007*(row["kind"] in roles)
        timed("metadata_rrf",lambda:sorted(combined,key=lambda idx:(-combined[idx],idx)))
        timed("graph_rrf",lambda:sorted(combined,key=lambda idx:(
            -(combined[idx]+.004*(self.rows[idx]["section_id"] in self.graph)),idx)))
        parents={self.rows[idx]["section_id"] for idx in results["metadata_rrf"][:8] if self.rows[idx]["section_id"]}
        candidates=set(combined)
        candidates.update(i for i in eligible if self.rows[i]["section_id"] in parents)
        query_terms=set(words(expanded(text)))

        def hierarchy_score(i):
            row=self.rows[i]
            heading=set(words(row["section_title"] or ""))
            child=set(words(row["text"]))
            return (combined[i]+.004*(row["section_id"] in parents)
                    +.012*len(query_terms&heading)/max(1,len(query_terms))
                    +.014*len(query_terms&child)/max(1,len(query_terms)))
        timed("parent_child",lambda:sorted(candidates,key=lambda i:(-hierarchy_score(i),i)))
        if self.cross:
            top=results["metadata_rrf"][:24]
            # Tokenizer truncation is explicit. Keep metadata as a provenance-bearing search signal.
            def rerank():
                logits=self.cross.encode([(text,self.rows[i]["text"]) for i in top])
                return [i for i,_ in sorted(zip(top,logits), key=lambda pair:(-pair[1],pair[0]))]
            timed("cross_encoder",rerank)
        timings["suite_total"]=round((monotonic()-started_suite)*1000,3)
        return {method:[self.rows[i] for i in result[:80]] for method,result in results.items()},timings

    def audit(self, questions):
        focused=set(self.search.ids.tolist())
        absent=0
        no_chunk=0
        exact=0
        for q in questions:
            for ref in q["evidence"]:
                exact+=1
                found=[row for row in self.rows if relevant(row,ref)]
                absent+=bool(found) and not any(row["id"] in focused for row in found)
                no_chunk+=not found
        counts=Counter(row["section_id"] for row in self.rows)
        return {"chunks":len(self.rows),"focused_chunks":len(focused),"unique_ids":len(self.ids),
                "unknown_focused_ids":len(focused-self.ids.keys()),
                "focused_max_norm_deviation":float(np.max(abs(np.linalg.norm(self.search.vectors,axis=1)-1))),
                "latent_max_norm_deviation":float(np.max(abs(np.linalg.norm(self.latent,axis=1)-1))),
                "zero_query_tfidf":sum(self.vectorizer.transform([q["question"]]).nnz==0 for q in questions),
                "tested_anchors":exact,"missing_from_all_chunks":no_chunk,"missing_from_focused":absent,
                "median_tokens":float(median(row["tokens"] for row in self.rows)),
                "chunks_above_512":sum(row["tokens"]>512 for row in self.rows),
                "single_chunk_sections":sum(n==1 for n in counts.values()),"sections":len(counts)}


def evaluate(engine, questions):
    result=[]
    for item in questions:
        refs=item["evidence"]
        if not refs:
            continue
        rankings,timing=engine.query(item["question"],item["project_filter"])
        per_method={}
        for method,ranked in rankings.items():
            per_method[method]={str(k):scores(ranked,refs,k) for k in (5,10)}
            per_method[method]["page_hit_at_10"]=any(
                row["document_id"]==ref["document"] and ref["page"] in row["pages"]
                for row in ranked[:10] for ref in refs)
            per_method[method]["source_correctness_at_10"]=sum(
                bool(row.get("download_url")) and bool(row.get("version_id")) for row in ranked[:10])/10
            per_method[method]["elapsed_ms"]=timing[method]
            per_method[method]["top_results"]=[{"document_id":r["document_id"],"pages":r["pages"],
                "source_url":r["download_url"],"chunk_id":r["id"]} for r in ranked[:3]]
        result.append({"id":item["id"],"suite_total_ms":timing["suite_total"],"methods":per_method})
    result_summary=[]
    for method in sorted({k for item in result for k in item["methods"]}):
        records=[item["methods"][method] for item in result if method in item["methods"]]
        summary={"method":method,"n":len(records)}
        for k in ("5","10"):
            for measure in ("recall","precision","mrr","ndcg"):
                summary[f"{measure}@{k}"]=round(float(np.mean([r[k][measure] for r in records])),4)
        for measure in ("page_hit_at_10","source_correctness_at_10"):
            summary[measure]=round(float(np.mean([r[measure] for r in records])),4)
        summary["median_stage_ms"]=round(median(r["elapsed_ms"] for r in records),3)
        result_summary.append(summary)
    return {"summary":result_summary,"queries":result}


def run(release,base,root,out,final):
    engine=Retrieval(release,Path("data/models/e5"),base,root)
    try:
        prior=json.loads(Path("reports/phase5a/retrieval-questions.json").read_text())
        dev=[q for q in prior if q["split"]=="development"]
        development=evaluate(engine,dev)
        write_json(out/"development.json",development)
        best=max(development["summary"],key=lambda x:(x["recall@10"],x["ndcg@10"],-x["median_stage_ms"]))
        write_json(out/"selection-lock.json",{"selected":best["method"],
            "criterion":"development exact Recall@10 then nDCG@10 then median stage latency","tuning":"fixed configurations"})
        # Final questions are read only after the selected method is written.
        questions=json.loads(final.read_text())
        if any(not any(relevant(row,ref) for row in engine.rows) for q in questions for ref in q["evidence"]):
            raise ValueError("A final reference is absent from all chunks")
        write_json(out/"final-comparison.json",evaluate(engine,questions))
        write_json(out/"retrieval-audit.json",engine.audit(prior)|{"rss_platform_units":resource.getrusage(resource.RUSAGE_SELF).ru_maxrss})
    finally:
        engine.search.close()


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    for item in ("release","phase5a_cache","phase5b_cache","output","final_questions"):
        cli.add_argument(item,type=Path)
    a=cli.parse_args()
    run(a.release,a.phase5a_cache,a.phase5b_cache,a.output,a.final_questions)
