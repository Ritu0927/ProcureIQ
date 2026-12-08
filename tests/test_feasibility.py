"""Phase 5A tests distinguish integrity signals from human truth and target labels."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from procureiq.feasibility.evidence import STATUSES, adjudicate, classification, latest_decisions
from procureiq.feasibility.notices import evidence_fields, reference
from procureiq.feasibility.parsing import cell_hits
from procureiq.feasibility.retrieval import scores


class FeasibilityTests(unittest.TestCase):
    def test_machine_evidence_requires_exact_version(self):
        row={"page_exists":True,"native_version":"v1","version_id":"v1","page":2,"native_page":2,
             "native_text":"public passage","passage":"public passage"}
        self.assertEqual(classification(row)[0],STATUSES[1])
        self.assertEqual(classification(row|{"version_id":"v2"})[0],STATUSES[0])

    def test_human_review_is_a_separate_explicit_event(self):
        with TemporaryDirectory() as directory:
            ledger=Path(directory)/"ledger.sqlite"
            with self.assertRaises(ValueError):
                adjudicate(ledger,{"id"},"id","Machine source-checked","reviewer","rationale","source")
            with self.assertRaises(ValueError):
                adjudicate(ledger,{"id"},"id","Human verified","","rationale","source")
            adjudicate(ledger,{"id"},"id","Human verified","fixture reviewer","test","fixture source")
            adjudicate(ledger,{"id"},"id","Partially supported","fixture review 2","test 2","fixture source")
            self.assertEqual(latest_decisions(ledger)["id"]["status"],"Partially supported")

    def test_reference_corroboration_keeps_document_claim_explicit(self):
        fields=evidence_fields({"notice_text":"<b>Contract Signature Date:</b> 12-Jul-2013; Lot 2"})
        self.assertEqual(fields["explicit_signature_dates"],["2013-07-12"])
        self.assertTrue(fields["lot_marker"])
        self.assertEqual(reference("IDA-AB/2013-3"),"idaab20133")
        self.assertIsNone(reference("not disclosed"))

    def test_exact_anchor_metrics_deduplicate_recall(self):
        refs=[{"document":"A","page":1,"anchor":"material evidence"},
              {"document":"B","page":10,"anchor":"comparison evidence"}]
        a={"document_id":"A","pages":[1],"text":"This is material evidence"}
        self.assertEqual(scores([a,a],refs,5)["recall"],.5)
        self.assertEqual(scores([a,a],refs,5)["precision"],.4)
        self.assertEqual(scores([a|{"pages":[2]}],refs,5)["recall"],0)
        self.assertEqual(cell_hits([" USD   48.88M "],["48.88M","69.96M"]),{"48.88M":True,"69.96M":False})

    def test_preserved_baseline_and_no_candidate_promotion(self):
        reports=Path("reports/phase5a")
        if not (reports/"linkage-audit.json").is_file():
            self.skipTest("requires the privately retained benchmark artifacts")
        audit=json.loads((reports/"linkage-audit.json").read_text())
        self.assertEqual(audit["baseline"]["High-confidence candidate"],18503)
        self.assertEqual(audit["review_contracts"],100)
        self.assertEqual(audit["inverted_deadlines"],991)
        self.assertEqual(audit["verified_new_matches"],0)
        self.assertEqual(audit["ambiguous_finance_cohort"],1822)


if __name__=="__main__":
    unittest.main()
