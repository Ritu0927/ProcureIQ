"""Generate the local portfolio demo from entirely fictional inputs."""
import argparse
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import shutil
import sqlite3
from tempfile import TemporaryDirectory

import duckdb
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "data/demo"
RELEASE = "synthetic-v1"
KNOWN = "2024-08-01T00:00:00Z"
PUBLISHED = "2024-07-25"
PROJECTS = (
    ("P900001", "Harborview Water Renewal", "coast", "watershed"),
    ("P900002", "Northbank Transit Access", "inland", "transport"),
    ("P900003", "Meadowridge School Access", "inland", "education"),
)
PASSAGES = (
    ("site-review", "ISR", "Harborview Site Review",
     "The Harborview team reported a procurement delay while confirming utility locations. The tender schedule was revised to include a field survey before issuing the works package."),
    ("closeout", "ICR", "Harborview Closeout Note",
     "The Harborview closeout team recorded that the works package was issued after site utility verification. The team recommended assigning an owner to site readiness before the next tender."),
    ("planning", "GUIDANCE", "Example Works Planning Note",
     "Before publishing a works tender, confirm utility clearance, review market capacity, and assign an owner to the approval timetable. Record the evidence supporting each readiness decision."),
)


def insert(db, table, **values):
    columns = ", ".join(f'"{key}"' for key in values)
    bindings = ", ".join("?" for _ in values)
    db.execute(f"INSERT INTO {table} ({columns}) VALUES ({bindings})", list(values.values()))


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2) + "\n")


def seed_warehouse(db):
    # Equal weights are illustrative fixture settings.
    db.execute("INSERT INTO audit.quality_config VALUES (365, 0.01, 0.25, 0.25, 0.25, 0.25)")
    for source in ("projects", "awards", "notices"):
        page = ROOT / "web/public/demo/records.md"
        insert(db, "bronze.sources", source_id=source, dataset=source, retrieval_at=KNOWN,
               source_url="/demo/records.md", sha256=sha256(page.read_bytes()).hexdigest())
    for index, (project, name, region, sector) in enumerate(PROJECTS, 1):
        country = "fictional-coast" if region == "coast" else "fictional-inland"
        insert(db, "silver.projects", project_id=project, project_name=name, region=region,
               country_key=country, country_raw="Fictional region", status="active",
               reported_closing_date="2027-12-31", record_update_date="2024-07-31",
               known_at=KNOWN, source_id="projects", source_row=index)
        insert(db, "silver.project_sectors", project_id=project, sector=sector, major_sector_raw=sector, sector_raw=sector, source_id="projects")
        signing_year = 2021 + index
        for j, amount in enumerate((450000, 720000, 960000), 1):
            contract = f"DS00005:{900000 + index * 10 + j}"
            notice = f"DEMO-NOTICE-{index}-{j}"
            description = ("Survey field access", "Renew public infrastructure", "Review handover plans")[j-1]
            category = ("consulting", "works", "non-consulting")[j-1]
            method = ("request for proposals", "request for bids", "request for quotations")[j-1]
            common = dict(contract_id=contract, project_id=project, region=region, country_key=country,
                          category=category, method=method, currency="USD", signing_date=f"{signing_year}-07-{20+j}",
                          eligible_reported_amount_usd=amount * index,
                          allocation_status="eligible", known_at=KNOWN, source_id="awards", source_row=index*10+j)
            insert(db, "silver.contracts", **common, description_raw=description, contract_versions=1)
            insert(db, "gold.current_contracts", **common, signing_year=signing_year, snapshot_date="2024-08-01",
                   overall_information_reliability=0.9)
            insert(db, "silver.notices", notice_id=notice, project_id=project,
                   description_raw=description + " notice", notice_type="request",
                   source_publication_date=f"{signing_year}-06-{20+j}", deadline=f"{signing_year}-07-{10+j}",
                   notice_url="/demo/records.md", known_at=KNOWN, source_id="notices", source_row=index*10+j)
            insert(db, "graph.edges", edge_id=f"{contract}-project", from_type="contract",
                   from_id=contract, predicate="PART_OF_PROJECT", to_type="project", to_id=project,
                   source_id="awards", source_row=index*10+j, event_date=f"{signing_year}-07-{20+j}", known_at=KNOWN)
            if j==1:
                insert(db, "quality.issues", entity_type="contract", entity_id=contract,
                       rule_id="missing_description", dimension="completeness", source_id="awards",
                       source_row=index*10+j, recommendation="Review the fictional source record.")
        insert(db, "quality.information_reliability", entity_type="project", entity_id=project,
               completeness=0.9, overall_information_reliability=0.9)
    db.execute("""INSERT INTO gold.project_procurement_profiles (project_id, eligible_reported_amount_usd)
                    SELECT project_id, sum(eligible_reported_amount_usd) FROM gold.current_contracts GROUP BY 1""")
    insert(db, "gold.data_quality_monitoring", entity_type="contract", entities=9, mean_information_reliability=0.9)
    insert(db, "quality.risk_input_availability", input="Verified package dependencies",
           availability_state="not covered", follow_up="Request an approved delivery schedule.")
    db.execute("""INSERT INTO gold.contract_award_benchmarks
                (signing_year,category,currency,signed_contract_count,eligible_amount_count,median_usd,
                first_signature,last_signature,all_years,all_regions,all_countries,all_methods,all_categories)
                SELECT signing_year,category,currency,count(*),count(eligible_reported_amount_usd),
                median(eligible_reported_amount_usd),min(signing_date),max(signing_date),0,1,1,1,0
                FROM gold.current_contracts GROUP BY 1,2,3""")


def seed_documents(db):
    project = PROJECTS[0][0]
    insert(db, "projects", project_id=project, project_name=PROJECTS[0][1], country="Fictional region",
           region="coast", project_known_at=KNOWN)
    for key, kind, title, passage in PASSAGES:
        url = f"/demo/{key}.md"
        digest = sha256((ROOT / "web/public" / url.removeprefix("/")).read_bytes()).hexdigest()
        projects = [] if kind=="GUIDANCE" else [project]
        insert(db, "catalog", document_id=f"DEMO-{key}", version_id=key, kind=kind, title=title,
               project_ids=projects, page_count=1, publication_date=PUBLISHED,
               retrieved_at=KNOWN, download_url=url, source_url=url, sha256=digest, parse_status="success")
        insert(db, "sections", id=f"{key}-section", version_id=key, title=title, page=1)
        insert(db, "units", id=f"{key}-unit", version_id=key, section_id=f"{key}-section",
               page=1, kind="paragraph", text=passage)
        insert(db, "chunks", id=f"{key}-chunk", version_id=key, section_id=f"{key}-section",
               unit_ids=[f"{key}-unit"], text=passage)
        if projects:
            insert(db, "project_documents", project_id=project, document_id=f"DEMO-{key}",
                   version_id=key, source_url=url, known_at=KNOWN)
            category = "implementation_bottleneck" if kind=="ISR" else "lesson"
            insert(db, "observations", id=f"{key}-observation", version_id=key, unit_id=f"{key}-unit",
                   project_id=project, document_id=f"DEMO-{key}", page=1, category=category,
                   publication_date=PUBLISHED, report_date=PUBLISHED, known_at=KNOWN, source_kind=kind,
                   source_url=url, download_url=url, passage=passage, claim_class="reported_observation",
                   procurement_stage="planning", verification_status="synthetic_candidate")
            insert(db, "edges", id=f"{key}-evidence", from_type="unit", from_id=f"{key}-unit",
                   to_type="observation", to_id=f"{key}-observation", predicate="EVIDENCE_SUPPORTS_OBSERVATION",
                   unit_id=f"{key}-unit", version_id=key, known_at=KNOWN, source_url=url)
            insert(db, "edges", id=f"{key}-project", from_type="project", from_id=project,
                   to_type="document", to_id=f"DEMO-{key}", predicate="PROJECT_HAS_DOCUMENT",
                   version_id=key, known_at=KNOWN, publication_date=PUBLISHED,
                   source_url=url, verification_status="synthetic_fixture")
            insert(db, "claims", id=f"{key}-claim", project_id=project, version_id=key,
                   unit_id=f"{key}-unit", page=1, report_date=PUBLISHED, known_at=KNOWN,
                   metric="readiness", value="survey pending" if kind=="ISR" else "survey confirmed",
                   source_kind=kind, download_url=url, passage=passage)
    insert(db, "differences", id=sha256(b"demo-readiness-comparison").hexdigest(), project_id=project, metric="readiness",
           classification="reporting_scope_candidate", left_id="site-review-claim",
           right_id="closeout-claim", source_table="claims", known_at=KNOWN)


def build(root, model_path=None):
    warehouse = root / f"data/warehouse/releases/{RELEASE}"
    documents = root / f"data/documents/releases/{RELEASE}"
    warehouse.mkdir(parents=True)
    documents.mkdir(parents=True)
    for folder, filename, schema, seed in (
        (warehouse, "procureiq.duckdb", "warehouse", seed_warehouse),
        (documents, "documents.duckdb", "documents", seed_documents),
    ):
        with closing(duckdb.connect(str(folder / filename))) as db:
            db.execute((ROOT / "demo" / f"{schema}.sql").read_text())
            seed(db)
    with closing(sqlite3.connect(documents / "keywords.sqlite")) as index, index:
        index.execute("CREATE VIRTUAL TABLE chunks USING fts5(chunk_id UNINDEXED, version_id UNINDEXED, text, tokenize='unicode61')")
        index.executemany("INSERT INTO chunks VALUES (?,?,?)", [(f"{k}-chunk", k, p) for k, _, _, p in PASSAGES])
    if model_path:
        from procureiq.documents.embedding import CorrectedEncoder
        model = root / "data/models/e5"
        model.mkdir(parents=True)
        for filename in ("model.onnx", "tokenizer.json"):
            shutil.copyfile(model_path / filename, model / filename)
        ids = np.asarray([f"{key}-chunk" for key, _, _, _ in PASSAGES])
        vectors = CorrectedEncoder(model).vectorize([p for _, _, _, p in PASSAGES], "passage")
        index_path = root / "data/phase5b/corrected-focused.npz"
        index_path.parent.mkdir(parents=True)
        np.savez_compressed(index_path, ids=ids, vectors=vectors)
        np.savez_compressed(documents / "vectors.npz", ids=ids, vectors=vectors)
    write_json(root / "reports/phase3-metrics.json", {"release_id": RELEASE})
    write_json(root / "reports/phase4/phase4-metrics.json", {"release_id": RELEASE})
    write_json(root / "reports/phase7/consistency-review.json", [])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--e5-assets", type=Path, help="Optional hash-verified upstream model directory")
    args = parser.parse_args()
    if TARGET.exists():
        parser.error(f"{TARGET.relative_to(ROOT)} already exists. Move the generated directory aside before rebuilding.")
    TARGET.parent.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=TARGET.parent) as temporary:
        staging = Path(temporary) / "snapshot"
        build(staging, args.e5_assets)
        staging.rename(TARGET)
    print(f"Synthetic demo created at {TARGET.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
