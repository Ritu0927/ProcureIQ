"""Scoped BM25 and corrected E5 retrieval over the frozen document release."""
from contextlib import closing
import re
import sqlite3

import duckdb
import faiss
import numpy as np

from procureiq.documents.embedding import CORRECTED_VERSION, CorrectedEncoder
from procureiq.documents.workbench import dicts
from procureiq.experiments.retrieval import rrf, words

POLICY_KINDS = ("POLICY", "GUIDANCE", "SPD", "FRAMEWORK")
HISTORICAL_KINDS = ("PAD", "ISR", "ICR", "ICRR", "PPAR", "PLAN", "PPSD", "IEG_THEMATIC")
GENERIC = set("procurement project records public data report evidence tell about explain information contract document".split())


def keywords(text):
    return [term for term in dict.fromkeys(words(text)) if term not in GENERIC][:32]


class Retriever:
    def __init__(self, release, model, index):
        self.release = release
        if index is None:
            self.encoder = None
            self.positions = {}
            self.version = "sqlite-fts5-bm25"
            return
        self.encoder = CorrectedEncoder(model)
        with np.load(index, allow_pickle=False) as data:
            self.ids = data["ids"].tolist()
            self.vectors = np.ascontiguousarray(data["vectors"], dtype="float32")
        if (len(set(self.ids)) != len(self.ids) or self.vectors.shape != (len(self.ids), 384)
                or not np.isfinite(self.vectors).all()
                or not np.allclose(np.linalg.norm(self.vectors, axis=1), 1, atol=1e-5)):
            raise ValueError("Invalid normalized E5 index")
        with np.load(release / "vectors.npz", allow_pickle=False) as frozen:
            if set(frozen["ids"].tolist()) != set(self.ids):
                raise ValueError("Corrected index does not match the frozen focus set")
        self.positions = {key: i for i, key in enumerate(self.ids)}
        self.version = CORRECTED_VERSION

    def retrieve(self, request, *, policy=False, configuration="fusion"):
        if configuration not in {"fusion", "bm25", "focused_e5"}:
            raise ValueError("Unknown retrieval configuration")
        tokens = keywords(request.question)
        if not tokens:
            return []
        kinds = POLICY_KINDS if policy else HISTORICAL_KINDS
        version = request.workspace.document_version if request.workspace and request.workspace.kind=="document" else None
        with duckdb.connect(str(self.release / "documents.duckdb"), read_only=True) as db:
            rows = dicts(db, """SELECT ch.id,ch.unit_ids,ch.version_id,ch.section_id
                FROM chunks ch JOIN catalog c USING(version_id)
                WHERE ((? IS NULL AND c.kind IN (SELECT unnest(?))) OR c.version_id=?)
                AND (? IS NULL OR list_contains(c.project_ids,?))
                AND try_cast(c.retrieved_at AS TIMESTAMPTZ)<=?
                AND (c.publication_date IS NULL OR try_cast(c.publication_date AS TIMESTAMPTZ)<=?)
                ORDER BY ch.id""", [version,list(kinds),version,None if policy else request.project_id,
                None if policy else request.project_id, request.as_of, request.as_of])
            by_id = {r["id"]: r for r in rows}
            if not rows:
                return []
            versions = sorted({r["version_id"] for r in rows})
            with closing(sqlite3.connect(f"{(self.release / 'keywords.sqlite').resolve().as_uri()}?mode=ro",
                                 uri=True)) as catalog:
                slots = ",".join("?" for _ in versions)
                query = " OR ".join(f'"{term}"' for term in tokens)
                lexical = [item[0] for item in catalog.execute(
                    f"SELECT chunk_id FROM chunks WHERE chunks MATCH ? AND version_id IN ({slots}) "
                    "ORDER BY bm25(chunks),chunk_id LIMIT 36", [query, *versions])]

            focus = [key for key in by_id if key in self.positions]
            dense = []
            if focus and configuration != "bm25":
                index = faiss.IndexFlatIP(384)
                index.add(self.vectors[[self.positions[key] for key in focus]])
                query = np.ascontiguousarray(self.encoder.vectorize([request.question],"query"),dtype="float32")
                _, neighbors = index.search(query, min(36, len(focus)))
                dense = [focus[int(i)] for i in neighbors[0] if i >= 0]
            if configuration == "fusion":
                weights = rrf(lexical, dense)
                top = sorted(weights, key=lambda key: (-weights[key],key))[:24]
            else:
                top = (lexical if configuration == "bm25" else dense)[:24]
            unit_ids = sorted({unit for key in top for unit in by_id[key]["unit_ids"]})
            if not unit_ids:
                return []
            units = dicts(db, """SELECT id,text,version_id FROM units
                WHERE id IN (SELECT unnest(?)) ORDER BY id""", [unit_ids])
            units_by_id = {unit["id"]: unit for unit in units}
            candidates = []
            selected = set()
            for key in top:
                matching = [units_by_id[uid] for uid in by_id[key]["unit_ids"]
                            if uid in units_by_id and units_by_id[uid]["version_id"]==by_id[key]["version_id"]]
                ranked = sorted(matching,key=lambda u:(
                    -len(set(tokens)&set(re.findall(r"\w+",u["text"].casefold()))),u["id"]))
                for unit in ranked:
                    if unit["id"] in selected:
                        continue
                    hits = set(tokens)&set(re.findall(r"\w+",unit["text"].casefold()))
                    if not hits:
                        continue
                    selected.add(unit["id"])
                    candidates.append(unit["id"])
                    break
                if len(candidates)>=request.limit:
                    break
            return candidates
