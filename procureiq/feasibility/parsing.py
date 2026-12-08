"""Compare native and layout parsers on frozen public pages, with OCR triage."""
import argparse
import io
import json
from pathlib import Path
from time import monotonic

import numpy as np
import pymupdf
from PIL import Image, ImageDraw

from procureiq.documents.ingest import write_json
from procureiq.documents.parse import normalized

SAMPLE=[
    ("WDS:19552377",36,"long technical report","Loan Agreement"),
    ("WDS:34393530",16,"evaluation ratings table","Moderately Satisfactory"),
    ("WDS:27105720",1,"procurement plan table and bilingual layout","PROCUREMENT PLAN"),
    ("WDS:24119472",52,"annex and columns","Operational Risk Assessment Framework"),
    ("WDS:40067350",9,"footnote and narrative layout","Procurement-related implementation delays"),
    ("WDS:33609385",61,"design and risk narrative","procurement risk analysis"),
    ("WDS:34347810",28,"financial comparison table","Disbursement"),
]


CELL_REFERENCES = {
    ("WDS:34393530",16):("Satisfactory","Moderately Satisfactory"),
    ("WDS:27105720",1):("Contract Description","Plan vs Actual"),
    ("WDS:34347810",28):("48.88M","69.96 million"),
}


def cell_hits(cells, refs):
    return {ref:any(normalized(ref).casefold() in normalized(str(cell)).casefold() for cell in cells)
            for ref in refs}


def triage(root, out):
    manifest={d["sha256"]:d for d in json.loads((root/"catalog.json").read_text()) if d.get("sha256")}
    reviewed={}
    saved=out/"ocr-page-triage.json"
    if saved.exists():
        reviewed={(r["document_id"],r["page"]):{k:r[k] for k in ("visual_review","review_method") if k in r}
                  for r in json.loads(saved.read_text())}
    rows=[]
    montage=Image.new("RGB",(960,4*185),"white")
    draw=ImageDraw.Draw(montage)
    for rec in json.loads((root/"release-parse-index.json").read_text()):
        parsed=json.loads((root/"parsed"/rec["file"]).read_text())
        failures=[w["page"] for w in parsed["warnings"] if w["code"]=="rapidocr_failed"]
        if not failures:
            continue
        with pymupdf.open(root/"blobs"/rec["sha256"],filetype="pdf") as source:
            for page in failures:
                p=source[page-1]
                pixel=p.get_pixmap(dpi=45,colorspace=pymupdf.csGRAY)
                values=np.frombuffer(pixel.samples,dtype=np.uint8)
                image=Image.frombytes("L",(pixel.width,pixel.height),pixel.samples).convert("RGB")
                image.thumbnail((145,155))
                i=len(rows)
                if i<24:
                    x,y=(i%6)*160,(i//6)*185
                    montage.paste(image,(x,y+20))
                    draw.text((x+5,y+4),str(i+1),fill="black")
                d=manifest[rec["sha256"]]
                marks=float(np.mean(values<210))
                rows.append({"index":i+1,"document_id":d["document_id"],"page":page,"url":f"{d['download_url']}#page={page}",
                    "language":d["language"],"dark_fraction":round(marks,6),
                    "native_characters":len(p.get_text().strip()),"image_count":len(p.get_images()),
                    "screening_flag":"low_ink_review" if marks<.005 else "visible_marks_review",
                    "raster_sha256":__import__("hashlib").sha256(pixel.samples).hexdigest(),
                    **reviewed.get((d["document_id"],page),{})})
    montage.save(out/"ocr-contact-sheet.png")
    write_json(out/"ocr-page-triage.json",rows)
    return rows


def benchmark(root, models, out):
    from docling.datamodel.accelerator_options import AcceleratorDevice, AcceleratorOptions
    from docling.datamodel.base_models import DocumentStream, InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions
    from docling.document_converter import DocumentConverter, PdfFormatOption
    from procureiq.documents.parse import pdf
    from tempfile import TemporaryDirectory

    catalog={d["document_id"]:d for d in json.loads((root/"catalog.json").read_text())}
    failures=triage(root,out)
    selected=SAMPLE+[(failures[0]["document_id"],failures[0]["page"],"OCR-no-text sample","")]
    results=[]
    opts=PdfPipelineOptions(artifacts_path=models.resolve(),do_ocr=False,do_table_structure=True,
                           accelerator_options=AcceleratorOptions(num_threads=2,device=AcceleratorDevice.CPU))
    converter=DocumentConverter(format_options={InputFormat.PDF:PdfFormatOption(pipeline_options=opts)})
    for uid,page,case,anchor in selected:
        source=catalog[uid]
        with pymupdf.open(root/"blobs"/source["sha256"],filetype="pdf") as original,pymupdf.open() as one:
            one.insert_pdf(original,from_page=page-1,to_page=page-1)
            data=one.tobytes()
        record={"document_id":uid,"physical_page":page,"case":case,"anchor":anchor,
                "url":f"{source['download_url']}#page={page}"}
        refs=CELL_REFERENCES.get((uid,page),())
        with TemporaryDirectory() as d:
            filename=Path(d)/"one.pdf"
            filename.write_bytes(data)
            now=monotonic()
            units,_,_,warnings=pdf(filename)
            native=" ".join(u["text"] for u in units)
            record["pymupdf"]={"seconds":round(monotonic()-now,3),"chars":len(native),
               "tables":sum(u["kind"]=="table" for u in units),"page_preserved":bool(units) and all(u["page"]==1 for u in units),
               "reference_cell_tokens":cell_hits([c for u in units for row in u.get("cells",[]) for c in row if c],refs),
               "anchor_found":bool(anchor) and normalized(anchor).casefold() in normalized(native).casefold()}
        now=monotonic()
        try:
            converted=converter.convert(DocumentStream(name=f"{uid.replace(':','-')}-{page}.pdf",stream=io.BytesIO(data)))
            doc=converted.document
            markdown=doc.export_to_markdown()
            provenance=[ref.page_no for item,_ in doc.iterate_items() for ref in getattr(item,"prov",[])]
            record["docling"]={"seconds":round(monotonic()-now,3),"chars":len(markdown),"tables":len(doc.tables),
               "page_preserved":bool(provenance) and all(number==1 for number in provenance),
               "reference_cell_tokens":cell_hits([c.text for t in doc.tables for c in t.data.table_cells],refs),
               "anchor_found":bool(anchor) and normalized(anchor).casefold() in normalized(markdown).casefold()}
        except Exception as error:
            record["docling"]={"seconds":round(monotonic()-now,3),"error":str(error)[:500]}
        results.append(record)
        write_json(out/"parser-benchmark.json",results)
    return results


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    for name in ("root","models","output"):
        cli.add_argument(name,type=Path)
    args=cli.parse_args()
    benchmark(args.root,args.models,args.output)
