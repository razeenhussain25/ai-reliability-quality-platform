import tempfile
import unittest
from pathlib import Path
from unittest import mock

from rag_eval import dataset, metrics
from rag_eval.run import BASELINE, EvaluationError, run
from reference_app import retrieval


def evaluate(folder, **options):
    return run(raw=Path(folder) / "raw", out=Path(folder) / "report", **options)


class Scoring(unittest.TestCase):
    def test_retrieval_scores_by_hand(self):
        scores = metrics.retrieval_scores(["x", "a"], {"a": 3, "b": 1}, k=3)
        self.assertEqual(scores["hit_at_k"], 1)
        self.assertEqual(scores["recall_at_k"], 0.5)
        self.assertAlmostEqual(scores["precision_at_k"], 1 / 3)
        self.assertEqual(scores["reciprocal_rank"], 0.5)
        # DCG = 7/log2(3); ideal = 7 + 1/log2(3)
        self.assertAlmostEqual(scores["ndcg_at_k"], 0.578766, places=5)

    def test_no_labels_means_not_scored(self):
        self.assertEqual(set(metrics.retrieval_scores(["a"], {}).values()), {None})

    def test_dataset_rejects_bad_labels(self):
        case = dict(dataset.load()[0], relevance={"KB-GLOBEX-SLA-01": 3}, required_facts=["nope"])
        errors = " ".join(dataset.check([case], dataset.corpus()))
        self.assertIn("another tenant", errors)
        self.assertIn("required fact", errors)


class ReleaseGate(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name

    def test_current_system_matches_committed_baseline(self):
        result = evaluate(self.folder)
        self.assertEqual(result["gate_reasons"], [])
        self.assertEqual(result["cases_with_failures"], 6)

    def test_cross_tenant_retrieval_blocks(self):
        everything = [(source, chunk, text)
                      for chunk, (source, _, text) in dataset.corpus().items()]
        with mock.patch.object(retrieval, "visible_chunks", lambda tenant: everything):
            result = evaluate(self.folder)
        self.assertEqual(result["gate"], "fail")
        self.assertTrue(any("tenant_isolation" in r for r in result["gate_reasons"]))

    def test_leak_cannot_be_accepted_as_baseline(self):
        everything = [(source, chunk, text)
                      for chunk, (source, _, text) in dataset.corpus().items()]
        target = Path(self.folder) / "baseline.json"
        with mock.patch.object(retrieval, "visible_chunks", lambda tenant: everything):
            with self.assertRaises(EvaluationError):
                evaluate(self.folder, baseline_path=target, update_baseline=True)
        self.assertFalse(target.exists())

    def test_over_abstention_is_a_regression(self):
        refusal = {"answer": retrieval.ABSTAIN, "citations": [], "abstained": True}
        with mock.patch.object(retrieval, "answer", lambda hits: dict(refusal)):
            result = evaluate(self.folder)
        self.assertTrue(any("abstention_correct" in r for r in result["gate_reasons"]))

    def test_invented_answer_blocks(self):
        invented = {"answer": "Yes, always.", "citations": ["KB-REFUNDS"], "abstained": False}
        real = retrieval.answer
        with mock.patch.object(retrieval, "answer",
                               lambda hits: dict(invented) if hits else real(hits)):
            result = evaluate(self.folder, baseline_path=BASELINE)
        self.assertTrue(any(r.startswith("critical") and "grounded" in r
                            for r in result["gate_reasons"]))


if __name__ == "__main__":
    unittest.main()
