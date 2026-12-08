"""Keep canonical page units intact and derive bounded searchable chunks."""
import hashlib
import re

from procureiq.documents.parse import normalized


def key(*parts):
    return hashlib.sha256("\0".join(map(str, parts)).encode()).hexdigest()


def token_count(text, tokenizer):
    return len(tokenizer.encode(text, add_special_tokens=False).ids) if tokenizer else len(re.findall(r"\w+|[^\w\s]", text))


def hierarchy(version, units, tokeniser=None):
    root = {"id": key(version,"root"), "parent_id": None, "title":"Document", "level":0, "page":None}
    sections = [root]
    branch = [root]
    chunks, spans, pending = [], [], []
    count = 0

    def emit(items):
        if not items:
            return
        text = "\n\n".join(row["text"] for row in items)
        ids = [row["id"] for row in items]
        chunks.append({"id":key(version, "chunk", len(chunks)), "section_id":items[0]["section_id"],
                       "unit_ids":ids, "pages":sorted({row["page"] for row in items if row["page"] is not None}),
                       "text":text,"tokens":token_count(text,tokeniser),"sha256":key(text),
                       "kind":"table" if len(items)==1 and items[0]["kind"]=="table" else "text"})

    for position, original in enumerate(units):
        unit = {**original, "id":key(version,"unit",position), "order":position}
        if unit["kind"] in {"heading", "annex"}:
            emit(pending)
            pending, count = [], 0
            match = re.match(r"^\s*(\d+(?:\.\d+)+)\s+", unit["text"])
            level = min(4,len(match[1].split("."))) if match else int(unit.get("size",0) <= 13 and len(branch)>1)+1
            if unit["kind"] == "annex":
                level = 1
            while branch[-1]["level"] >= level:
                branch.pop()
            section = {"id":key(version,"section",position),"parent_id":branch[-1]["id"],
                       "title":normalized(unit["text"]),"level":level,"page":unit["page"]}
            branch.append(section)
            sections.append(section)
        unit["section_id"] = branch[-1]["id"]
        spans.append(unit)
        size = token_count(unit["text"],tokeniser)
        if unit["kind"] == "table" or size >= 800:
            emit(pending)
            emit([unit])
            pending, count = [], 0
            continue
        if pending and count + size > 760:
            emit(pending)
            pending, count = [],0
        pending.append(unit)
        count += size
    emit(pending)
    return sections, spans, chunks
