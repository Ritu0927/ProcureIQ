"""Independent adjudication ledger over the immutable Phase 4 release."""
import csv
from datetime import datetime, timezone
import hashlib
import json
import sqlite3
from collections import Counter
from pathlib import Path

import duckdb

from procureiq.documents.workbench import dicts
from procureiq.warehouse.__main__ import safe_cell

STATUSES = ("Pending review", "Machine source-checked", "Human verified", "Partially supported",
            "Contradicted", "Incorrect attribution", "Insufficient evidence", "Rejected")


def inventory(db):
    return dicts(db, """
        SELECT o.*, u.text native_text, u.page native_page, u.version_id native_version,
               p.number IS NOT NULL page_exists, u.extraction,
               a.text previous_block, b.text following_block
        FROM observations o LEFT JOIN units u ON o.unit_id=u.id
        LEFT JOIN pages p ON p.version_id=o.version_id AND p.number=o.page
        LEFT JOIN units a ON a.version_id=u.version_id AND a."order"=u."order"-1 AND a.page=u.page
        LEFT JOIN units b ON b.version_id=u.version_id AND b."order"=u."order"+1 AND b.page=u.page
    """)


def classification(row):
    if (row["page_exists"] and row["native_version"] == row["version_id"] and
            row["native_page"] == row["page"] and row["native_text"] == row["passage"] and row["passage"]):
        return STATUSES[1], "Exact stored passage, page and version match; interpretation still requires review"
    return STATUSES[0], "Physical page or exact extraction alignment requires manual review"


def adjudicate(ledger, valid_ids, item, status, reviewer, rationale, evidence):
    if item not in valid_ids or status not in STATUSES[2:]:
        raise ValueError("Unknown item or invalid human disposition")
    if not all(field.strip() for field in (reviewer, rationale, evidence)):
        raise ValueError("Named reviewer, rationale and evidence are required")
    with sqlite3.connect(ledger) as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS decisions (
          item VARCHAR, status VARCHAR, reviewer VARCHAR, rationale VARCHAR, evidence VARCHAR, at VARCHAR
        )""")
        conn.execute("INSERT INTO decisions VALUES (?,?,?,?,?,?)",
                     (item,status,reviewer,rationale,evidence,datetime.now(timezone.utc).isoformat()))


def select_sample(rows, limit=96):
    groups = ("project_id","source_kind","procurement_stage","category","extraction_confidence","extraction")
    seen = Counter()
    remaining = sorted(rows,key=lambda r:hashlib.sha256(r["id"].encode()).hexdigest())
    result = []
    while remaining and len(result)<limit:
        row = min(remaining,key=lambda r:sum(seen[field,r.get(field)] for field in groups))
        remaining.remove(row)
        result.append(row)
        seen.update((field,row.get(field)) for field in groups)
    return result


def export_csv(path, rows):
    if not rows:
        return
    with path.open("w",encoding="utf-8",newline="") as handle:
        writer=csv.DictWriter(handle,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows({field:safe_cell(value) for field,value in row.items()} for row in rows)


def latest_decisions(ledger):
    if ledger is None or not ledger.exists():
        return {}
    with sqlite3.connect(ledger) as conn:
        conn.row_factory=sqlite3.Row
        rows=conn.execute("SELECT * FROM decisions ORDER BY rowid").fetchall()
    return {row["item"]:dict(row) for row in rows}


def run(store, out, ledger=None):
    decisions=latest_decisions(ledger)
    with duckdb.connect(str(store),read_only=True) as db:
        rows=inventory(db)
        counts=Counter(classification(row)[0] for row in rows)
        sample=[]
        for row in select_sample(rows):
            status, reason=classification(row)
            sample.append({k:row[k] for k in ("id","project_id","source_kind","procurement_stage","category",
                "evidence_scope","claim_class","page","download_url","version_id","section","extraction",
                "extraction_confidence","passage","previous_block","following_block")} |
                {"extracted_claim":f"{row['claim_class']}: candidate {row['category']}; trigger {row['trigger']}",
                 "proposed_status":status,"reason":reason,
                 **{"reviewer":decisions.get(row["id"],{}).get("reviewer",""),
                    "human_status":decisions.get(row["id"],{}).get("status",""),
                    "human_rationale":decisions.get(row["id"],{}).get("rationale","")}})
        differences=dicts(db,"""SELECT id,project_id,metric,classification,left_value,right_value,
            left_url,right_url,left_page,right_page,left_passage,right_passage,'Pending review' review_status
            FROM comparable_claim_differences
            UNION ALL SELECT id,project_id,metric,classification,left_value,right_value,left_url,right_url,
            left_page,right_page,left_table,right_table,'Pending review' FROM comparable_plan_differences""")
        export_csv(out/"independent-evidence-review.csv",sample)
        for difference in differences:
            review=decisions.get(difference["id"],{})
            difference["review_status"]=review.get("status",difference["review_status"])
            difference.update({key:review.get(key,"") for key in ("reviewer","rationale","evidence")})
        export_csv(out/"difference-review.csv",differences)
        metrics={"observations":len(rows),"statuses":dict(counts),"difference_review_rows":len(differences),
                 "sample":len(sample),"sample_projects":len({r['project_id'] for r in sample}),
                 "sample_stages":sorted({r['procurement_stage'] for r in sample}),
                 "sample_categories":len({r['category'] for r in sample}),
                 "human_dispositions":dict(Counter(review["status"] for review in decisions.values())),
                 "human_verified":sum(entry["status"]=="Human verified" for entry in decisions.values())}
        (out/"evidence-metrics.json").write_text(json.dumps(metrics,indent=2)+"\n")
        return metrics


if __name__ == "__main__":
    import argparse
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("store",type=Path)
    cli.add_argument("output",type=Path)
    cli.add_argument("--decision", nargs=5, metavar=("ID","STATUS","REVIEWER","RATIONALE","EVIDENCE"))
    cli.add_argument("--ledger",type=Path)
    args=cli.parse_args()
    if args.decision:
        if not args.ledger:
            cli.error("--ledger is required when recording a decision")
        with duckdb.connect(str(args.store),read_only=True) as db:
            ids={row[0] for row in db.execute("SELECT id FROM observations UNION SELECT id FROM differences").fetchall()}
        adjudicate(args.ledger,ids,*args.decision)
    else:
        args.output.mkdir(parents=True,exist_ok=True)
        print(run(args.store,args.output,args.ledger))
