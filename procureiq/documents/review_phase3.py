"""Read-only financial sensitivity and deadline review against the approved release."""
import csv
import json
from pathlib import Path

import duckdb


def run(db_path, output):
    output.mkdir(parents=True, exist_ok=True)
    with duckdb.connect(str(db_path), read_only=True) as db:
        tables = {
            "allocation-sensitivity": """
              SELECT coalesce(category,'ALL') category, signing_year, count(*) contracts,
                count(eligible_reported_amount_usd) eligible_contracts,
                sum(eligible_reported_amount_usd) eligible_usd,
                count(*) FILTER (WHERE allocation_status='unequal_reported_shares') ambiguous_contracts,
                sum(published_allocation_sum_usd) FILTER (WHERE allocation_status='unequal_reported_shares') ambiguous_published_usd,
                sum(published_allocation_sum_usd) FILTER (WHERE allocation_status IN
                  ('publisher_policy_consistent','unequal_reported_shares')) sensitivity_usd,
                median(eligible_reported_amount_usd) eligible_median,
                median(published_allocation_sum_usd) FILTER (WHERE allocation_status IN
                  ('publisher_policy_consistent','unequal_reported_shares')) sensitivity_median
              FROM (SELECT c.*, year(c.signing_date) AS signing_year FROM silver.contracts c
                    SEMI JOIN gold.current_contracts g USING (contract_id))
              GROUP BY GROUPING SETS ((), (category), (signing_year))
              ORDER BY category, signing_year NULLS FIRST
            """,
            "inverted-notice-deadlines": """
              SELECT notice_type_raw, year(source_publication_date) publication_year,
                     count(*) notice_count,
                     count(*) FILTER (WHERE deadline < source_publication_date) inverted_count,
                     min(date_diff('day',deadline,source_publication_date))
                       FILTER (WHERE deadline < source_publication_date) min_days_early,
                     max(date_diff('day',deadline,source_publication_date))
                       FILTER (WHERE deadline < source_publication_date) max_days_early
              FROM silver.notices GROUP BY ALL HAVING inverted_count > 0 ORDER BY 1,2
            """,
        }
        for name, query in tables.items():
            result = db.execute(query)
            with (output / f"{name}.csv").open("w", newline="") as handle:
                writer = csv.writer(handle)
                writer.writerow([field[0] for field in result.description])
                writer.writerows(result.fetchall())
        print(db.execute("""SELECT count(*) FROM resolution.entity_links
          WHERE match_status='High-confidence candidate' AND verification_status='unreviewed'""").fetchone())
        print(db.execute("SELECT count(*) FROM resolution.manual_review").fetchone())


if __name__ == "__main__":
    release = json.loads(Path("reports/phase3-metrics.json").read_text())["release_id"]
    run(Path("data/warehouse/releases") / release / "procureiq.duckdb", Path("reports/phase4"))
