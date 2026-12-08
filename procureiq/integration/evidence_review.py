"""Build a bounded human-review package from existing attributed findings."""
import csv
import json
from pathlib import Path

import duckdb

from procureiq.warehouse.__main__ import safe_cell


def run(root):
    documents=json.loads((root/"reports/phase4/phase4-metrics.json").read_text())["release_id"]
    demos=json.loads((root/"reports/phase7/demonstrations.json").read_text())
    comparisons=json.loads((root/"reports/phase7/consistency-review.json").read_text())
    sets=[( "reported risks",demos[key]["documented_risks"],3)
          for key in ("detective_P146970","detective_P163592","detective_P093775")]
    sets.extend(( "investigation",demos[key]["supporting_evidence"],3)
          for key in ("detective_P146970","detective_P163592","detective_P093775"))
    # Each archived discrepancy retains both sides under its original pair ID.
    sets.extend([("comparison",comparisons[:6],6),("prevention",demos["prevention"]["proposed_actions"],4),
        ("policy",demos["policy_versions"]["supporting_evidence"],4),
        ("development impact",demos["impact"]["supporting_evidence"],1)])
    rows=[]
    with duckdb.connect(str(root/"data/documents/releases"/documents/"documents.duckdb"),read_only=True) as db:
        lessons=db.execute("""SELECT o.id,o.unit_id,o.category,o.project_id,o.evidence_scope,o.verification_status,
                       c.kind,c.document_id,c.version_id,u.page,u.text,c.download_url
             FROM observations o JOIN units u ON u.id=o.unit_id JOIN catalog c ON c.version_id=u.version_id
             WHERE o.category='lesson' AND u.page IS NOT NULL
             QUALIFY row_number() over(partition by o.project_id ORDER BY o.id)=1
             ORDER BY o.project_id LIMIT 4""").fetchall()
        for item in lessons:
            uid,ref,category,project,scope,status,kind,doc,version,page,text,url=item
            rows.append(dict(category="historical lesson",claim_id=uid,claim=category,unit_id=ref,project=project,
                   attribution_scope=scope,verification=status,pair_id="",document_type=kind,document_id=doc,
                   version=version,page=page,passage=text,URL=f"{url}#page={page}"))
        seen=set()
        for kind,items,limit in sets:
            included=0
            for finding in items:
                passport=finding["evidence"]
                if passport["evidence_type"]!="document" or not passport["source_url"] or finding["claim_id"] in seen:
                    continue
                raw=db.execute("""SELECT c.kind,u.text FROM catalog c JOIN units u USING(version_id)
                    WHERE u.id=? AND c.version_id=?""",[passport["record_reference"],passport["document_version"]]).fetchone()
                if not raw or passport["original_passage"] not in raw[1]:
                    continue
                rows.append(dict(category=kind,claim_id=finding["claim_id"],claim=finding["text"],
                    unit_id=passport["record_reference"],project=passport["project_id"],document_type=raw[0],
                    document_id=passport["document_id"],version=passport["document_version"],page=passport["page"],
                    attribution_scope=passport["attribution_scope"],verification=passport["verification_status"],
                    passage=raw[1],URL=passport["source_url"],pair_id=finding["values"].get("id","") if kind=="comparison" else ""))
                seen.add(finding["claim_id"])
                included+=1
                if included>=limit:
                    break
        for row in rows:
            neighbors=db.execute("""SELECT u.text FROM units u JOIN units t ON u.version_id=t.version_id AND u.page IS NOT DISTINCT FROM t.page
                WHERE t.id=? AND u."order" BETWEEN t."order"-1 AND t."order"+1 AND u.id<>t.id ORDER BY u."order" """,
                [row["unit_id"]]).fetchall()
            row["surrounding_context"]="\n".join(n[0][:650] for n in neighbors)
            for field in ("correct","partially_supported","incorrect","insufficient_evidence",
                          "incorrect_attribution","not_applicable","reviewer_comments"):
                row[field]=""
    with (root/"reports/phase9b/independent-evidence-review.csv").open("w",newline="") as file:
        writer=csv.DictWriter(file,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows({k:safe_cell(v) for k,v in row.items()} for row in rows)
    return len(rows)


if __name__=="__main__":
    print(run(Path.cwd()))
