"""Render the human-readable data dictionary from a snapshot profile."""
import argparse
import json
from pathlib import Path


def render(report):
    lines = [
        "# Observed data dictionary", "",
        "Generated from the [full snapshot profile](reports/world-bank-profile.json).",
        "Missing includes blank or whitespace values. CSV fields are stored as text. "
        "Workbook publisher field names are shown where supplied. Date extrema reflect "
        "all parsed records, including pipeline and anomalous entries.", "",
    ]
    for name, table in report["tables"].items():
        lines.extend([f"## {name}", "",
                      f"{table['row_count']:,} rows and {table['column_count']} columns.", "",
                      "| Source field | Publisher field | Observed storage | Missing rows | Missing % | Parsed date coverage (invalid nonblank) |",
                      "| --- | --- | --- | ---: | ---: | --- |"])
        for field in table["columns"]:
            date_profile = field.get("date_profile")
            span = "—"
            if date_profile:
                span = (f"{date_profile['min']} to {date_profile['max']} "
                        f"({date_profile['unparsed_nonblank_rows']:,})")
            types = ", ".join(field["storage_types_observed"]) or "—"
            lines.append(f"| {field['name']} | {field.get('publisher_field', '—')} | "
                         f"{types} | {field['missing_rows']:,} | {field['missing_pct']} | {span} |")
        lines.extend(["", "| Candidate identifier | Missing rows | Distinct complete | Repeated keys | Rows in repeated keys | Excess rows | Max multiplicity |",
                      "| --- | ---: | ---: | ---: | ---: | ---: | ---: |"])
        for candidate, stats in table["candidate_keys"].items():
            counts = " | ".join(f"{value:,}" for value in stats.values())
            lines.append(f"| {candidate} | {counts} |")
        lines.append("")
    lines.extend(["## Project ID joins", "",
                  "Coverage uses nonblank source IDs. Inner pairs count physical join rows. "
                  "A project-only pair establishes shared project context.", "",
                  "| Join | Eligible rows | Matched rows | Matched % | Unmatched rows | Source IDs | Matched IDs | Matched rows with nonunique target | Inner pairs |",
                  "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"])
    for name, metrics in report["linkage"]["project_id_coverage"].items():
        fields = ("nonblank_source_rows", "matched_rows", "matched_pct_of_nonblank",
                  "unmatched_rows", "distinct_source_ids", "distinct_matched_ids",
                  "matched_rows_with_nonunique_target", "inner_join_pairs")
        counts = " | ".join(f"{metrics[field]:,}" if metrics[field] is not None else "—"
                            for field in fields)
        lines.append(f"| {name} | {counts} |")
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("dictionary", type=Path)
    args = parser.parse_args()
    args.dictionary.write_text(render(json.loads(args.report.read_text())))


if __name__ == "__main__":
    main()
