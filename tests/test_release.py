"""Check the released score grid and inputs without model calls or Docker."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import prepare
import summarize


class ReleaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tasks, cls.runs = summarize.load_data()

    def test_pooled_summary_matches_audited_counts(self):
        self.assertEqual(len(self.runs), 432)
        report = summarize.pooled(self.tasks, self.runs)
        self.assertEqual(report["issues"], {"longtail-swe": 30, "swe-bench-live": 12})
        result = report["equal_model_average"]
        self.assertAlmostEqual(result["solve_rates"]["plain"], 0.496031746)
        self.assertAlmostEqual(result["solve_rates"]["settled"], 0.476190476)
        self.assertAlmostEqual(result["repo_cluster_bootstrap_95pct_points"][0], -7.772304324)
        self.assertAlmostEqual(result["repo_cluster_bootstrap_95pct_points"][1], 3.584229391)

    def test_credit_medians_use_paired_records(self):
        groups = summarize.by_draw(self.tasks, self.runs)
        luna = groups["swe-bench-live/gpt-6-luna/original"]
        self.assertEqual(luna["matched_credit_pairs"], 8)
        self.assertAlmostEqual(luna["workflows"]["plain"]["median_matched_estimated_credits"], 0.18215525)

    def test_every_prefix_matches_its_digest(self):
        for model in summarize.MODELS:
            for arm in summarize.ARMS:
                with self.subTest(model=model, arm=arm):
                    prefix = prepare.prompt_prefix(arm, model)
                    self.assertTrue(prefix.endswith(b"\nTask request\n\n"))
                    self.assertEqual(b"Superpowers" in prefix, arm == "settled")

    def test_live_statements_match_all_twelve_archived_digests(self):
        tasks = prepare.TASKS["swe-bench-live"]["tasks"]
        self.assertEqual(len(tasks), 12)
        for task in tasks:
            self.assertTrue(prepare.live_statement(task).strip())

    def test_unknown_task_is_not_resolved(self):
        self.assertIsNone(prepare.find_task("longtail-swe", "unknown"))

    def test_public_source_urls_use_frozen_revisions(self):
        longtail = prepare.find_task("longtail-swe", "agentjido__jido-153")
        live = prepare.find_task("swe-bench-live", "go-04")
        self.assertTrue(prepare.longtail_source(longtail).endswith("/agentjido__jido-153/1/files"))
        self.assertIn("/b0c7fbf2a4b5c67823518c9a249cbdc4d61d67f2/", prepare.live_source(live))


if __name__ == "__main__":
    unittest.main()
