"""Audit public identifier/date signals without changing the Phase 3 labels."""
import argparse
from collections import Counter
from pathlib import Path

import duckdb

from procureiq.documents.ingest import hash_file, write_json
from procureiq.documents.workbench import dicts
from procureiq.feasibility.evidence import export_csv


def audit(baseline,out):
    with duckdb.connect(str(baseline),read_only=True) as db:
        rows=dicts(db,"""WITH sampled AS (
             SELECT DISTINCT contract_id FROM resolution.manual_review
           )
           SELECT c.contract_id,c.project_id,c.reference_raw,n.notice_id,n.notice_url,
             n.description_raw,n.notice_type,n.source_publication_date::VARCHAR publication_date,
             c.signing_date::VARCHAR signing_date,
             l.notice_id IS NOT NULL retained_by_phase3,
             'Same project and literal reference token in notice description' AS methodology,
             'Pending review' AS independent_status
           FROM sampled s JOIN silver.contracts c USING(contract_id)
           JOIN silver.notices n ON n.project_id=c.project_id
           LEFT JOIN resolution.entity_links l ON l.contract_id=c.contract_id AND l.notice_id=n.notice_id
           WHERE regexp_full_match(trim(c.reference_raw),'[A-Za-z0-9][A-Za-z0-9/_.-]{7,100}')
             AND list_contains(regexp_extract_all(lower(n.description_raw),'[a-z0-9/_.-]+'),
                               lower(trim(c.reference_raw)))
           ORDER BY c.contract_id,n.notice_id""")
        reviews=dicts(db,"""SELECT *, 'Pending review' AS phase5a_reference_status,
           NULL::VARCHAR AS independently_chosen_notice_or_no_link, NULL::VARCHAR AS package_or_lot,
           NULL::VARCHAR AS supporting_public_source, NULL::VARCHAR AS reviewer
           FROM resolution.manual_review ORDER BY contract_id,candidate_rank,notice_id""")
        stats={"baseline":dict(db.execute("SELECT match_status,count(*) FROM resolution.contract_coverage GROUP BY 1").fetchall()),
               "inverted_deadlines":db.execute("SELECT count(*) FROM silver.notices WHERE deadline<source_publication_date").fetchone()[0],
               "ambiguous_finance_cohort":db.execute("SELECT count(*) FROM silver.contracts WHERE allocation_status='unequal_reported_shares'").fetchone()[0],
               "review_contracts":len({r["contract_id"] for r in reviews}),"review_rows":len(reviews),
               "expanded_exact_reference_pairs":len(rows),
               "outside_retained_candidates":sum(not r["retained_by_phase3"] for r in rows),
               "verified_new_matches":0,"original_review_sha256":hash_file(Path("reports/manual-match-review.csv"))}
        export_csv(out/"contract-linkage-independent-review.csv",reviews)
        export_csv(out/"expanded-reference-candidates.csv",rows)
        write_json(out/"linkage-audit.json",stats)
        return stats


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("baseline",type=Path)
    cli.add_argument("output",type=Path)
    args=cli.parse_args()
    print(audit(args.baseline,args.output))
