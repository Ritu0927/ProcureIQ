"""Tests with synthetic values only."""
from collections import Counter
from datetime import date
import hashlib
import json
from pathlib import Path
from subprocess import CompletedProcess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from procureiq.ingest import download
from procureiq.profile import Linkage, coverage, parse_date, scan, verify
from procureiq.render import render


class DiscoveryTests(unittest.TestCase):
    def test_join_counts_rows_and_pairs_separately(self):
        result = coverage(Counter(A=2, B=1), Counter(A=4))
        self.assertEqual(result["matched_rows"], 2)
        self.assertEqual(result["unmatched_rows"], 1)
        self.assertEqual(result["inner_join_pairs"], 8)
        self.assertEqual(result["matched_rows_with_nonunique_target"], 2)
        self.assertIsNone(coverage(Counter(), Counter())["matched_pct_of_nonblank"])

    def test_scan_preserves_identifiers_and_tracks_missing_and_invalid_dates(self):
        headers = ["ID", "URL", "Project ID", "Publication Date", "Deadline Date"]
        rows = [["001", "u", "p1", "01/05/2020", "2020-01-08"],
                ["1", "v", " P1 ", "invalid", " "]]
        result = scan("notices", headers, rows, lambda *_: None)
        self.assertEqual(parse_date("2020-02-01T00:00:00Z"), date(2020, 2, 1))
        self.assertEqual(result["candidate_keys"]["ID"]["distinct_complete_keys"], 2)
        self.assertEqual(result["candidate_keys"]["Project ID"]["duplicated_keys"], 1)
        self.assertEqual(result["columns"][3]["date_profile"]["unparsed_nonblank_rows"], 1)
        self.assertEqual(result["columns"][4]["missing_pct"], 50)
        with self.assertRaisesRegex(ValueError, "malformed record"):
            scan("notices", headers, [["001"]], lambda *_: None)

    def test_title_probe_blocks_by_project_and_excludes_future_notices(self):
        linkage = Linkage()
        for project, month in [("P1", 1), ("P1", 3), ("P2", 1)]:
            linkage.observe("notices", {"Project ID": project, "Bid Description": "Río bridge"},
                            {"Publication Date": date(2025, month, 1)})
        linkage.observe("awards", {"Project ID": "p1", "WB Contract Number": "0001",
                                  "Contract Description": "RÍO-BRIDGE",
                                  "Contract Signing Date": "02/01/2025"},
                        {"Contract Signing Date": date(2025, 2, 1)})
        self.assertEqual(linkage.title_evidence["one_prior_exact_title_award_rows"], 1)
        self.assertEqual(linkage.title_evidence["multiple_prior_exact_title_award_rows"], 0)

    def test_download_records_provenance_and_rejects_partial_response(self):
        data = b"identifier\n001\n"
        source = {"format": "csv", "url": "https://example.org/data.csv"}
        for status in (200, 206):
            def transfer(command, **kwargs):
                Path(command[command.index("--output") + 1]).write_bytes(data)
                return CompletedProcess(command, 0, json.dumps(
                    {"url_effective": source["url"], "content_type": "text/csv",
                     "response_code": status, "size_download": len(data)}), "")
            with self.subTest(status=status), TemporaryDirectory() as folder, \
                    patch("procureiq.ingest.subprocess.run", side_effect=transfer):
                if status == 206:
                    with self.assertRaisesRegex(ValueError, "incomplete"):
                        download("fixture", source, Path(folder))
                else:
                    manifest = download("fixture", source, Path(folder))
                    self.assertEqual(manifest["sha256"], hashlib.sha256(data).hexdigest())
                    path = Path(folder) / manifest["file"]
                    verify(path, manifest)
                    path.write_bytes(b"corrupt")
                    with self.assertRaisesRegex(ValueError, "integrity"):
                        verify(path, manifest)

    def test_dictionary_percentage_and_unmatched_columns(self):
        report = {"tables": {}, "linkage": {"project_id_coverage": {
            "fixture": coverage(Counter(A=2, B=3), Counter(A=1))}}}
        self.assertIn("| fixture | 5 | 2 | 40.0 | 3 |", render(report))


if __name__ == "__main__":
    unittest.main()
