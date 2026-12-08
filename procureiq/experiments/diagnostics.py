"""Diagnose exact-anchor rank, zero vectors, and page/identifier alignment."""
import json
from collections import Counter
from pathlib import Path

import numpy as np
from sklearn.preprocessing import normalize

from procureiq.documents.ingest import write_json
from procureiq.documents.parse import normalized
from procureiq.documents.workbench import dicts
from procureiq.experiments.retrieval import Retrieval
from procureiq.feasibility.retrieval import relevant


def run(release, out):
    engine=Retrieval(release,Path("data/models/e5"),Path("data/phase5a"),Path("data/phase5b"))
    try:
        prior=json.loads(Path("reports/phase5a/retrieval-questions.json").read_text())
        lookups={}
        for row in dicts(engine.search.db,"""SELECT c.document_id,u.page,u.text
             FROM units u JOIN catalog c USING(version_id) WHERE u.page IS NOT NULL"""):
            lookups.setdefault((row["document_id"],row["page"]),[]).append(normalized(row["text"]).casefold())
        page_mismatch=0
        version_mismatch=0
        filter_mismatch=0
        prefix_delta=Counter()
        latent_ranks=[]
        zero=np.where(np.linalg.norm(engine.latent,axis=1)<1e-8)[0]
        tokenizer=engine.search.encoder.tokenizer
        for q in prior:
            sentence=q["question"]
            for role in ("query","passage"):
                separated=tokenizer.encode(role+": ",add_special_tokens=False).ids+tokenizer.encode(sentence,add_special_tokens=False).ids
                merged=tokenizer.encode(role+": "+sentence,add_special_tokens=False).ids
                prefix_delta[role]+=separated!=merged
            eligible=[i for i,row in enumerate(engine.rows) if not q["project_filter"] or q["project_filter"] in row["project_ids"]]
            ids=np.asarray(eligible,dtype=int)
            query=normalize(engine.projection.transform(engine.vectorizer.transform([sentence])))[0]
            rank=np.argsort(-(engine.latent[ids]@query),kind="stable")
            by_id={int(ids[pos]):j for j,pos in enumerate(rank,1)}
            for ref in q["evidence"]:
                anchor=normalized(ref["anchor"]).casefold()
                page_mismatch+=not any(anchor in unit for unit in lookups.get((ref["document"],ref["page"]),[]))
                targets=[i for i,row in enumerate(engine.rows) if relevant(row,ref)]
                version_mismatch+=not any(engine.rows[i]["version_id"]==ref.get("version_id") for i in targets)
                valid=[by_id[i] for i in targets if i in by_id]
                filter_mismatch+=not valid
                if q["split"]=="held_out" and valid:
                    latent_ranks.append(min(valid))
        zero_anchors=0
        for q in prior:
            for ref in q["evidence"]:
                zero_anchors+=any(relevant(engine.rows[i],ref) for i in zero)
        result={"storage_page_unit_mismatches":page_mismatch,"reference_version_mismatches":version_mismatch,
                "project_filter_removed_all_reference_chunks":filter_mismatch,"prefix_tokenization_differences":dict(prefix_delta),
                "zero_latent_chunk_vectors":len(zero),"anchors_in_any_zero_latent_chunk":zero_anchors,
                "prior_held_out_anchor_count":len(latent_ranks),"prior_held_out_latent_best_rank_min":min(latent_ranks),
                "prior_held_out_latent_best_rank_median":float(np.median(latent_ranks)),
                "prior_held_out_latent_anchors_top10":sum(rank<=10 for rank in latent_ranks)}
        write_json(out,result)
        print(result)
    finally:
        engine.search.close()


if __name__=="__main__":
    import sys
    run(Path(sys.argv[1]),Path(sys.argv[2]))
