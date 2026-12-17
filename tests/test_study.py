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
        gate = argparse.Namespace(stop_at_utilization=0.9, taper_at=0.8, parallel=3)
        self.assertEqual([study.slots(level, gate) for level in (None, 0.5, 0.79, 0.8, 0.89, 0.9, 1.2)], [3, 3, 3, 1, 1, 0, 0])
        voided = {"limit": {"using_overage": True, "weekly_utilization": 0.4}}
        self.assertIn("paid extra usage", study.budget_reached(voided, 0.0, argparse.Namespace(
            stop_at_utilization=0.9, allow_overage=False, max_usd=None)))
        with tempfile.TemporaryDirectory() as temp:
            log = Path(temp) / "claude.jsonl"
            event = {"type": "rate_limit_event", "rate_limit_info": {"status": "allowed", "isUsingOverage": False, "unifiedWindows": {
                "seven_day": {"utilization": 0.04}, "seven_day_overage_included": {"utilization": 0.05}}}}
            log.write_text(json.dumps(event, separators=(",", ":")) + "\n" + '{"type":"rate_limit_event","rate_limit_info":{"isUsing')
            self.assertEqual(study.runner().limit(log)["weekly_utilization"], 0.05)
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

    def queue(self, temp, parallel, level_after):
        """Run the queue over six cells with the single-run script replaced by a stand-in that records how many
        runs were in flight at each start and reports the weekly level level_after(number of finished runs)."""
        import contextlib, io, threading, time
        from unittest import mock
        runs, guard, active, starts, finished = Path(temp) / "runs", threading.Lock(), [0], [], [0]
        six = [("m", "longtail-swe", f"t{n}", "original", "plain") for n in range(6)]

        def stand_in(command, **_):
            suite, task, model, arm = command[2:6]
            self.assertEqual(command[command.index("--deadline-minutes") + 1], "120")
            target = study.folder(Path(command[command.index("--output") + 1]), model, suite, task, "original", arm)
            with guard:
                active[0] += 1
                starts.append(active[0])
            time.sleep(0.05)
            with guard:
                active[0] -= 1
                finished[0] += 1
                level = level_after(finished[0])
            target.mkdir(parents=True)
            (target / "run.json").write_text(json.dumps({"seconds": 1, "timed_out": False, "usage": {
                "subtype": "success", "is_error": False, "total_cost_usd": 1.0},
                "limit": {"weekly_utilization": level, "using_overage": False}}))
            return argparse.Namespace(returncode=0, stderr="")

        args = argparse.Namespace(model=["m"], benchmark=["longtail-swe"], draw=None, runs=runs, skills=Path(temp),
                                  parallel=parallel, stop_at_utilization=0.9, taper_at=0.8, allow_overage=False, max_usd=None,
                                  deadline_minutes=120)
        stopped = None
        with mock.patch.object(study, "cells", lambda *_: iter(six)), mock.patch.object(study.subprocess, "run", stand_in), \
                contextlib.redirect_stdout(io.StringIO()):
            try:
                study.run(args)
            except SystemExit as stop:
                stopped = str(stop)
        return starts, len(list(runs.rglob("run.json"))), stopped

    def test_queue_goes_to_one_run_at_a_time_near_the_limit_and_stops_at_it(self):
        with tempfile.TemporaryDirectory() as temp:
            starts, done, stopped = self.queue(temp, 3, lambda finished: 0.1)
            self.assertEqual((done, stopped, max(starts)), (6, None, 3))
        with tempfile.TemporaryDirectory() as temp:
            starts, done, stopped = self.queue(temp, 3, lambda finished: 0.85)
            self.assertEqual((done, stopped), (6, None))
            self.assertEqual(starts[3:], [1, 1, 1])
        with tempfile.TemporaryDirectory() as temp:
            starts, done, stopped = self.queue(temp, 1, lambda finished: (0.3, 0.6, 0.92, 0.95, 0.97, 0.99)[finished - 1])
            self.assertEqual(done, 3)
            self.assertIn("weekly limit is 92% used (stop level 90%)", stopped)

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
