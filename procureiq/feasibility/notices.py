"""Cache official notice-detail JSON and screen explicit package-reference corroboration."""
import argparse
from collections import Counter
from datetime import datetime
from html import unescape
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
from time import monotonic
from urllib.parse import urlencode

import duckdb

from procureiq.documents.ingest import PublicCache, write_json
from procureiq.documents.workbench import dicts
from procureiq.feasibility.evidence import export_csv

API="https://search.worldbank.org/api/procnotices"


def fetch_project(cache, project):
    data=[]
    for offset in range(0,3000,100):
        request=API+"?"+urlencode({"format":"json","rows":100,"os":offset,"project_id":project})
        metadata,blob=cache.get(request,"json")
        payload=json.loads(blob.read_text())
        rows=payload["procnotices"]
        if rows and (any(x["project_id"]!=project for x in rows) or int(payload["os"])!=offset):
            raise ValueError(f"Unexpected filter or page for {project}")
        data.extend({**x,"response_sha256":metadata["sha256"],"retrieved_at":metadata["retrieved_at"],
                     "api_url":request} for x in rows)
        if not rows or offset+len(rows)>=int(payload["total"]):
            return data
        if len(rows)<100:
            raise ValueError(f"Unsupported page size for {project}")
    raise ValueError(f"Project exceeded bounded dataset size: {project}")


def reference(value):
    cleaned=re.sub(r"[^a-z0-9]","",(value or "").casefold())
    return cleaned if len(cleaned)>=8 and any(c.isdigit() for c in cleaned) else None


def evidence_fields(raw):
    text=unescape(re.sub(r"<[^>]*>"," ",raw.get("notice_text") or ""))
    dates=[]
    for value in re.findall(r"(?:contract signature date|contract signing date|date of contract signature)\s*:?[ \t\r\n]*(\d{1,2}-[A-Za-z]{3}-\d{4}|\d{4}-\d{2}-\d{2})",text,re.I):
        try:
            stamp=datetime.strptime(value,"%d-%b-%Y") if value[0:4].find("-")!=-1 else datetime.fromisoformat(value)
            dates.append(stamp.date().isoformat())
        except ValueError:
            continue
    return {"explicit_signature_dates":sorted(set(dates)),
            "lot_marker":bool(re.search(r"\blot\s*(?:no\.?|number|#|[0-9])",text,re.I)),
            "duration_marker":bool(re.search(r"\bduration\s*:",text,re.I)),
            "completion_marker":bool(re.search(r"(actual completion|certificate of completion|final acceptance)",text,re.I)),
            "amendment_marker":bool(re.search(r"\b(?:amendment|addendum)\b",text,re.I))}


def run(root,baseline,cache_path,out):
    started=monotonic()
    projects=[row["project_id"] for row in json.loads((root/"cohort.json").read_text())]
    cache=PublicCache(cache_path)
    with ThreadPoolExecutor(max_workers=5) as pool:
        jobs={pid:pool.submit(fetch_project,cache,pid) for pid in projects}
        rows=[]
        failed={}
        for pid,job in jobs.items():
            try:
                rows.extend(job.result())
            except (ValueError,KeyError) as error:
                failed[pid]=str(error)
    unique={(r["project_id"],r["id"]):r for r in rows}
    reduced=[{k:v for k,v in r.items() if k in {"id","project_id","notice_type","notice_status","bid_reference_no",
                "noticedate","submission_date","response_sha256","retrieved_at","api_url"}}|evidence_fields(r)
             for r in unique.values()]
    write_json(cache_path/"notices-normalized.json",reduced)
    with duckdb.connect(str(baseline),read_only=True) as db:
        contracts=dicts(db,"""SELECT contract_id,project_id,reference_raw,signing_date::VARCHAR signing_date
           FROM silver.contracts WHERE project_id IN (SELECT unnest(?))""",[projects])
        sample={r[0] for r in db.execute("SELECT DISTINCT contract_id FROM resolution.manual_review").fetchall()}
        available={r[0] for r in db.execute("""SELECT notice_id FROM silver.notices
            WHERE project_id IN (SELECT unnest(?))""",[projects]).fetchall()}
        old={(a,b) for a,b in db.execute("""SELECT l.contract_id,l.notice_id
           FROM resolution.entity_links l JOIN silver.contracts c USING(contract_id)
           WHERE c.project_id IN (SELECT unnest(?)) AND l.notice_id IS NOT NULL""",[projects]).fetchall()}
    by_reference={}
    for r in reduced:
        ref=reference(r.get("bid_reference_no"))
        if ref:
            by_reference.setdefault((r["project_id"],ref),[]).append(r)
    pairs=[]
    for c in contracts:
        ref=reference(c["reference_raw"])
        if not ref:
            continue
        for n in by_reference.get((c["project_id"],ref),[]):
            numeric=n["id"].removeprefix("OP")
            uid="DS00979:"+str(int(numeric)) if numeric.isdigit() else None
            date_raw=n.get("noticedate")
            gap=None
            if date_raw and c["signing_date"]:
                try:
                    gap=(datetime.fromisoformat(c["signing_date"])-datetime.strptime(date_raw,"%d-%b-%Y")).days
                except ValueError:
                    pass
            award="award" in (n.get("notice_type") or "").lower()
            compatible=gap is not None and (abs(gap)<=90 if award else 0<=gap<=1095)
            pairs.append(c|n|{"baseline_notice_key":uid,"present_in_phase3_bulk":uid in available,
                 "passes_phase3_date_screen":compatible,"publication_to_signature_days":gap,
                 "retained_by_phase3":(c["contract_id"],uid) in old,
                 "phase3_sample_case":c["contract_id"] in sample,
                 "same_explicit_signature_date":c["signing_date"] in n["explicit_signature_dates"],
                 "public_url":"https://projects.worldbank.org/en/projects-operations/procurement-detail/"+n["id"],
                 "adjudication_status":"Explicit reference candidate; lot, phase and event chronology require review"})
    if pairs:
        # Rows can have different optional fields; use a stable union of keys.
        columns=list(dict.fromkeys(k for row in pairs for k in row))
        export_csv(out/"official-reference-link-candidates.csv",[{key:r.get(key) for key in columns} for r in pairs])
    report={"requested_projects":len(projects),"successful_projects":len(projects)-len(failed),"errors":failed,
        "notice_rows":len(reduced),"unique_notice_ids":len({r["id"] for r in reduced}),
        "with_explicit_reference":sum(bool(reference(r.get("bid_reference_no"))) for r in reduced),
        "status_counts":dict(Counter(r.get("notice_status") or "missing" for r in reduced)),
        "notice_type_counts":dict(Counter(r.get("notice_type") or "missing" for r in reduced)),
        "candidate_pairs":len(pairs),
        "machine_same_signature_date_pairs":sum(r["same_explicit_signature_date"] for r in pairs),
        "notice_body_marker_counts":{k:sum(bool(r[k]) for r in reduced) for k in
             ("explicit_signature_dates","lot_marker","duration_marker","completion_marker","amendment_marker")},"outside_phase3":sum(not row["retained_by_phase3"] for row in pairs),
        "outside_phase3_same_frame_and_date":sum(not row["retained_by_phase3"] and row["present_in_phase3_bulk"]
            and row["passes_phase3_date_screen"] for row in pairs),
        "outside_phase3_source_absent":sum(not row["retained_by_phase3"] and not row["present_in_phase3_bulk"] for row in pairs),
        "in_phase3_sample":sum(row["phase3_sample_case"] for row in pairs),"human_verified":0,
        "seconds":round(monotonic()-started,3)}
    write_json(out/"official-notice-metrics.json",report)
    print(report)


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    for key in ("root","baseline","cache","output"):
        cli.add_argument(key,type=Path)
    args=cli.parse_args()
    run(args.root,args.baseline,args.cache,args.output)
