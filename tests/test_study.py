"""Check the rerun's queue rules without a model call."""

import argparse
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import study  # noqa: E402


class StudyTest(unittest.TestCase):
    def test_cells_cover_the_published_design(self):
        cells = list(study.cells(["a", "b"], list(study.DRAWS)))
        self.assertEqual(len(cells), 288)
        self.assertEqual(len(set(cells)), 288)
        self.assertEqual(sum(cell[1] == "swe-bench-live" for cell in cells), 48)

    def test_counts(self):
        cases = {
            "ended on its own": ({"timed_out": False, "usage": {"subtype": "success", "is_error": False}}, True),
            "hit the deadline": ({"timed_out": True, "usage": None}, True),
            "error result": ({"timed_out": False, "usage": {"subtype": "success", "is_error": True}}, False),
            "cut short": ({"timed_out": False, "usage": {"subtype": "error_during_execution", "is_error": False}}, False),
            "no result event": ({"timed_out": False, "usage": None}, False),
        }
        for name, (record, expected) in cases.items():
            with self.subTest(name):
                self.assertEqual(bool(study.counts(record)), expected)

    def test_collect_refuses_runs_made_without_a_model(self):
        with tempfile.TemporaryDirectory() as temp:
            runs = Path(temp) / "runs"
            cell = next(study.cells(["m"], ["longtail-swe"]))
            target = study.folder(runs, *cell)
            (target / "grade").mkdir(parents=True)
            (target / "grade" / "reward.txt").write_text("1\n")
            (target / "run.json").write_text(json.dumps({"fake_agent": True, "seconds": 1.0, "usage": None}))
            args = argparse.Namespace(model=["m"], benchmark=["longtail-swe"], runs=runs, output=Path(temp) / "scores.csv")
            with self.assertRaises(SystemExit):
                study.collect(args)


if __name__ == "__main__":
    unittest.main()
