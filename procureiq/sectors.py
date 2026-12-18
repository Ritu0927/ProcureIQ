"""Version-conscious display and semi-join filters over project-sector assignments."""
import json
from pathlib import Path
import re

REFERENCE = json.loads(Path(__file__).with_name("sector_reference.json").read_text())
MAJOR = REFERENCE["sectors"]
CHILDREN = REFERENCE["subsectors"]
FY25_MAJOR = {"digital development", "energy and mineral resources", "social sustainability and inclusion"}


def normalize(value):
    return " ".join(re.findall(r"\w+", value.casefold().replace("&", " and ")))


CURRENT_REFERENCE = {
    (normalize(row["major_name"]), normalize(row["name"])): row
    for row in REFERENCE["current_projects_api"]["evidence"]
}


def clean(value):
    return re.sub(r"^\s*(?:FY17\s*-\s*|\(Historic\)\s*)", "", value or "", flags=re.I).strip()


def classify(major_raw, sector_raw):
    original = (major_raw or "", sector_raw or "")
    major, sector = map(clean, original)
    fy17 = any(value.lstrip().casefold().startswith("fy17 -") for value in original)
    historic = any(value.lstrip().casefold().startswith("(historic)") for value in original)
    version = "FY17" if fy17 else "Historical" if historic else "Unmarked"
    parent_key, child_key = normalize(major), normalize(sector)
    exact = {code for code, (parent, label) in CHILDREN.items()
             if normalize(MAJOR[parent]) == parent_key and normalize(label) == child_key}
    old = {} if fy17 or historic else {
        code: targets for code, (name, targets) in REFERENCE["legacy"].items()
        if normalize(name) == child_key and child_key
    }
    targets = exact | {target for entries in old.values() for target, _ in entries}
    status = "Unmapped"
    if historic:
        status = "Historical source"
    elif len(targets) == 1 and targets <= CHILDREN.keys() and all(weight == 100 for entries in old.values() for _, weight in entries):
        child = next(iter(targets))
        parent, label = CHILDREN[child]
        return {
            "sector": parent, "sector_name": MAJOR[parent], "subsector": child, "subsector_name": label,
            "version": version, "status": "FY17 reference match" if exact else "Official one-to-one remap",
            "reference_codes": sorted(targets), "legacy_reference_codes": sorted(old),
            "harmonized_parent": parent,
            "mapping_provenance": REFERENCE["taxonomy_source"] if exact else REFERENCE["crosswalk_source"],
        }
    elif targets:
        status = "Ambiguous official remap"
    elif parent_key in FY25_MAJOR:
        status = "FY25 family, subsector crosswalk unavailable"
    distinction = {
        "Historical source": ("historical", "Historical"),
        "Ambiguous official remap": ("ambiguous", "Ambiguous"),
        "FY25 family, subsector crosswalk unavailable": ("fy25", "FY25 family"),
        "Unmapped": ("unmapped", "Unmapped"),
    }
    kind, qualifier = distinction[status]
    common_parent = None
    if status == "Ambiguous official remap" and old and targets <= CHILDREN.keys():
        parents = {CHILDREN[target][0] for target in targets}
        if len(parents) == 1:
            common_parent = next(iter(parents))
    # FY25 documentation explicitly warns against inferring equivalence from
    # identical major-sector names. Source-only labels stay separate.
    native = CURRENT_REFERENCE.get((parent_key, child_key)) if kind == "fy25" else None
    evidence = REFERENCE["crosswalk_source"] if old else (
        REFERENCE["fy25_source"] if kind == "fy25" else REFERENCE["projects_metadata"])
    return {
        "sector": f"source:{kind}:{parent_key}",
        "sector_name": f"{major or 'Missing major sector'} ({qualifier})",
        "subsector": f"source:{kind}:{child_key}",
        "subsector_name": sector or "Missing subsector",
        "version": version, "status": status,
        "reference_codes": sorted(targets), "legacy_reference_codes": sorted(old),
        "harmonized_parent": common_parent, "mapping_provenance": evidence,
        "native_major_code": native["major_code"] if native else None,
        "native_subsector_code": native["code"] if native else None,
        "native_reference_url": native["url"] if native else None,
    }


def source_pairs(db):
    return db.execute("""SELECT DISTINCT major_sector_raw, sector_raw
                       FROM silver.project_sectors ORDER BY 1, 2""", []).fetchall()


def original_keys(major, child):
    return f"original:{normalize(major or '')}", f"original:{normalize(child or '')}"


def catalog(db):
    options = []
    for major, sector in source_pairs(db):
        item = classify(major, sector)
        original_sector, original_subsector = original_keys(major, sector)
        options.append({**item, "curated_version": REFERENCE["version"],
                        "major_sector_raw": major, "sector_raw": sector,
                        "source_code": None, "original_sector": original_sector,
                        "original_subsector": original_subsector})
    return options


def predicate(db, project_column, sector, subsector=None):
    """Keep the contract/notice grain. Multiple bridge matches count once."""
    if sector is None and subsector is None:
        return "TRUE", []
    if subsector and not sector:
        return "FALSE", []
    # Preserve the old query API's direct normalized source label.
    if sector and subsector is None and not (sector in MAJOR or sector.startswith(("reported:", "original:", "source:"))):
        return (f"EXISTS (SELECT 1 FROM silver.project_sectors s WHERE s.project_id={project_column} "
                "AND s.sector=?)", [sector])
    matches = {}
    for major_raw, child_raw in source_pairs(db):
        if sector.startswith("original:"):
            parent, child = original_keys(major_raw, child_raw)
        else:
            item = classify(major_raw, child_raw)
            parent, child = item["sector"], item["subsector"]
            if sector in MAJOR and subsector is None:
                parent = item["harmonized_parent"]
            if sector.startswith("reported:") and parent.startswith("source:"):
                # Keep old saved filters reproducible. New choices separate these records by provenance.
                parent = f"reported:{normalize(clean(major_raw))}"
                child = f"reported:{normalize(clean(child_raw))}"
        if sector == parent and (subsector is None or subsector == child):
            matches.setdefault(major_raw or "", set()).add(child_raw or "")
    if not matches:
        return "FALSE", []
    conditions = []
    bindings = []
    for parent, children in matches.items():
        conditions.append(f"(coalesce(s.major_sector_raw,'')=? AND "
                          f"coalesce(s.sector_raw,'') IN ({', '.join('?' for _ in children)}))")
        bindings.extend([parent, *sorted(children)])
    return (f"EXISTS (SELECT 1 FROM silver.project_sectors s WHERE s.project_id={project_column} AND "
            f"({' OR '.join(conditions)}))", bindings)
