"""Add auditable explicit-reference candidates without promoting labels."""
import argparse
from collections import Counter,defaultdict
import csv
import json
from pathlib import Path
import re

import duckdb
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer

from procureiq.documents.ingest import write_json
from procureiq.documents.workbench import dicts
from procureiq.feasibility.evidence import export_csv


def lot(text):
    return {v.casefold() for v in re.findall(r"\blot\s*(?:no\.?\s*|number\s*|#\s*)?([0-9]+[a-z]?|[ivxlc]{1,5})\b",
                                            text or "",re.I)}


def run(baseline,candidate_csv,out):
    with candidate_csv.open(newline="") as f:
        pool=[r for r in csv.DictReader(f) if r["present_in_phase3_bulk"]=="True" and
              r["passes_phase3_date_screen"]=="True"]
    index={}
    with duckdb.connect(str(baseline),read_only=True) as db:
        db.execute("""CREATE TEMP TABLE inputs AS SELECT * FROM read_csv(?,header=true,all_varchar=true)
                   WHERE present_in_phase3_bulk='True' AND passes_phase3_date_screen='True'""",[str(candidate_csv)])
        rows=dicts(db,"""SELECT i.*, c.description_raw contract_description,n.description_raw notice_description,
             c.category contract_category,n.category notice_category,c.method contract_method,n.method notice_method
             FROM inputs i JOIN silver.contracts c ON i.contract_id=c.contract_id AND i.project_id=c.project_id
             JOIN silver.notices n ON i.baseline_notice_key=n.notice_id AND i.project_id=n.project_id
             ORDER BY i.contract_id,i.baseline_notice_key""")
    if len(rows)!=len(pool):
        raise ValueError("Cross-source row count mismatch")
    texts=[r[key] or "" for r in rows for key in ("contract_description","notice_description")]
    matrix=TfidfVectorizer(analyzer="char_wb",ngram_range=(3,5),min_df=2,max_features=35000).fit_transform(texts)
    similarities=np.asarray(matrix[::2].multiply(matrix[1::2]).sum(axis=1)).ravel()
    by_contract=Counter(r["contract_id"] for r in rows)
    by_notice=Counter(r["id"] for r in rows)
    for r,similarity in zip(rows,similarities):
        left,right=lot(r["contract_description"]),lot(r["notice_description"])
        lot_agrees=bool(left&right)
        lot_conflict=bool(left and right and not left&right)
        category=bool(r["contract_category"] and r["contract_category"]==r["notice_category"])
        method=bool(r["contract_method"] and r["contract_method"]==r["notice_method"])
        absolute=abs(int(r["publication_to_signature_days"]))
        same_reference=r["reference_raw"].strip().casefold()==r["bid_reference_no"].strip().casefold()
        overlap=(.38+.18*float(similarity)+.08*category+.08*method+.07*lot_agrees+
                 .09*max(0,1-absolute/180)+.08*same_reference-.24*lot_conflict)
        direct=r["same_explicit_signature_date"]=="True"
        review="corroborated date candidate" if direct and not lot_conflict else (
            "lot conflict review" if lot_conflict else "pending independent review")
        index[(r["contract_id"],r["id"])]={
            **r,"priority_score":round(overlap,6),"description_char_cosine":round(float(similarity),6),
            "verbatim_reference_agreement":same_reference,"category_agreement":category,
            "method_agreement":method,"lot_agreement":lot_agrees,"lot_conflict":lot_conflict,
            "competing_notices":by_contract[r["contract_id"]],"competing_contracts":by_notice[r["id"]],
            "review_queue":review,"independent_label":"","reviewer":"","adjudication_evidence":""}
    candidates=list(index.values())
    missed=[r for r in candidates if r["retained_by_phase3"]!="True"]
    if len(missed)!=1993:
        raise ValueError(f"Expected 1993 frozen missed-frame candidates, got {len(missed)}")
    strata=defaultdict(list)
    for r in candidates:
        role="missed" if r["retained_by_phase3"]!="True" else "retained"
        strata[(role,r["notice_type"],r["competing_notices"]>1)].append(r)
    sample=[r for key in sorted(strata) for r in sorted(strata[key],key=lambda x:(-x["priority_score"],x["id"]))[:8]]
    export_csv(out/"linkage-candidates.csv",candidates)
    export_csv(out/"linkage-adjudication.csv",sample)
    evidence=Counter(r["notice_type"] for r in missed)
    report={"eligible_reference_candidates":len(candidates),"prior_missed":len(missed),
            "unique_contracts_missed_frame":len({r["contract_id"] for r in missed}),
            "missed_by_notice_type":dict(evidence),"missed_ambiguous_contracts":len({
              r["contract_id"] for r in missed if r["competing_notices"]>1}),
            "missed_explicit_lot_conflicts":sum(r["lot_conflict"] for r in missed),
            "independent_labels":0,"manual_rows":len(sample),
            "review_strata":[{"prior":k[0],"type":k[1],"several_candidates":k[2],"population":len(v)}
                             for k,v in sorted(strata.items())]}
    write_json(out/"linkage-metrics.json",report)
    return report


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    for item in ("baseline","candidate_csv","output"):
        cli.add_argument(item,type=Path)
    a=cli.parse_args()
    print(run(a.baseline,a.candidate_csv,a.output))
