"""Collect publicly disclosed documents and immutable version observations."""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from threading import Lock
from time import monotonic, sleep
from urllib.parse import urlencode, urlsplit

import duckdb

REGISTRY = json.loads(Path(__file__).with_name("sources.json").read_text())
PUBLIC_HOSTS = {
    "search.worldbank.org", "documents.worldbank.org", "documents1.worldbank.org",
    "thedocs.worldbank.org", "pubdocs.worldbank.org", "www.worldbank.org",
    "ieg.worldbankgroup.org", "openknowledge.worldbank.org",
}


def utc():
    return datetime.now(timezone.utc).isoformat()


def hash_file(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def write_json(path, data):
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2, default=str) + "\n")
    temp.replace(path)


def version_id(source_id, digest):
    return f"{source_id}@{digest}"


def allowed(url):
    suffix = urlsplit(url)
    return suffix.scheme == "https" and suffix.hostname in PUBLIC_HOSTS and not suffix.username


class PublicCache:
    def __init__(self, root, refresh=False):
        self.root = root
        self.refresh = refresh
        self.lock = Lock()
        self.next_call = 0
        for name in ("http", "blobs", "history"):
            (root / name).mkdir(parents=True, exist_ok=True)

    def log(self, **fields):
        with self.lock, (self.root / "fetch-log.jsonl").open("a") as handle:
            handle.write(json.dumps({"at": utc(), **fields}) + "\n")

    def get(self, url, kind):
        if not allowed(url):
            raise ValueError(f"Unexpected public source URL: {url}")
        key = hashlib.sha256(url.encode()).hexdigest()
        pointer = self.root / "http" / (key + ".json")
        previous = json.loads(pointer.read_text()) if pointer.exists() else None
        if previous and not self.refresh:
            artifact = self.root / "blobs" / previous["sha256"]
            if hash_file(artifact) != previous["sha256"]:
                raise ValueError(f"Cached checksum mismatch: {url}")
            return previous, artifact
        with TemporaryDirectory(dir=self.root) as tmp:
            temp = Path(tmp) / "payload"
            active_url = url
            for _ in range(6):
                with self.lock:
                    sleep(max(0, self.next_call - monotonic()))
                    self.next_call = monotonic() + .15
                transfer = subprocess.run(
                    ["curl", "-sS", "--retry", "2", "--retry-max-time", "45", "--max-time", "45",
                     "--proto", "=https", "--max-filesize", "60000000", "--output", str(temp),
                     "--write-out", "%{json}", active_url], capture_output=True, text=True)
                if transfer.returncode:
                    raise ValueError(f"Download failed: {transfer.stderr.strip()}")
                report = json.loads(transfer.stdout)
                status = report["response_code"]
                if status in (301, 302, 303, 307, 308):
                    active_url = report["redirect_url"]
                    if not allowed(active_url):
                        raise ValueError(f"Redirect endpoint outside registry: {active_url}")
                    continue
                if status != 200 or not temp.stat().st_size:
                    raise ValueError(f"HTTP {status} or empty payload: {active_url}")
                break
            else:
                raise ValueError(f"Too many redirects: {url}")
            if temp.stat().st_size != report["size_download"]:
                raise ValueError("Incomplete transfer")
            if kind == "json":
                json.loads(temp.read_text())
            else:
                with temp.open("rb") as handle:
                    prefix = handle.read(1024).lstrip()
                if not (prefix.startswith((b"%PDF-", b"PK", b"\xd0\xcf")) or
                        prefix.lower().startswith((b"<html", b"<!doctype html"))):
                    raise ValueError("Unexpected public document file signature")
            digest = hash_file(temp)
            artifact = self.root / "blobs" / digest
            with self.lock:
                if artifact.exists():
                    if hash_file(artifact) != digest:
                        raise ValueError(f"Corrupt blob {digest}")
                else:
                    temp.rename(artifact)
            meta = {"url": url, "resolved_url": active_url, "sha256": digest,
                    "bytes": artifact.stat().st_size, "retrieved_at": utc(),
                    "content_type": report["content_type"]}
            if previous:
                if previous["sha256"] == digest:
                    return previous, artifact
                write_json(self.root / "history" / f"{key}-{previous['sha256']}.json", previous)
            write_json(pointer, meta)
        return meta, artifact


def cohort(db_path):
    with duckdb.connect(str(db_path), read_only=True) as db:
        result = db.execute("""
          WITH candidates AS (
            SELECT p.project_id, p.project_name, p.country_raw AS country, p.status, p.region,
              p.event_date AS board_date, p.reported_closing_date AS closing_date, count(*) AS works_contracts,
              CASE WHEN p.status='Active' THEN 'ongoing'
                   WHEN year(p.reported_closing_date) <= 2023 THEN 'closed_through_2023'
                   WHEN year(p.reported_closing_date) = 2024 THEN 'closed_2024'
                   ELSE 'closed_2025_2026' END AS stratum
            FROM silver.projects p JOIN bronze.projects b ON p.source_id=b.source_id AND p.source_row=b.source_row
            JOIN silver.contracts c ON p.project_id=c.project_id AND c.category='works'
            WHERE p.region='europe and central asia' AND b."Lending Instrument"='Investment Project Financing'
              AND p.status IN ('Active','Closed') AND p.reported_closing_date IS NOT NULL
            GROUP BY ALL
          ), ranks AS (
            SELECT *, row_number() over (PARTITION BY stratum,country ORDER BY works_contracts DESC,project_id) country_rank
            FROM candidates
          )
          SELECT *, row_number() over (PARTITION BY stratum ORDER BY country_rank,works_contracts DESC,project_id) AS stratum_rank
          FROM ranks QUALIFY stratum_rank <= 6 ORDER BY stratum,stratum_rank
        """)
        keys = [x[0] for x in result.description]
        return [dict(zip(keys, row)) for row in result.fetchall()]


def project_ids(value):
    if isinstance(value, str):
        return sorted(set(re.findall(r"\bP\d{6}\b", value.upper())))
    if isinstance(value, (dict, list)):
        return project_ids(json.dumps(value))
    return []


def metadata_kind(raw):
    value = raw.get("docty", "")
    title = raw.get("display_title", "")
    if re.search(r"\bproject procurement strategy for development\b", title, re.I) and value not in (
        "Project Appraisal Document", "Operational Procurement Guidance and Form"
    ):
        return "PPSD"
    if re.search(r"\bproject performance assessment report\b", title, re.I):
        return "PPAR"
    return REGISTRY["types"].get(value)


def discover(cache, project):
    records = {}
    for offset in range(0, 1500, 100):
        query = urlencode({"format":"json","rows":100,"os":offset,"projectid":project,
                           "fl":REGISTRY["fields"]})
        access, path = cache.get(REGISTRY["wds_endpoint"] + "?" + query, "json")
        page = json.loads(path.read_text())
        if "total" not in page:
            raise ValueError(f"Unexpected WDS schema for {project}")
        docs = page.get("documents") or {}
        if not isinstance(docs, dict):
            raise ValueError("Unexpected WDS documents envelope")
        for item in docs.values():
            if project in project_ids(item.get("projectid")) and item.get("id"):
                records[item["id"]] = {**item, "metadata_query": access["url"],
                                       "metadata_retrieved_at": access["retrieved_at"]}
        if offset + 100 >= int(page["total"]):
            return list(records.values()), int(page["total"]), False
    return list(records.values()), int(page["total"]), True


def sample(records):
    grouped = defaultdict(list)
    for raw in records:
        kind = metadata_kind(raw)
        url = (raw.get("pdfurl") or "").replace("http://", "https://", 1)
        if kind and url and allowed(url):
            grouped[kind].append(raw)
    result = []
    for kind, items in sorted(grouped.items()):
        english = [x for x in items if x.get("lang") == "English"]
        primary = sorted(english or items, key=lambda x: (x.get("docdt") or "", x["id"]))
        take = [primary[0]] if kind == "PAD" else [primary[-1]]
        if kind in {"ISR", "PLAN"} and len(primary) > 1:
            take.insert(0, primary[0])
        result.extend((kind, raw) for raw in take)
    return result


def prepare(cache, projects, workers):
    discovered = {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        jobs = {p["project_id"]: pool.submit(discover, cache, p["project_id"]) for p in projects}
        for project, job in jobs.items():
            try:
                discovered[project] = job.result()
            except Exception as error:
                cache.log(event="metadata_failed", project_id=project, error=str(error))
                discovered[project] = ([], None, True)
    catalog = {}
    for project in projects:
        pid = project["project_id"]
        records, total, truncated = discovered[pid]
        picked = sample(records)
        project.update({"wds_total":total, "explicit_project_records":len(records), "discovery_incomplete":truncated,
                        "available_types":dict(Counter(metadata_kind(raw) for raw in records if metadata_kind(raw))),
                        "selected_types":dict(Counter(kind for kind, _ in picked)),
                        "selection_reason":"ECA IPF, observed works awards, closing/status and country-diversified stratum"})
        for kind, raw in picked:
            uid = "WDS:" + str(raw["id"])
            catalog[uid] = {"document_id":uid, "kind":kind, "title":raw.get("display_title"), "raw_type":raw.get("docty"),
                            "project_ids":project_ids(raw.get("projectid")), "publication_date":raw.get("disclosure_date"),
                            "document_date":raw.get("docdt"), "language":raw.get("lang"), "report_number":raw.get("repnb"),
                            "source_url":str(raw.get("url") or raw["pdfurl"]).replace("http://","https://",1),
                            "download_url":raw["pdfurl"].replace("http://","https://",1), "metadata":raw}
    for item in REGISTRY["additional"]:
        uid = item["id"]
        catalog[uid] = {"document_id":uid, "kind":item["kind"], "title":item["title"], "project_ids":item.get("project_ids", []),
                        "publication_date":item.get("publication_date"),
                        "source_url":item["source"], "download_url":item["download"], "language":item.get("language", "English"),
                        "edition":item.get("edition"), "metadata":item}
    return list(catalog.values())


def download_one(cache, item):
    try:
        access, _ = cache.get(item["download_url"], "document")
        return {**item, **access, "version_id":version_id(item["document_id"], access["sha256"]),
                "ingestion_status":"downloaded"}
    except Exception as error:
        cache.log(event="document_failed", document_id=item["document_id"], url=item["download_url"], error=str(error))
        return {**item, "ingestion_status":"failed", "ingestion_error":str(error)}


def run(db, root, refresh=False, workers=6):
    cache = PublicCache(root, refresh)
    start = monotonic()
    projects = cohort(db)
    items = prepare(cache, projects, workers)
    write_json(root / "cohort.json", projects)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        rows = list(pool.map(lambda item: download_one(cache, item), items))
    old = root / "catalog.json"
    if old.exists():
        history = {row["version_id"]: row for row in json.loads(old.read_text()) if row.get("version_id")}
        current = {row.get("version_id") for row in rows}
        rows.extend(row for key, row in sorted(history.items()) if key not in current)
    write_json(root / "catalog.json", rows)
    result = {"projects":len(projects), "documents":dict(Counter(row["ingestion_status"] for row in rows)),
              "seconds":round(monotonic()-start,3)}
    write_json(root / "ingestion-metrics.json", result)
    print(result)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("warehouse", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--refresh", action="store_true")
    args = cli.parse_args()
    run(args.warehouse, args.output, args.refresh)
