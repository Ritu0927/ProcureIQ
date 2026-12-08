"""Phase 5B safeguards using fixture assumptions and public evidence counts."""
import json
from pathlib import Path
import unittest

from tokenizers import Tokenizer

from procureiq.documents.embedding import CorrectedEncoder
from procureiq.experiments.linkage import lot
from procureiq.experiments.modeling import Cohort, validate
from procureiq.experiments.retrieval import expanded, rrf
from procureiq.experiments.twin import simulate


class ExperimentTests(unittest.TestCase):
    def test_e5_prefix_matches_the_combined_token_sequence(self):
        path=Path("data/models/e5/tokenizer.json")
        if not path.exists():
            self.skipTest("Frozen E5 tokenization artifact unavailable")
        encoder=CorrectedEncoder.__new__(CorrectedEncoder)
        encoder.tokenizer=Tokenizer.from_file(str(path))
        for role in ("query","passage"):
            prefix,body=encoder.tokens_with_prefix("Technical specifications",role)
            expected=encoder.tokenizer.encode(role+": Technical specifications",add_special_tokens=False).ids
            self.assertEqual(prefix+body,expected)

    def test_ranking_and_domain_expansion(self):
        self.assertGreater(rrf([1,2],[2,3])[2],rrf([1,2],[2,3])[1])
        self.assertIn("variation",expanded("amendment"))

    def test_distinct_lot_extraction(self):
        self.assertEqual(lot("Lot No. IV and Lot #2B"),{"iv","2b"})

    def test_model_gate_rejects_unknown_links(self):
        config=Cohort("notice to signature","binary",("description",),"2021-01-01",
                      "2022-01-01","2024-01-01",minimum_rows=1)
        with self.assertRaisesRegex(ValueError,"Unknown or unverified"):
            validate([{"id":"fixture","project_id":"fixture","label_status":"unmatched"}],config)

    def test_model_gate_rejects_future_features(self):
        config=Cohort("fixture","binary",("description",),"2021-01-01",
                      "2022-01-01","2024-01-01",horizon_days=1,minimum_rows=1)
        labels={"id":"fixture","project_id":"fixture","label_status":"independently_verified",
                "label_evidence":"synthetic validator fixture","target":1,"prediction_at":"2020-01-01",
                "label_window_end":"2020-01-02","label_observed_at":"2020-01-02",
                "features":{"description":1},"feature_observed_at":{"description":"2020-01-02"}}
        with self.assertRaisesRegex(ValueError,"unavailable"):
            validate([labels],config)

    def test_twin_parallel_completion_and_downstream_propagation(self):
        shared={"design":{"duration":2},"market":{"duration":1},
                "review":{"duration":3,"after":{"design":1,"market":0}}}
        config={"seed":1,"trials":25,"deadline_days":6,
                "scenarios":[{"name":"base","activities":shared},
                 {"name":"stress","activities":shared|{"design":{"duration":4}}}]}
        result=simulate(config)["results"]
        self.assertEqual(result["base"]["completion_days"]["p90"],6)
        self.assertEqual(result["base"]["probability_exceeding_deadline"],0)
        self.assertEqual(result["base"]["critical_dependencies"]["design -> review"],1)
        self.assertEqual(result["stress"]["paired_comparison_to_first"]["downstream"]["review"]["median_finish_delta_days"],2)

    def test_twin_rejects_cycles(self):
        config={"seed":1,"trials":5,"deadline_days":6,"scenarios":[{"name":"bad",
            "activities":{"a":{"duration":1,"after":{"b":0}},"b":{"duration":1,"after":{"a":0}}}}]}
        with self.assertRaises(ValueError):
            simulate(config)


if __name__=="__main__":
    unittest.main()
