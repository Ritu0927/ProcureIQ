"""Read-only selected retrieval route with separate full-corpus discovery results."""
import argparse
import json
from pathlib import Path

import numpy as np

from procureiq.documents.embedding import CorrectedEncoder
from procureiq.experiments.retrieval import words
from procureiq.documents.workbench import Search, dicts


def search(release, model, question, project, limit=10, corrected_index=None):
    if not question.strip() or not 1<=limit<=40:
        raise ValueError("Supply a question and a result limit from 1 to 40")
    engine=Search(release,model)
    try:
        rows=dicts(engine.db,"""SELECT ch.id,ch.pages,ch.text,ch.version_id,c.document_id,c.download_url
              FROM chunks ch JOIN catalog c USING(version_id)
              WHERE (? IS NULL OR list_contains(c.project_ids,?))""",[project,project])
        positions_by_id, vectors, encoder = engine.positions, engine.vectors, engine.encoder
        route = "development-selected legacy focused E5"
        if corrected_index is not None:
            with np.load(corrected_index, allow_pickle=False) as artifact:
                ids, vectors = artifact["ids"].tolist(), artifact["vectors"]
            if set(ids) != set(engine.positions) or len(ids) != len(engine.positions):
                raise ValueError("Corrected index does not match the focused corpus")
            if vectors.shape != engine.vectors.shape or not np.isfinite(vectors).all():
                raise ValueError("Invalid corrected vectors")
            positions_by_id = {key: i for i, key in enumerate(ids)}
            encoder = CorrectedEncoder(model)
            route = "corrected focused E5 challenger"

        by_id = {row["id"]: row for row in rows}
        versions = sorted({row["version_id"] for row in rows})
        expression = " OR ".join(f'"{term}"' for term in list(dict.fromkeys(words(question)))[:45])
        lexical = []
        if versions and expression:
            slots = ",".join("?" for _ in versions)
            hits = engine.terms.execute(
                f"SELECT chunk_id FROM chunks WHERE chunks MATCH ? AND version_id IN ({slots}) "
                "ORDER BY bm25(chunks),chunk_id LIMIT ?", (expression,*versions,limit))
            lexical = [by_id[key] for key, in hits]

        indexed = [(positions_by_id[row["id"]],row) for row in rows if row["id"] in positions_by_id]
        results = []
        if indexed:
            positions = np.array([item[0] for item in indexed])
            query = encoder.vectorize([question],"query")[0]
            cosine = vectors[positions] @ query
            ranking = np.argsort(-cosine,kind="stable")[:limit]
            results = [indexed[i][1] | {"cosine":float(cosine[i])} for i in ranking]
        return {"status":"candidate evidence" if results or lexical else "no results",
                "route":route,"results":results,"keyword_results":lexical,
                "validation":"Scores rank source chunks. Interpretive support requires review."}
    finally:
        engine.close()


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("release",type=Path)
    cli.add_argument("model",type=Path)
    cli.add_argument("question")
    cli.add_argument("--project")
    cli.add_argument("--corrected-index",type=Path)
    a=cli.parse_args()
    print(json.dumps(search(a.release,a.model,a.question,a.project,corrected_index=a.corrected_index),ensure_ascii=False,indent=2))
