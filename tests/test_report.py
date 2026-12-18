"""Check the report script against the published Codex scores."""

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import report  # noqa: E402
import summarize  # noqa: E402

MODELS = {"gpt-6.2-sol": "GPT-6.2 Sol", "gpt-6.1-terra": "GPT-6.1 Terra", "gpt-6-luna": "GPT-6 Luna"}


class ReportTest(unittest.TestCase):
    def test_box(self):
        cases = {
            "single value": ([4.0], {"q1": 4.0, "median": 4.0, "q3": 4.0, "low": 4.0, "high": 4.0, "outliers": []}),
            "no outliers": ([1, 2, 3, 4, 5], {"q1": 2, "median": 3, "q3": 4, "low": 1, "high": 5, "outliers": []}),
            "one high outlier": ([1, 2, 3, 4, 50], {"q1": 2, "median": 3, "q3": 4, "low": 1, "high": 4, "outliers": [50]}),
        }
        for name, (values, expected) in cases.items():
            with self.subTest(name):
                self.assertEqual({key: report.box(values)[key] for key in expected}, expected)

    def test_axis_top_covers_value(self):
        for value in (0.4, 3, 23, 60, 61, 100, 2190):
            with self.subTest(value):
                self.assertGreaterEqual(report.axis_top(value), value)

    def test_published_scores_render_with_the_article_rates(self):
        original = summarize.MODELS
        try:
            tasks, runs = report.load(ROOT / "data/scores.csv", list(MODELS))
            page = report.render("t", "n", tasks, runs, list(MODELS), MODELS, "Codex credits")
        finally:
            summarize.MODELS = original
        for rate in ("65.5%", "54.8%", "56.0%", "53.6%", "27.4%", "34.5%"):
            with self.subTest(rate):
                self.assertIn(f"{rate} solved", page)
        self.assertEqual(page.count("<svg"), 3)

    def test_single_pass_renders_from_the_original_draw(self):
        models, benchmarks = summarize.MODELS, summarize.BENCHMARKS
        try:
            tasks, runs = report.load(ROOT / "data/claude/scores.csv", ["claude-fable-5-2"], ["original"])
            page = report.render("t", "n", tasks, runs, ["claude-fable-5-2"], {"claude-fable-5-2": "Fable 5.2"}, "US dollars")
        finally:
            summarize.MODELS, summarize.BENCHMARKS = models, benchmarks
        self.assertEqual(len(runs), 84)
        for rate in ("73.8%", "71.4%"):
            with self.subTest(rate):
                self.assertIn(f"{rate} solved", page)

    def test_single_pass_of_the_published_scores_skips_the_repeat_rows(self):
        models, benchmarks = summarize.MODELS, summarize.BENCHMARKS
        try:
            _, runs = report.load(ROOT / "data/scores.csv", list(MODELS), ["original"])
        finally:
            summarize.MODELS, summarize.BENCHMARKS = models, benchmarks
        self.assertEqual(len(runs), 42 * len(MODELS) * 2)

    def test_missing_cells_are_rejected(self):
        with self.assertRaises(ValueError):
            report.load(ROOT / "data/scores.csv", ["claude-fable-5-2"])


if __name__ == "__main__":
    unittest.main()
