"""Recover scan-marked PDF pages with the installed, local RapidOCR model."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from importlib.metadata import version
import json
from pathlib import Path
from time import monotonic

import numpy as np
import pymupdf

from procureiq.documents.ingest import hash_file, write_json

ENGINE = None


def initialize():
    global ENGINE
    from rapidocr import RapidOCR
    ENGINE = RapidOCR(params={"EngineConfig.onnxruntime.intra_op_num_threads":2,
                              "EngineConfig.onnxruntime.inter_op_num_threads":1})


def augment(task):
    root, record = task
    path = root/"parsed"/record["file"]
    data = json.loads(path.read_text())
    scan_pages = [page for page in data["pages"] if page["scanned"] and not page["ocr"]]
    if data["format"] != "pdf" or not scan_pages:
        return record,0,0
    output = path.with_stem(path.stem + "-rapidocr-" + version("rapidocr"))
    if output.exists():
        cached = json.loads(output.read_text())
        return {**record,"file":output.name,"status":cached["status"]},0,0
    artifact = root/"blobs"/record["sha256"]
    if hash_file(artifact) != record["sha256"]:
        raise ValueError("PDF checksum mismatch")
    success,failed = 0,0
    with pymupdf.open(artifact,filetype="pdf") as doc:
        for p in scan_pages:
            number = p["number"]
            try:
                picture = doc[number-1].get_pixmap(dpi=150, alpha=False)
                pixels = np.frombuffer(picture.samples,dtype=np.uint8).reshape(picture.height,picture.width,3)
                result = ENGINE(np.ascontiguousarray(pixels[:,:,::-1]),use_cls=False)
                if not result.txts:
                    raise ValueError("No OCR text")
                for box, text, score in zip(result.boxes,result.txts,result.scores):
                    x,y = box[:,0],box[:,1]
                    bounds = [float(x.min()*p["width"]/picture.width),float(y.min()*p["height"]/picture.height),
                              float(x.max()*p["width"]/picture.width),float(y.max()*p["height"]/picture.height)]
                    data["units"].append({"page":number,"bbox":bounds,"text":text,"kind":"paragraph",
                                            "extraction":"rapidocr","ocr_confidence":float(score)})
                p["units"] += len(result.txts)
                p["ocr"] = True
                data["warnings"] = [w for w in data["warnings"] if not (w.get("page")==number and
                      w["code"] in {"no_extractable_text","scan_needs_ocr","vision_ocr_failed"})]
                success += 1
            except Exception as error:
                data["warnings"].append({"page":number,"code":"rapidocr_failed","detail":str(error)[:500]})
                failed += 1
    data["units"].sort(key=lambda row:(row["page"],row["bbox"][1],row["bbox"][0]))
    data["status"] = "partial" if data["warnings"] else "success"
    write_json(output,data)
    return {**record,"file":output.name,"status":data["status"]},success,failed


def run(root, input_index, output_index):
    start = monotonic()
    index = json.loads(input_index.read_text())
    with ProcessPoolExecutor(max_workers=2,initializer=initialize) as pool:
        result = list(pool.map(augment,[(root,record) for record in index]))
    write_json(output_index,[item for item,_,_ in result])
    metrics={"seconds":round(monotonic()-start,3),"pages_added":sum(x[1] for x in result),
             "pages_failed":sum(x[2] for x in result),"model_package":version("rapidocr")}
    write_json(root/"ocr-metrics.json",metrics)
    print(metrics)


if __name__ == "__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root",type=Path)
    cli.add_argument("--input-index",type=Path)
    cli.add_argument("--output-index",type=Path)
    args=cli.parse_args()
    default=args.root/"parse-index.json"
    run(args.root,args.input_index or default,args.output_index or default)
