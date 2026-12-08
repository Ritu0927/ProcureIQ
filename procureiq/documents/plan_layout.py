"""Repair plan table reading order using native text clipped to detected cell boxes."""
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
from time import monotonic

import pymupdf

from procureiq.documents.ingest import hash_file, write_json


def repair(args):
    root, record, max_pages = args
    version = f"plan-clipped-v2-{max_pages}"
    path = root/"parsed"/record["file"]
    if version in path.stem:
        return record,0,True
    target = path.with_stem(path.stem+"-"+version)
    if target.exists():
        return {**record,"file":target.name},0,True
    parsed = json.loads(path.read_text())
    groups = {}
    for unit in parsed["units"]:
        if unit["kind"] == "table":
            groups.setdefault(unit["page"],[]).append(unit)
    if parsed["format"] != "pdf" or not groups:
        return record,0,False
    artifact = root/"blobs"/record["sha256"]
    if hash_file(artifact) != record["sha256"]:
        raise ValueError("Unexpected PDF digest")
    amended = 0
    with pymupdf.open(artifact,filetype="pdf") as book:
        for page_no, units in list(groups.items())[:max_pages]:
            page = book[page_no-1]
            layer = page.get_textpage()
            try:
                tables = page.find_tables().tables
                for unit in units:
                    match = next((table for table in tables if list(table.bbox)==unit["bbox"]),None)
                    if not match:
                        continue
                    cells = [[page.get_textbox(pymupdf.Rect(cell),textpage=layer)
                              if cell else None for cell in row.cells] for row in match.rows]
                    unit["original_cells"] = unit["cells"]
                    unit["cells"] = cells
                    unit["original_text"] = unit["text"]
                    unit["text"] = "\n".join(" | ".join(value or "" for value in row) for row in cells)
                    unit["extraction"] = "native_table_cell_clip"
                    amended += 1
            except Exception as error:
                parsed["warnings"].append({"page":page_no,"code":"plan_clip_failed","detail":str(error)})
                parsed["status"] = "partial"
    write_json(target,parsed)
    return {**record,"file":target.name,"status":parsed["status"]},amended,False


def run(root, input_index, output_index, document_ids, max_pages):
    start=monotonic()
    index=json.loads(input_index.read_text())
    plans={doc["sha256"] for doc in json.loads((root/"catalog.json").read_text())
           if doc["kind"]=="PLAN" and doc.get("sha256") and doc["document_id"] in document_ids}
    with ProcessPoolExecutor(max_workers=4) as pool:
        results={item["sha256"]:(item,count,cached) for item,count,cached in pool.map(
            repair,[(root,record,max_pages) for record in index if record["sha256"] in plans])}
    write_json(output_index,[results.get(record["sha256"],(record,))[0] for record in index])
    metrics={"seconds":round(monotonic()-start,3),"tables_reflowed":sum(x[1] for x in results.values()),
             "cached_docs":sum(x[2] for x in results.values())}
    write_json(root/"plan-layout-metrics.json",metrics)
    print(metrics)


if __name__ == "__main__":
    import argparse
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root",type=Path)
    cli.add_argument("--input-index",type=Path)
    cli.add_argument("--output-index",type=Path)
    cli.add_argument("--document-id",action="append",default=[])
    cli.add_argument("--max-pages",type=int,default=2)
    args=cli.parse_args()
    defaults=args.root/"parse-index.json"
    run(args.root,args.input_index or defaults,args.output_index or defaults,
        args.document_id or ["WDS:31942870","WDS:33760756"],args.max_pages)
