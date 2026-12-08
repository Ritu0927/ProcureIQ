"""Local layout extraction. Document text is untrusted input and is never executed."""
from html.parser import HTMLParser
from pathlib import Path
import re
import unicodedata
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import pymupdf


VERSION = "layout-v1"
WORD = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
W = "{" + WORD + "}"


def normalized(text):
    return " ".join(unicodedata.normalize("NFC", text).split())


def kind_for(text, size, base, bbox, height):
    compact = normalized(text)
    if re.match(r"^(annex|appendix)\s+[\divxlc]", compact, re.I) and len(compact) < 150:
        return "annex"
    if re.match(r"^\s*\d+[.)]?\s+\D", text) and bbox[1] > height * .80 and size < base:
        return "footnote"
    if (size > base * 1.16 and len(compact) < 150) or (
            len(compact) < 105 and len(compact.split()) >= 2
            and compact.isupper() and not re.fullmatch(r"[\d\W]+", compact)):
        return "heading"
    return "paragraph"


def pdf(path, ocr_language=None):
    units, pages, warnings, outline = [], [], [], []
    with pymupdf.open(path, filetype="pdf") as document:
        if document.needs_pass:
            raise ValueError("Encrypted PDF")
        outline = [{"level": level, "title": title, "page": pg}
                   for level, title, pg in document.get_toc() if pg > 0]
        for page in document:
            number = page.number + 1
            text = page.get_text("text")
            scanned = len(text.strip()) < 35 and bool(page.get_images())
            text_page = None
            if scanned and ocr_language:
                try:
                    text_page = page.get_textpage_ocr(language=ocr_language, dpi=200, full=True)
                except (RuntimeError, ValueError) as error:
                    warnings.append({"page": number, "code":"ocr_unavailable_or_failed", "detail":str(error)})
            elif scanned:
                warnings.append({"page":number, "code":"scan_needs_ocr"})
            page_data = page.get_text("dict", textpage=text_page, sort=True,
                                      flags=pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES)
            blocks = [b for b in page_data["blocks"] if "lines" in b]
            sizes = sorted(span["size"] for b in blocks for line in b["lines"] for span in line["spans"]
                           if len(span["text"].strip()) > 3)
            base = sizes[len(sizes)//2] if sizes else 10
            page_units = []
            for block in blocks:
                lines = ["".join(span["text"] for span in line["spans"]) for line in block["lines"]]
                raw = "\n".join(lines)
                if not raw.strip():
                    continue
                size = max((sp["size"] for line in block["lines"] for sp in line["spans"]), default=base)
                box = list(block["bbox"])
                page_units.append({"page":number, "bbox":box, "text":raw,
                                   "kind":kind_for(raw,size,base,box,page.rect.height),
                                   "size":round(size,2), "extraction":"ocr" if text_page else "native"})
            if not page_units:
                warnings.append({"page":number,"code":"no_extractable_text"})
            if page_units and len(page.get_drawings()) >= 5 and text_page is None:
                try:
                    for table in page.find_tables().tables:
                        cells = table.extract()
                        if len(cells) < 2 or table.col_count < 2 or not any(sum(bool(c) for c in row) > 1 for row in cells):
                            continue
                        rendered = "\n".join(" | ".join(c or "" for c in row) for row in cells)
                        page_units.append({"page":number,"bbox":list(table.bbox),"text":rendered,
                                           "kind":"table","cells":cells,"extraction":"native_table"})
                except Exception as error:
                    warnings.append({"page":number,"code":"table_extraction_failed","detail":str(error)})
            units.extend(sorted(page_units, key=lambda b: (b["bbox"][1], b["bbox"][0], b["kind"])))
            pages.append({"number":number,"width":page.rect.width,"height":page.rect.height,
                          "scanned":scanned,"ocr":text_page is not None,"units":len(page_units)})
    return units, pages, outline, warnings


def docx(path):
    with ZipFile(path) as archive:
        entry = archive.getinfo("word/document.xml")
        if entry.file_size > 20_000_000:
            raise ValueError("Word XML exceeds the local parsing limit")
        data = archive.read(entry)
    if b"<!DOCTYPE" in data.upper() or b"<!ENTITY" in data.upper():
        raise ValueError("Unsupported XML declaration in Word file")
    body = ET.fromstring(data).find(W + "body")
    if body is None:
        raise ValueError("Word document has no body")
    units = []
    for child in body:
        text = "\n".join("".join(node.text or "" for node in para.iter(W + "t"))
                         for para in child.iter(W + "p"))
        if not text.strip():
            continue
        if child.tag == W + "tbl":
            cells = [[" ".join(node.text or "" for node in cell.iter(W + "t"))
                      for cell in row.findall(W + "tc")] for row in child.findall(W + "tr")]
            units.append({"page":None,"bbox":None,"text":text,"kind":"table","cells":cells,"extraction":"docx"})
        else:
            style = child.find(f"{W}pPr/{W}pStyle")
            style_name = style.get(W+"val","") if style is not None else ""
            units.append({"page":None,"bbox":None,"text":text,"kind":"heading" if "heading" in style_name.lower()
                          else "paragraph","extraction":"docx"})
    return units, [], [], []


class Article(HTMLParser):
    EXCLUDED = {"script", "style", "iframe", "svg", "noscript", "template", "nav"}
    BLOCKS = {"h1", "h2", "h3", "h4", "h5", "p", "li", "caption", "blockquote"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.units, self.buffer = [], []
        self.block = None
        self.suppressed = []

    def handle_starttag(self, tag, attrs):
        if tag in self.EXCLUDED:
            self.suppressed.append(tag)
        if not self.suppressed and tag in self.BLOCKS:
            self.flush()
            self.block = tag

    def handle_endtag(self, tag):
        if self.suppressed:
            if self.suppressed[-1] == tag:
                self.suppressed.pop()
        elif tag == self.block:
            self.flush()

    def handle_data(self, data):
        if self.block and not self.suppressed:
            self.buffer.append(data)

    def flush(self):
        text = "".join(self.buffer)
        if text.strip():
            self.units.append({"page":None,"bbox":None,"text":text,
                               "kind":"heading" if self.block.startswith("h") else "paragraph",
                               "extraction":"html"})
        self.block = None
        self.buffer = []


def parse_artifact(path, ocr_language=None):
    with path.open("rb") as handle:
        prefix = handle.read(1024).lstrip()
    if prefix.startswith(b"%PDF-"):
        return "pdf", pdf(path, ocr_language)
    if prefix.startswith(b"PK"):
        return "docx", docx(path)
    if prefix.lower().startswith((b"<html", b"<!doctype html")):
        parser = Article()
        parser.feed(path.read_text(encoding="utf-8", errors="strict"))
        parser.flush()
        return "html", (parser.units, [], [], [])
    raise ValueError("Unrecognized format or legacy binary Word file")


def parse_catalog(root, ocr_language=None):
    from concurrent.futures import ProcessPoolExecutor
    import json
    from time import monotonic

    from procureiq.documents.ingest import hash_file, write_json

    start = monotonic()
    output = root / "parsed"
    output.mkdir(exist_ok=True)
    catalog = json.loads((root / "catalog.json").read_text())
    hashes = sorted({row["sha256"] for row in catalog if row.get("sha256")})
    tasks = [(root, output, digest, ocr_language) for digest in hashes]
    with ProcessPoolExecutor(max_workers=4) as pool:
        records = list(pool.map(parse_one, tasks))
    metrics = {"seconds":round(monotonic()-start,3), "artifacts":len(hashes),
               "cached":sum(item["cached"] for item in records),
               "version":VERSION, "ocr_language":ocr_language}
    write_json(root / "parse-metrics.json", metrics)
    write_json(root / "parse-index.json", records)
    print(metrics)


def parse_one(task):
    import json

    from procureiq.documents.ingest import hash_file, write_json

    root, output, digest, ocr = task
    filename = f"{digest}-{VERSION}-{ocr or 'native'}.json"
    path = output / filename
    artifact = root / "blobs" / digest
    if hash_file(artifact) != digest:
        raise ValueError(f"Original file verification failed: {digest}")
    cached = path.exists()
    if cached:
        parsed = json.loads(path.read_text())
    else:
        try:
            fmt, (units, pages, outline, warnings) = parse_artifact(artifact, ocr)
            status = "failed" if not units else ("partial" if any(
                warning["code"] in {"no_extractable_text","scan_needs_ocr","ocr_unavailable_or_failed","table_extraction_failed"}
                for warning in warnings) else "success")
            parsed = {"format":fmt,"units":units,"pages":pages,"outline":outline,
                      "warnings":warnings,"status":status}
        except Exception as error:
            parsed = {"format":None,"units":[],"pages":[],"outline":[],"status":"failed",
                      "warnings":[{"code":"parse_failed","detail":str(error)}]}
        write_json(path, parsed)
    return {"sha256":digest,"file":filename,"cached":cached,"status":parsed["status"]}


if __name__ == "__main__":
    import argparse
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("--ocr-language")
    args = cli.parse_args()
    parse_catalog(args.root, args.ocr_language)
