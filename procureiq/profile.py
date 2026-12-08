"""Profile a checksummed World Bank snapshot without changing source grain."""
import argparse
from collections import Counter, defaultdict
import csv
from datetime import date, datetime
import hashlib
import json
from pathlib import Path
import re
import unicodedata

import openpyxl

KEYS = {
    "awards": [("WB Contract Number",), ("WB Contract Number", "Supplier ID"),
               ("Project ID", "Borrower Contract Reference Number"), ("Project ID",)],
    "major_awards": [("Contract Number",), ("Contract Number", "Supplier"),
                     ("Project ID", "Borrower Contract Reference Number"), ("Project ID",)],
    "notices": [("ID",), ("URL",), ("Project ID",)],
    "World Bank Projects": [("Project ID",)],
    "Themes": [("Project ID",), ("Project ID", "Level 1", "Level 2", "Level 3")],
    "Sectors": [("Project ID",), ("Project ID", "Major Sector", "Sector")],
    "GEO Locations": [("Project ID",), ("GEO Loc ID",), ("Project ID", "GEO Loc ID")],
    "Financers": [("Project",), ("Project", "Financer ID", "Currency")],
}
DATES = {
    "awards": ("As of Date", "Contract Signing Date"),
    "major_awards": ("As of Date", "Contract Signing Date"),
    "notices": ("Publication Date", "Deadline Date"),
    "World Bank Projects": ("Public Disclosure Date", "Board Approval Date",
                            "Loan Effective Date", "Project Closing Date", "Last Update Date"),
}


def clean(value):
    return "" if value is None else str(value).strip()


def normalize_project(value):
    return clean(value).upper()


def title_key(value):
    return " ".join(re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", clean(value)).casefold()))


def parse_date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    value = clean(value)
    try:
        return datetime.fromisoformat(value).date()
    except ValueError:
        try:
            return datetime.strptime(value, "%m/%d/%Y").date()
        except ValueError:
            return None


def coverage(left, right):
    matched = left.keys() & right.keys()
    count = sum(left[key] for key in matched)
    denominator = left.total()
    return {"nonblank_source_rows": denominator, "matched_rows": count,
            "unmatched_rows": denominator - count,
            "matched_pct_of_nonblank": round(100 * count / denominator, 4) if denominator else None,
            "distinct_source_ids": len(left), "distinct_matched_ids": len(matched),
            "matched_rows_with_nonunique_target": sum(left[key] for key in matched if right[key] > 1),
            "inner_join_pairs": sum(left[key] * right[key] for key in matched)}


def key_stats(counter, rows):
    return {"missing_key_rows": rows - counter.total(), "distinct_complete_keys": len(counter),
            "duplicated_keys": sum(count > 1 for count in counter.values()),
            "rows_with_duplicated_key": sum(count for count in counter.values() if count > 1),
            "excess_rows": counter.total() - len(counter),
            "max_rows_per_key": max(counter.values(), default=0)}


def scan(name, headers, records, observe, api_fields=None):
    headers = [clean(value) for value in headers]
    if not all(headers) or len(set(headers)) != len(headers):
        raise ValueError(f"{name}: invalid headers")
    indices = {header: index for index, header in enumerate(headers)}
    key_positions = {key: [indices[field] for field in key] for key in KEYS[name]}
    counters = {key: Counter() for key in key_positions}
    date_positions = {field: indices[field] for field in DATES.get(name, ())}
    dates = {field: Counter() for field in date_positions}
    invalid = Counter()
    missing = Counter()
    types = [set() for _ in headers]
    rows = 0
    for row in records:
        if len(row) != len(headers):
            raise ValueError(f"{name}: malformed record {rows + 1}: {len(row)} fields")
        values = [clean(value) for value in row]
        if not any(values):
            continue
        rows += 1
        for index, (raw, value) in enumerate(zip(row, values)):
            if value:
                types[index].add(type(raw).__name__)
            else:
                missing[index] += 1
        for key, positions in key_positions.items():
            values_for_key = tuple(normalize_project(values[index])
                                   if headers[index] in {"Project ID", "Project"} else values[index]
                                   for index in positions)
            if all(values_for_key):
                counters[key][values_for_key] += 1
        parsed = {}
        for field, index in date_positions.items():
            if values[index]:
                parsed[field] = parse_date(row[index])
                if parsed[field]:
                    dates[field][parsed[field]] += 1
                else:
                    invalid[field] += 1
        observe(name, dict(zip(headers, values)), parsed)
    fields = []
    for index, header in enumerate(headers):
        field = {"name": header, "storage_types_observed": sorted(types[index]),
                 "missing_rows": missing[index],
                 "missing_pct": round(100 * missing[index] / rows, 4) if rows else None}
        if api_fields:
            field["publisher_field"] = api_fields[index]
        if header in dates:
            counts = dates[header]
            field["date_profile"] = {
                "parsed_rows": counts.total(), "unparsed_nonblank_rows": invalid[header],
                "min": min(counts).isoformat() if counts else None,
                "max": max(counts).isoformat() if counts else None,
            }
        fields.append(field)
    return {"row_count": rows, "column_count": len(headers), "columns": fields,
            "candidate_keys": {" + ".join(key): key_stats(count, rows)
                               for key, count in counters.items()}}


class Linkage:
    def __init__(self):
        self.project_ids = defaultdict(Counter)
        self.notice_titles = defaultdict(list)
        self.title_evidence = Counter()
        self.notice_chronology = Counter()
        self.award_chronology = Counter()
        self.contract_invariants = defaultdict(dict)
        self.contract_conflicts = defaultdict(set)

    def observe(self, name, row, dates):
        project = normalize_project(row.get("Project ID", row.get("Project")))
        if project:
            self.project_ids[name][project] += 1
        if name == "notices":
            title = title_key(row["Bid Description"])
            publication = dates.get("Publication Date")
            deadline = dates.get("Deadline Date")
            if publication and deadline:
                self.notice_chronology["both_dates"] += 1
                self.notice_chronology["deadline_before_publication"] += deadline < publication
                self.notice_chronology["same_day"] += deadline == publication
            if project and title:
                self.notice_titles[project, title].append(publication)
        if name in ("awards", "major_awards"):
            contract = row.get("WB Contract Number", row.get("Contract Number"))
            signed = dates.get("Contract Signing Date")
            snapshot = dates.get("As of Date")
            if signed and snapshot and name == "awards":
                self.award_chronology["both_dates"] += 1
                self.award_chronology["signed_after_snapshot"] += signed > snapshot
            if contract:
                signature = (project, row["Contract Signing Date"], row["Contract Description"])
                first = self.contract_invariants[name].setdefault(contract, signature)
                if signature != first:
                    self.contract_conflicts[name].add(contract)
            if name == "awards":
                title = title_key(row["Contract Description"])
                if project and title and signed:
                    self.title_evidence["eligible_award_rows"] += 1
                    candidates = self.notice_titles.get((project, title), ())
                    prior = sum(publication is not None and publication <= signed
                                for publication in candidates)
                    self.title_evidence["any_exact_title_award_rows"] += bool(candidates)
                    self.title_evidence["one_prior_exact_title_award_rows"] += prior == 1
                    self.title_evidence["multiple_prior_exact_title_award_rows"] += prior > 1

    def summary(self):
        projects = self.project_ids["World Bank Projects"]
        joins = {f"{name} -> World Bank Projects": coverage(ids, projects)
                 for name, ids in self.project_ids.items() if name != "World Bank Projects"}
        awards, notices = self.project_ids["awards"], self.project_ids["notices"]
        joins["awards -> notices (project only)"] = coverage(awards, notices)
        joins["notices -> awards (project only)"] = coverage(notices, awards)
        return {"project_id_coverage": joins, "award_notice_exact_title_probe": dict(self.title_evidence),
                "notice_chronology": dict(self.notice_chronology),
                "current_award_chronology": dict(self.award_chronology),
                "contract_ids_with_project_signing_date_or_description_conflicts":
                    {name: len(self.contract_conflicts[name]) for name in self.contract_invariants}}


def verify(path, meta):
    with path.open("rb") as handle:
        digest = hashlib.file_digest(handle, "sha256").hexdigest()
    if digest != meta["sha256"] or path.stat().st_size != meta["bytes"]:
        raise ValueError(f"Snapshot integrity check failed for {path.name}")


def profile(snapshot):
    manifest = json.loads((snapshot / "manifest.json").read_text())
    for meta in manifest.values():
        verify(snapshot / meta["file"], meta)
    csv.field_size_limit(10_000_000)
    output = {}
    linkage = Linkage()
    # Notices precede awards so the title probe sees the complete notice snapshot.
    for name in ("notices", "awards", "major_awards"):
        with (snapshot / manifest[name]["file"]).open(encoding="utf-8-sig", newline="") as handle:
            records = csv.reader(handle, strict=True)
            output[name] = scan(name, next(records), records, linkage.observe)
    workbook = openpyxl.load_workbook(snapshot / manifest["projects"]["file"],
                                     read_only=True, data_only=True)
    try:
        for sheet in workbook:
            records = iter(sheet.values)
            publisher_snapshot = next(records)[0]
            headers = next(records)
            api_fields = next(records) if sheet.title == "World Bank Projects" else None
            output[sheet.title] = scan(sheet.title, headers, records, linkage.observe, api_fields)
            output[sheet.title]["publisher_snapshot"] = publisher_snapshot
    finally:
        workbook.close()
    return {"sources": manifest, "tables": output, "linkage": linkage.summary()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    result = profile(args.snapshot)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
