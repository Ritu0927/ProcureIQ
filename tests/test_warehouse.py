"""Synthetic warehouse tests and optional smoke checks against the public release."""
import csv
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import duckdb

from procureiq.warehouse.__main__ import config_tables, load_reviews, safe_cell
from procureiq.warehouse.bronze import HERE, check_schema, export_table


def sql(db, file):
    db.execute((HERE / file).read_text())


class BronzeTests(unittest.TestCase):
    def test_schema_reorder_extra_and_rename_fail(self):
        check_schema("fixture", ("id", "text"), ["id", "text"])
        for header in (("text", "id"), ("id", "text", "extra"), ("id", "new name")):
            with self.subTest(header=header), self.assertRaisesRegex(ValueError, "Schema change"):
                check_schema("fixture", header, ["id", "text"])

    def test_parquet_preserves_csv_text_and_row_provenance(self):
        with TemporaryDirectory() as folder, duckdb.connect() as db:
            path = Path(folder)
            raw = path / "test.csv"
            raw.write_text('id,text\n001,"quoted, multiline\ntext"\n002,\n003,"  spaced "')
            parquet = path / "test.parquet"
            export_table(db, raw, parquet, {"headers": ["id", "text"], "sheet": None},
                         "source", "run", 2)
            records = db.execute("SELECT id, text, source_row, source_id, bronze_ingestion_run_id "
                                 "FROM read_parquet(?) ORDER BY source_row", [str(parquet)]).fetchall()
            self.assertEqual(records, [("001", "quoted, multiline\ntext", 2, "source", "run"),
                                       ("002", "", 3, "source", "run"),
                                       ("003", "  spaced ", 4, "source", "run")])
            self.assertTrue(raw.read_text().startswith("id,text"))

    def test_review_export_neutralizes_spreadsheet_formulas(self):
        self.assertEqual(safe_cell(" =A1"), "' =A1")
        self.assertEqual(safe_cell("text"), "text")
        self.assertEqual(safe_cell(-1), -1)


class ResolutionTests(unittest.TestCase):
    def setUp(self):
        self.db = duckdb.connect()
        self.addCleanup(self.db.close)
        config_tables(self.db, json.loads((HERE / "config.json").read_text()))
        self.db.execute("""
            CREATE SCHEMA silver;
            CREATE TABLE silver.contracts (contract_id VARCHAR, project_id VARCHAR, signing_date DATE,
                title VARCHAR, category VARCHAR, method VARCHAR, reference_raw VARCHAR,
                contract_versions INTEGER, classification_versions INTEGER, source_id VARCHAR, source_row BIGINT);
            CREATE TABLE silver.notices (notice_id VARCHAR, project_id VARCHAR, source_publication_date DATE,
                title VARCHAR, category VARCHAR, method VARCHAR, notice_type VARCHAR, description_raw VARCHAR,
                source_id VARCHAR, source_row BIGINT);
            INSERT INTO silver.contracts VALUES
             ('C1','P000001','2025-02-01','rural water supply','works','request for bids','AA-123456',1,1,'s1',2),
             ('C2','P000001','2025-02-01','completely different','works','request for bids','',1,1,'s1',3),
             ('C3','P000001',NULL,'rural water supply','works','request for bids','',1,1,'s1',4);
            INSERT INTO silver.notices VALUES
             ('N1','P000001','2025-01-15','rural water supply','works','request for bids','invitation for bids','rural water supply AA-123456','s2',2),
             ('N2','P000001','2025-02-02','rural water supply','works','request for bids','invitation for bids','rural water supply','s2',3),
             ('N3','P000002','2025-01-10','rural water supply','works','request for bids','invitation for bids','rural water supply','s2',4),
             ('N4','P000001','2025-02-02','rural water supply','works','request for bids','contract award','rural water supply','s2',5);
        """)
        sql(self.db, "linkage.sql")

    def test_candidates_use_evidence_and_notice_type(self):
        rows = self.db.execute("""SELECT notice_id, algorithm_status, reference_score, disqualifier
            FROM resolution.candidates ORDER BY notice_id""").fetchall()
        self.assertEqual(rows, [
            ("N1", "High-confidence candidate", 1, False),
            ("N2", "Rejected candidate", 0, True),
            ("N4", "Ambiguous candidate", 0, False)])
        self.assertEqual(self.db.execute("SELECT count(*) FROM resolution.reviews").fetchone()[0], 0)

    def test_independent_review_gate(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "reviews.csv"
            fields = ["contract_id", "notice_id", "decision", "reviewer", "evidence_reference", "reviewed_at"]
            yesterday = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
            for notice, acceptable in [("N2", False), ("N1", True)]:
                with path.open("w", newline="") as handle:
                    writer = csv.writer(handle)
                    writer.writerows([fields, ["C1", notice, "verified", "fixture specialist",
                                               "synthetic document p. 2", yesterday]])
                if acceptable:
                    load_reviews(self.db, path)
                else:
                    with self.assertRaisesRegex(ValueError, "temporally disqualified"):
                        load_reviews(self.db, path)
                    self.db.execute("DELETE FROM resolution.reviews")
            self.assertEqual(self.db.execute("SELECT count(*) FROM resolution.reviews").fetchone()[0], 1)


@unittest.skipUnless(os.getenv("PROCUREIQ_TEST_RELEASE"), "set PROCUREIQ_TEST_RELEASE to the public release directory")
class PublicReleaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.release = Path(os.environ["PROCUREIQ_TEST_RELEASE"])
        cls.db = duckdb.connect(str(cls.release / "procureiq.duckdb"), read_only=True)
        cls.metrics = json.loads((cls.release / "metrics.json").read_text())

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def test_source_counts_and_release_checks(self):
        discovery = json.loads(Path("reports/world-bank-profile.json").read_text())
        names = {"World Bank Projects": "projects", "Themes": "themes", "Sectors": "sectors",
                 "GEO Locations": "geo_locations", "Financers": "financers"}
        for name, original in discovery["tables"].items():
            key = names.get(name, name)
            self.assertEqual(self.metrics["bronze"][key]["rows"], original["row_count"])
        self.assertGreaterEqual(len(self.metrics["release_checks"]), 60)
        self.assertTrue(all(value == 0 for value in self.metrics["release_checks"].values()))
        self.assertEqual(self.metrics["table_counts"]["gold.verified_notice_to_signature"], 0)

    def test_value_states_and_financial_reconciliation(self):
        values = self.db.execute("""
            SELECT silver.value_state(raw, silver.usd(raw), silver.usd(raw) = 0)
            FROM (VALUES ('0'), (' '), ('Not disclosed'), ('Not applicable'), ('garbage'), ('001.29')) t(raw)
        """).fetchall()
        self.assertEqual([row[0] for row in values],
                         ["zero", "missing", "unavailable", "not_applicable", "invalid", "present"])
        money = self.metrics["financial_reconciliation"]
        self.assertEqual(Decimal(money["gold_contract_usd"]), Decimal(money["gold_supplier_usd"]))

    def test_quality_scoring_with_unavailable_freshness(self):
        score = self.db.execute("SELECT quality.combine(1, 1, 0, NULL, .35, .30, .25, .10)").fetchone()[0]
        self.assertAlmostEqual(float(score), .65 / .90, places=6)
        count = self.db.execute("""SELECT count(*) FROM quality.information_reliability
            WHERE entity_type = 'contract' AND source_freshness IS NOT NULL""").fetchone()[0]
        self.assertEqual(count, 0)

    def test_live_analytical_queries_and_public_manual_sample(self):
        for timings in self.metrics["query_performance"].values():
            self.assertEqual(len(timings["repeat_ms"]), 4)
            self.assertGreater(timings["first_ms"], 0)
        with (self.release / "manual-match-review.csv").open(newline="") as handle:
            sample = list(csv.DictReader(handle))
        strata = {row["review_stratum"] for row in sample}
        self.assertTrue({"High-confidence candidate", "Ambiguous candidate", "Rejected candidate",
                         "Unmatched"} <= strata)
        self.assertTrue(all(not row["reviewer_decision"] for row in sample))


if __name__ == "__main__":
    unittest.main()
