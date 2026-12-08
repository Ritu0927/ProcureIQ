"""Overlay repaired cells for a nominated pilot sample without overwriting extracted artifacts."""
import argparse
import json
from pathlib import Path

from procureiq.documents.ingest import write_json

# Layout comparison deliberately limited to two plans in the audited run.
SAMPLE = {"WDS:31942870","WDS:33760756"}


def merge(root, ocr_index, plan_index, destination, document_ids):
    documents = json.loads((root/"catalog.json").read_text())
    hashes = {d["sha256"] for d in documents if d["document_id"] in document_ids and d.get("sha256")}
    ocr = json.loads(ocr_index.read_text())
    repaired = {r["sha256"]:r["file"] for r in json.loads(plan_index.read_text()) if r["sha256"] in hashes}
    units = 0
    for row in ocr:
        if row["sha256"] not in repaired:
            continue
        original = json.loads((root/"parsed"/row["file"]).read_text())
        candidate = json.loads((root/"parsed"/repaired[row["sha256"]]).read_text())
        replacements = {(x["page"],tuple(x["bbox"])):x for x in candidate["units"]
                        if x["extraction"]=="native_table_cell_clip"}
        if not replacements:
            continue
        original["units"] = [replacements.get((x["page"],tuple(x["bbox"] or [])),x)
                             if x["kind"]=="table" else x for x in original["units"]]
        name = row["file"].removesuffix(".json")+"-with-plan-clip.json"
        write_json(root/"parsed"/name,original)
        row["file"] = name
        units += len(replacements)
    write_json(destination,ocr)
    print(f"Overlaid {units} repaired table units")


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root",type=Path)
    cli.add_argument("ocr_index",type=Path)
    cli.add_argument("plan_index",type=Path)
    cli.add_argument("output_index",type=Path)
    cli.add_argument("--document-id",action="append",default=[])
    args=cli.parse_args()
    merge(args.root,args.ocr_index,args.plan_index,args.output_index,set(args.document_id) or SAMPLE)
