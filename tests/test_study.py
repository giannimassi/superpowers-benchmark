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
        once = list(study.cells(["a"], ["swe-bench-live", "longtail-swe"], ["original"]))
        self.assertEqual(len(once), 84)
        self.assertEqual({cell[3] for cell in once}, {"original"})
        self.assertEqual(once[0][1], "swe-bench-live")
        self.assertEqual({(cell[2], cell[4]) for cell in once[:2]}, {(once[0][2], "plain"), (once[0][2], "settled")})

    def test_budget_reached(self):
        args = argparse.Namespace(stop_at_utilization=0.9, allow_overage=False, max_usd=100.0)
        allow = argparse.Namespace(stop_at_utilization=0.9, allow_overage=True, max_usd=None)
        cases = {
            "room left": ({"limit": {"weekly_utilization": 0.5, "using_overage": False}}, 10.0, args, False),
            "at the stop level": ({"limit": {"weekly_utilization": 0.9, "using_overage": False}}, 10.0, args, True),
            "paid extra usage": ({"limit": {"weekly_utilization": 0.2, "using_overage": True}}, 10.0, args, True),
            "paid extra usage allowed": ({"limit": {"weekly_utilization": 0.2, "using_overage": True}}, 10.0, allow, False),
            "dollar cap": ({"limit": {"weekly_utilization": 0.2, "using_overage": False}}, 100.0, args, True),
            "no cap set": ({"limit": {"weekly_utilization": 0.2, "using_overage": False}}, 1e6, allow, False),
            "no reading": ({"limit": None}, 10.0, args, False),
        }
        for name, (record, spent, options, expected) in cases.items():
            with self.subTest(name):
                self.assertEqual(study.budget_reached(record, spent, options) is not None, expected)

    def test_limit_is_read_from_the_last_event(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("run_claude", ROOT / "scripts" / "run-claude.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        event = lambda used, overage: json.dumps({"type": "rate_limit_event", "rate_limit_info": {
            "status": "allowed", "resetsAt": 1797897600, "isUsingOverage": overage,
            "unifiedWindows": {"seven_day": {"utilization": used}}}})
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder) / "claude.jsonl"
            log.write_text("\n".join([event(0.4, False), '{"type":"assistant"}', event(0.42, True)]) + "\n")
            self.assertEqual(module.limit(log), {"status": "allowed", "weekly_utilization": 0.42,
                                                 "resets_at": 1797897600, "using_overage": True})
            log.write_text('{"type":"assistant"}\n')
            self.assertIsNone(module.limit(log))

    def test_patch_sections_on_acceptance_files_are_left_out(self):
        section = lambda path, line: (f"diff --git a/{path} b/{path}\nindex 1..2 100644\n--- a/{path}\n+++ b/{path}\n"
                                      f"@@ -1 +1 @@\n-old\n+{line}\n")
        new_file = "diff --git a/tests/new_test.py b/tests/new_test.py\nnew file mode 100644\n--- /dev/null\n+++ b/tests/new_test.py\n@@ -0,0 +1 @@\n+x\n"
        test_patch = section("tests/test_api.py", "expected") + new_file
        self.assertEqual(study.touched(test_patch), {"tests/test_api.py", "tests/new_test.py"})
        candidate = section("src/api.py", "fix") + section("tests/test_api.py", "agent") + new_file + section("docs/a b.md", "note")
        kept = study.without_paths(candidate, study.touched(test_patch))
        self.assertEqual(kept, section("src/api.py", "fix") + section("docs/a b.md", "note"))
        self.assertEqual(study.without_paths(section("tests/test_api.py", "agent"), study.touched(test_patch)), "")
        self.assertEqual(study.without_paths("", {"x"}), "")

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
            args = argparse.Namespace(model=["m"], benchmark=["longtail-swe"], draw=None, runs=runs, output=Path(temp) / "scores.csv")
            with self.assertRaises(SystemExit):
                study.collect(args)


if __name__ == "__main__":
    unittest.main()
